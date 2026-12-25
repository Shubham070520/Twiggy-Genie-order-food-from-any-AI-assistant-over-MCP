import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from 'react';
import {
  api,
  ApiError,
  STATUS_LABEL,
  type Cart,
  type HostGroup,
  type LatestConversation,
  type Order,
  type PreviewCardData,
} from '../api';
import { sendTurn, type ChatEvent } from '../chat';
import { ActiveOrders } from '../components/ActiveOrders';
import { CartPanel } from '../components/CartPanel';
import { GroupPanel } from '../components/GroupPanel';
import { PreviewCard } from '../components/PreviewCard';
import { suggestions, USUAL } from '../suggestions';
import { ErrorNote, messageOf, RichText, Spinner } from '../ui';
import { useOrderEvents, type Connection } from '../useOrderEvents';
import { useVoice, VOICE_UNSUPPORTED, type Heard, type Voice } from '../useVoice';

interface TraceItem {
  id: string;
  name: string;
  summary: string | null;
  ok: boolean | null; // null while the tool is running
}

type Item =
  | { kind: 'user'; key: string; text: string }
  | {
      kind: 'assistant';
      key: string;
      text: string;
      trace: TraceItem[];
      preview: PreviewCardData | null;
      streaming: boolean;
      error: string | null;
    }
  | { kind: 'note'; key: string; text: string };

const ACTIVE = new Set(['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY']);

// While a group order is open, guests can change the cart at any time.
const GROUP_REFRESH_MS = 5000;
const SPOKEN_SEND_DELAY_MS = 2000;

const contents = (cart: Cart) =>
  JSON.stringify(cart.items.map((item) => [item.dish_id, item.quantity, item.conflict !== null]));

const TOOL_LABEL: Record<string, string> = {
  get_usual: 'Looking at past orders',
  search_restaurants: 'Searching restaurants',
  get_menu: 'Reading a menu',
  add_to_cart: 'Adding to the cart',
  update_cart_item: 'Changing the cart',
  view_cart: 'Checking the cart',
  preview_order: 'Preparing a preview',
  place_order: 'Placing the order',
  track_order: 'Checking the order',
  cancel_order: 'Cancelling the order',
};

let counter = 0;
const nextKey = () => `k${++counter}`;

function fromStored(found: LatestConversation): Item[] {
  return (found.conversation?.messages ?? []).map((message) =>
    message.role === 'user'
      ? { kind: 'user', key: `m${message.id}`, text: message.content }
      : {
          kind: 'assistant',
          key: `m${message.id}`,
          text: message.content,
          trace: message.trace.map((step, i) => ({
            id: `${message.id}-${i}`,
            name: step.name,
            summary: step.summary,
            ok: step.ok,
          })),
          preview: message.preview,
          streaming: false,
          error: null,
        },
  );
}

export function ChatPage() {
  const [items, setItems] = useState<Item[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [awaiting, setAwaiting] = useState(false);
  const [cartChanged, setCartChanged] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [chatAvailable, setChatAvailable] = useState(true);
  const [replyingElsewhere, setReplyingElsewhere] = useState(false);
  const [sending, setSending] = useState(false);
  const [draft, setDraft] = useState('');
  const [cart, setCart] = useState<Cart | null>(null);
  const [activeOrders, setActiveOrders] = useState<Order[]>([]);
  const [showCart, setShowCart] = useState(false);
  const [hasOrders, setHasOrders] = useState(false);
  const [group, setGroup] = useState<HostGroup | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const [sendingSoon, setSendingSoon] = useState<string | null>(null);
  const spokenReply = useRef('');
  const voice = useVoice(setDraft, onHeard);
  const cartPanel = useRef<HTMLElement>(null);

  const refreshSide = useCallback(async () => {
    const [freshCart, summaries, freshGroup] = await Promise.all([
      api.cart(),
      api.orders(),
      api.group(),
    ]);
    setCart(freshCart);
    setGroup(freshGroup);
    setHasOrders(summaries.some((order) => order.status !== 'CANCELLED'));
    const active = summaries.filter((order) => ACTIVE.has(order.status)).slice(0, 3);
    setActiveOrders(await Promise.all(active.map((order) => api.order(order.id))));
  }, []);

  const load = useCallback(async () => {
    setLoadError(null);
    try {
      const [found] = await Promise.all([api.latestConversation(), refreshSide()]);
      setItems(fromStored(found));
      setConversationId(found.conversation?.id ?? null);
      setAwaiting(found.conversation?.awaiting_confirmation ?? false);
      setChatAvailable(found.chat_available);
      setReplyingElsewhere(found.replying);
      setCartChanged(false);
    } catch (failure) {
      setLoadError(messageOf(failure));
    } finally {
      setLoading(false);
    }
  }, [refreshSide]);

  useEffect(() => {
    void load();
  }, [load]);

  // A reply started before a reload is still being written: check back until it is saved.
  useEffect(() => {
    if (!replyingElsewhere) return;
    const timer = window.setTimeout(() => void load(), 2000);
    return () => window.clearTimeout(timer);
  }, [replyingElsewhere, load]);

  const groupOpen = group !== null;
  useEffect(() => {
    if (!groupOpen || sending) return;
    const timer = window.setInterval(() => {
      void Promise.all([api.cart(), api.group()])
        .then(([freshCart, freshGroup]) => {
          setGroup(freshGroup);
          setCart((shown) => {
            if (awaiting && shown && contents(shown) !== contents(freshCart)) setCartChanged(true);
            return freshCart;
          });
        })
        .catch(() => undefined);
    }, GROUP_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [groupOpen, sending, awaiting]);

  const connection: Connection = useOrderEvents(
    !loading,
    (update) => {
      setItems((current) => [
        ...current,
        { kind: 'note', key: nextKey(), text: `Order update: ${STATUS_LABEL[update.status]}.` },
      ]);
      void refreshSide().catch(() => undefined);
    },
    () => void load(),
  );

  useEffect(() => {
    log.current?.scrollTo({ top: log.current.scrollHeight });
  }, [items]);

  function updateReply(key: string, change: (reply: Extract<Item, { kind: 'assistant' }>) => void) {
    setItems((current) =>
      current.map((item) => {
        if (item.key !== key || item.kind !== 'assistant') return item;
        const copy = { ...item, trace: [...item.trace] };
        change(copy);
        return copy;
      }),
    );
  }

  function handle(key: string, event: ChatEvent) {
    switch (event.type) {
      case 'text_delta':
        spokenReply.current += event.data.text;
        updateReply(key, (reply) => {
          reply.text += event.data.text;
        });
        break;
      case 'tool_start':
        updateReply(key, (reply) => {
          reply.trace.push({ id: event.data.id, name: event.data.name, summary: null, ok: null });
        });
        break;
      case 'tool_result':
        updateReply(key, (reply) => {
          const index = reply.trace.findIndex((step) => step.id === event.data.id);
          const step = { ...event.data, summary: event.data.summary, ok: event.data.ok };
          if (index >= 0) reply.trace[index] = { ...reply.trace[index]!, ...step };
          else reply.trace.push(step);
        });
        break;
      case 'cart_updated':
        if (event.data.cart) setCart(event.data.cart as Cart);
        setCartChanged(false);
        break;
      case 'preview':
        updateReply(key, (reply) => {
          reply.preview = event.data as unknown as PreviewCardData;
        });
        setCartChanged(false);
        break;
      case 'done':
        setConversationId(event.data.conversation_id);
        setAwaiting(event.data.awaiting_confirmation);
        break;
      case 'error':
        updateReply(key, (reply) => {
          reply.error = event.data.message;
        });
        break;
    }
  }

  async function send(message: string, confirm = false, aloud = false) {
    if (sending || replyingElsewhere || (!message.trim() && !confirm)) return;
    voice.stop();
    spokenReply.current = '';
    const reply = nextKey();
    setItems((current) => [
      ...current,
      { kind: 'user', key: nextKey(), text: confirm ? 'Confirm' : message.trim() },
      {
        kind: 'assistant',
        key: reply,
        text: '',
        trace: [],
        preview: null,
        streaming: true,
        error: null,
      },
    ]);
    setDraft('');
    setSending(true);
    setAwaiting(false);
    try {
      await sendTurn({ conversationId, message: message.trim(), confirm }, (event) =>
        handle(reply, event),
      );
    } catch (failure) {
      const text =
        failure instanceof ApiError && failure.status === 409
          ? 'Genie is still answering your last message. Wait a moment and try again.'
          : messageOf(failure);
      updateReply(reply, (item) => {
        item.error = text;
      });
    } finally {
      updateReply(reply, (item) => {
        item.streaming = false;
      });
      setSending(false);
      if (aloud) voice.speak(spokenReply.current || 'Sorry, something went wrong.');
      void refreshSide().catch(() => undefined);
      input.current?.focus();
    }
  }

  // The timer below must use the latest state, not the state from when speech was heard.
  const sendRef = useRef(send);
  useEffect(() => {
    sendRef.current = send;
  });

  function onHeard({ text, sure }: Heard) {
    setDraft(text);
    // A yes places an order, so while one is waiting only clear speech is sent by itself.
    if (sure || !awaiting) setSendingSoon(text);
    else input.current?.focus();
  }

  // The words are on screen for a moment first, so a mistake can be stopped or corrected.
  useEffect(() => {
    if (sendingSoon === null) return;
    const timer = window.setTimeout(() => {
      setSendingSoon(null);
      void sendRef.current(sendingSoon, false, true);
    }, SPOKEN_SEND_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [sendingSoon]);

  function submit(event: FormEvent) {
    event.preventDefault();
    setSendingSoon(null);
    void send(draft);
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      setSendingSoon(null);
      void send(draft);
    }
  }

  function newChat() {
    voice.stop();
    setSendingSoon(null);
    setItems([]);
    setConversationId(null);
    setAwaiting(false);
    input.current?.focus();
  }

  function edit() {
    setShowCart(true);
    cartPanel.current?.scrollIntoView({ behavior: 'smooth' });
    setDraft('Change ');
    input.current?.focus();
  }

  if (loading) return <Spinner label="Loading your chat…" />;
  if (loadError) return <ErrorNote message={loadError} onRetry={() => void load()} />;

  const lastPreviewKey = [...items]
    .reverse()
    .find((item) => item.kind === 'assistant' && item.preview)?.key;
  const cartCount = cart?.items.reduce((sum, item) => sum + item.quantity, 0) ?? 0;

  return (
    <main className="chat-layout">
      <section className="chat" aria-label="Chat with Genie">
        <div className="chat-toolbar">
          <ConnectionBadge connection={connection} />
          <button
            type="button"
            className="button secondary small cart-toggle"
            aria-expanded={showCart}
            aria-controls="side-panel"
            onClick={() => setShowCart((shown) => !shown)}
          >
            Cart{cartCount > 0 ? ` (${cartCount})` : ''}
          </button>
          <button type="button" className="button secondary small" onClick={newChat}>
            New chat
          </button>
        </div>
        <div className="chat-log" ref={log} role="log" aria-live="polite" aria-relevant="additions">
          {/* An order update can arrive in a new chat; it must not hide the suggestions. */}
          {items.every((item) => item.kind === 'note') && (
            <div className="welcome">
              <h2>What would you like to eat?</h2>
              <p className="muted">
                Genie searches restaurants near you, fills your cart and shows a preview. Nothing is
                ordered until you confirm.
              </p>
              <div className="suggestions">
                {[...(hasOrders ? [USUAL] : []), ...suggestions(new Date())].map((text) => (
                  <button
                    key={text}
                    type="button"
                    className="chip"
                    disabled={!chatAvailable || sending}
                    onClick={() => void send(text)}
                  >
                    {text}
                  </button>
                ))}
              </div>
            </div>
          )}
          {items.map((item) => {
            if (item.kind === 'user')
              return (
                <div key={item.key} className="bubble user">
                  <RichText text={item.text} />
                </div>
              );
            if (item.kind === 'note')
              return (
                <p key={item.key} className="note" role="status">
                  {item.text}
                </p>
              );
            return (
              <div key={item.key} className="reply">
                {item.trace.length > 0 && <Trace steps={item.trace} running={item.streaming} />}
                {item.preview && (
                  <PreviewCard
                    preview={item.preview}
                    actionable={item.key === lastPreviewKey && awaiting && !sending}
                    stale={cartChanged}
                    busy={sending}
                    onConfirm={() => void send('', true)}
                    onEdit={edit}
                  />
                )}
                {(item.text || item.streaming) && (
                  <div className="bubble genie">
                    {item.text ? (
                      <RichText text={item.text} />
                    ) : (
                      <span className="typing" aria-label="Genie is thinking">
                        <span />
                        <span />
                        <span />
                      </span>
                    )}
                  </div>
                )}
                {item.error && <ErrorNote message={item.error} />}
              </div>
            );
          })}
          {replyingElsewhere && <Spinner label="Genie is still replying to your last message…" />}
        </div>
        {chatAvailable ? (
          <form className="composer" onSubmit={submit}>
            <label htmlFor="message" className="visually-hidden">
              Message Genie
            </label>
            <textarea
              id="message"
              ref={input}
              rows={1}
              maxLength={2000}
              placeholder={awaiting ? 'Reply “yes” to order, or ask for a change' : 'Ask Genie…'}
              value={draft}
              disabled={replyingElsewhere}
              onChange={(event) => {
                setSendingSoon(null);
                setDraft(event.target.value);
              }}
              onKeyDown={onKeyDown}
            />
            <button
              type="button"
              className={`button secondary mic ${voice.listening ? 'listening' : ''}`}
              aria-label={voice.listening ? 'Stop listening' : 'Speak your message'}
              aria-pressed={voice.listening}
              aria-disabled={!voice.supported}
              title={voice.supported ? 'Speak your message' : VOICE_UNSUPPORTED}
              disabled={sending || replyingElsewhere}
              onClick={() => {
                setSendingSoon(null);
                if (voice.listening) voice.stop();
                else voice.listen();
              }}
            >
              <span aria-hidden="true">{voice.listening ? '■' : '🎤'}</span>
            </button>
            <button
              type="submit"
              className="button"
              disabled={sending || replyingElsewhere || !draft.trim()}
            >
              {sending ? 'Sending…' : 'Send'}
            </button>
            <VoiceStatus
              voice={voice}
              sendingSoon={sendingSoon !== null}
              onCancel={() => {
                setSendingSoon(null);
                input.current?.focus();
              }}
            />
          </form>
        ) : (
          <ErrorNote message="Chat is not available right now: the server has no AI model set up. You can still connect your own assistant from the Connect page." />
        )}
      </section>
      <aside
        id="side-panel"
        ref={cartPanel}
        className={`side ${showCart ? 'open' : ''}`}
        aria-label="Cart and orders"
      >
        <ActiveOrders orders={activeOrders} />
        <h2>Cart</h2>
        <CartPanel
          cart={cart}
          addedBy={group?.added ?? []}
          loading={loading}
          onChange={(fresh) => {
            setCart(fresh);
            if (awaiting) setCartChanged(true);
          }}
        />
        <GroupPanel
          group={group}
          onChange={(fresh) => {
            setGroup(fresh);
            void refreshSide().catch(() => undefined);
          }}
        />
      </aside>
    </main>
  );
}

function VoiceStatus({
  voice,
  sendingSoon,
  onCancel,
}: {
  voice: Voice;
  sendingSoon: boolean;
  onCancel: () => void;
}) {
  if (sendingSoon)
    return (
      <p className="voice-status" role="status">
        Sending what I heard…{' '}
        <button type="button" className="button link" onClick={onCancel}>
          Cancel
        </button>
      </p>
    );
  if (voice.speaking)
    return (
      <p className="voice-status">
        Reading the reply aloud.{' '}
        <button type="button" className="button link" onClick={voice.stop}>
          Stop
        </button>
      </p>
    );
  const text = voice.listening ? 'Listening… speak now.' : voice.problem;
  return text ? (
    <p className="voice-status" role="status">
      {text}
    </p>
  ) : null;
}

function Trace({ steps, running }: { steps: TraceItem[]; running: boolean }) {
  const failed = steps.filter((step) => step.ok === false).length;
  const label = running
    ? (TOOL_LABEL[steps[steps.length - 1]?.name ?? ''] ?? 'Working') + '…'
    : `Used ${steps.length} tool${steps.length === 1 ? '' : 's'}${failed ? `, ${failed} failed` : ''}`;
  return (
    <details className="trace">
      <summary>{label}</summary>
      <ol>
        {steps.map((step) => (
          <li key={step.id} className={step.ok === false ? 'failed' : ''}>
            <span className="trace-icon" aria-hidden="true">
              {step.ok === null ? '…' : step.ok ? '✓' : '!'}
            </span>
            <span>{step.summary ?? `${TOOL_LABEL[step.name] ?? step.name}…`}</span>
          </li>
        ))}
      </ol>
    </details>
  );
}

export function ConnectionBadge({ connection }: { connection: Connection }) {
  const text =
    connection === 'live'
      ? 'Live updates on'
      : connection === 'reconnecting'
        ? 'Reconnecting…'
        : 'Connecting…';
  return (
    <span className={`badge ${connection}`} role="status">
      <span className="dot" aria-hidden="true" />
      {text}
    </span>
  );
}
