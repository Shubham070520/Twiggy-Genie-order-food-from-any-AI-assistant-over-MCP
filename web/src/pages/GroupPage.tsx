// What a guest sees after opening a group order link. It needs no account.

import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { request, rupees, type Diet } from '../api';
import { ALLERGENS, DIETS } from '../diets';
import { ErrorNote, messageOf, Spinner } from '../ui';

interface GroupView {
  status: 'open' | 'ordered' | 'ended' | 'expired';
  host_name: string;
  guests: string[];
  joined: boolean;
  restaurant: string | null;
  items: {
    dish_id: string;
    name: string;
    unit_price: number;
    quantity: number;
    yours: number;
    conflict: string | null;
  }[];
  total: number;
  diet: Diet;
  allergens: string[];
  warnings: string[];
}

interface GroupMenu {
  restaurant: string | null;
  dishes: {
    id: string;
    name: string;
    price: number;
    veg_type: string;
    spice_level: number;
    allergens: string[];
  }[];
  hidden_count: number;
}

const REFRESH_MS = 4000;
const CLOSED: Record<Exclude<GroupView['status'], 'open'>, string> = {
  ordered: 'The order has been placed. Enjoy your meal!',
  ended: 'This group order has ended.',
  expired: 'This link has expired. Ask for a new one.',
};
const spaced = (name: string) => name.replace(/_/g, ' ');

function savedKey(token: string): string {
  try {
    return window.localStorage.getItem(`group:${token}`) ?? '';
  } catch {
    return ''; // Storage is blocked; the key then lasts until the page is closed.
  }
}

function saveKey(token: string, key: string) {
  try {
    window.localStorage.setItem(`group:${token}`, key);
  } catch {
    // See savedKey.
  }
}

export function GroupPage() {
  const [token, setToken] = useState(() => window.location.hash.slice(1));
  useEffect(() => {
    document.title = 'Group order · Twiggy Genie';
    const onChange = () => setToken(window.location.hash.slice(1));
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);
  // The key makes a different link start afresh.
  return <Group key={token} token={token} />;
}

function Group({ token }: { token: string }) {
  const [key, setKey] = useState(() => savedKey(token));
  const [group, setGroup] = useState<GroupView | null>(null);
  const [error, setError] = useState<string | null>(null);

  const call = useCallback(
    <T,>(method: string, path: string, body?: unknown) =>
      request<T>(method, `/api/group${path}`, body, {
        'x-group-token': token,
        'x-guest-key': key,
      }),
    [token, key],
  );

  const refresh = useCallback(async () => {
    try {
      setGroup(await call<GroupView>('GET', ''));
      setError(null);
    } catch (failure) {
      setError(messageOf(failure));
    }
  }, [call]);

  const finished = group !== null && group.status !== 'open';
  useEffect(() => {
    if (!token || finished) return;
    const first = window.setTimeout(() => void refresh(), 0);
    const timer = window.setInterval(() => void refresh(), REFRESH_MS);
    return () => {
      window.clearTimeout(first);
      window.clearInterval(timer);
    };
  }, [token, finished, refresh]);

  let content;
  if (!token) content = <ErrorNote message="This link is incomplete. Ask for it again." />;
  else if (!group)
    content = error ? (
      <ErrorNote message={error} onRetry={() => void refresh()} />
    ) : (
      <Spinner label="Opening the group order…" />
    );
  else if (group.status !== 'open') content = <p role="status">{CLOSED[group.status]}</p>;
  else if (!group.joined)
    content = (
      <JoinForm
        host={group.host_name}
        onJoin={async (guest) => {
          const joined = await call<{ guest_key: string }>('POST', '/join', guest);
          saveKey(token, joined.guest_key);
          setKey(joined.guest_key);
        }}
      />
    );
  else
    content = (
      <>
        {error && <ErrorNote message={error} />}
        <Ordering group={group} call={call} onChange={setGroup} />
      </>
    );

  return (
    <main className="page group-page">
      <h1 className="brand">
        <span aria-hidden="true">🧞</span> Twiggy Genie
      </h1>
      <div className="panel">
        {group && <h2>{group.host_name}’s group order</h2>}
        {content}
      </div>
    </main>
  );
}

function JoinForm({
  host,
  onJoin,
}: {
  host: string;
  onJoin: (guest: { name: string; diet: Diet; allergens: string[] }) => Promise<void>;
}) {
  const [name, setName] = useState('');
  const [diet, setDiet] = useState<Diet | null>(null);
  const [allergens, setAllergens] = useState<string[]>([]);
  const [other, setOther] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!diet) return;
    setBusy(true);
    setError(null);
    const extra = other
      .split(',')
      .map((a) => a.trim())
      .filter(Boolean);
    try {
      await onJoin({ name: name.trim(), diet, allergens: [...allergens, ...extra] });
    } catch (failure) {
      setError(messageOf(failure));
      setBusy(false);
    }
  }

  return (
    <form className="form" onSubmit={(event) => void submit(event)}>
      <p className="muted">
        Add your dishes to {host}’s order. Your diet and allergies will apply to the whole order, so{' '}
        {host} and the other guests will see them combined with everyone else’s. You can’t change
        them later.
      </p>
      <label>
        Your name
        <input
          value={name}
          maxLength={30}
          required
          autoComplete="given-name"
          onChange={(event) => setName(event.target.value)}
        />
      </label>
      <fieldset>
        <legend>Diet</legend>
        <div className="choices">
          {DIETS.map((option) => (
            <label key={option.value} className="choice">
              <input
                type="radio"
                name="diet"
                required
                checked={diet === option.value}
                onChange={() => setDiet(option.value)}
              />
              <span>
                {option.label}
                <span className="hint">{option.hint}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend>Allergies</legend>
        <div className="choices">
          {ALLERGENS.map((option) => (
            <label key={option.value} className="choice">
              <input
                type="checkbox"
                checked={allergens.includes(option.value)}
                onChange={() =>
                  setAllergens((current) =>
                    current.includes(option.value)
                      ? current.filter((a) => a !== option.value)
                      : [...current, option.value],
                  )
                }
              />
              <span>{option.label}</span>
            </label>
          ))}
        </div>
        <label>
          Anything else <span className="optional">(comma separated)</span>
          <input value={other} onChange={(event) => setOther(event.target.value)} />
        </label>
      </fieldset>
      {error && <ErrorNote message={error} />}
      <button type="submit" className="button" disabled={busy}>
        {busy ? 'Joining…' : 'Join the order'}
      </button>
    </form>
  );
}

function Ordering({
  group,
  call,
  onChange,
}: {
  group: GroupView;
  call: <T>(method: string, path: string, body?: unknown) => Promise<T>;
  onChange: (group: GroupView) => void;
}) {
  const [menu, setMenu] = useState<GroupMenu | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // The menu changes with the restaurant and with anyone's new diet or allergy.
  const rules = [group.restaurant, group.diet, ...group.allergens].join('|');
  useEffect(() => {
    let current = true;
    call<GroupMenu>('GET', '/menu')
      .then((found) => {
        if (current) setMenu(found);
      })
      .catch((failure: unknown) => {
        if (current) setError(messageOf(failure));
      });
    return () => {
      current = false;
    };
  }, [call, rules]);

  async function change(action: () => Promise<GroupView>) {
    setBusy(true);
    setError(null);
    try {
      onChange(await action());
    } catch (failure) {
      setError(messageOf(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <p className="muted">
        In this order: {group.host_name}, {group.guests.join(', ')}. The menu below leaves out
        dishes that break anyone’s diet ({spaced(group.diet)}) or contain an allergen someone avoids
        ({group.allergens.map(spaced).join(', ') || 'none'}).
      </p>
      {group.warnings.map((warning) => (
        <p key={warning} className="warning">
          {warning}
        </p>
      ))}
      {error && <ErrorNote message={error} />}
      {!group.restaurant ? (
        <p role="status">
          Waiting for {group.host_name} to choose a restaurant. This page updates by itself.
        </p>
      ) : (
        <>
          <h3>The order so far, from {group.restaurant}</h3>
          <ul className="cart-items" aria-label="The order so far">
            {group.items.map((item) => (
              <li key={item.dish_id} className="cart-item">
                <div className="cart-item-name">
                  <span>
                    {item.quantity} × {item.name}
                  </span>
                  {item.yours > 0 && <span className="muted small">{item.yours} yours</span>}
                  {item.conflict && <span className="conflict">{item.conflict}</span>}
                </div>
                {item.yours > 0 && (
                  <button
                    type="button"
                    className="button link"
                    aria-label={`Take back my ${item.name}`}
                    disabled={busy}
                    onClick={() =>
                      void change(() =>
                        call('DELETE', `/items/${encodeURIComponent(item.dish_id)}`),
                      )
                    }
                  >
                    Take back
                  </button>
                )}
                <span className="cart-line-total">{rupees(item.unit_price * item.quantity)}</span>
              </li>
            ))}
          </ul>
          <div className="cart-total">
            <span>Total</span>
            <strong>{rupees(group.total)}</strong>
          </div>
          <p className="muted small">Only {group.host_name} can place the order.</p>
          <h3>Menu</h3>
          {!menu ? (
            <Spinner label="Reading the menu…" />
          ) : (
            <>
              <ul className="cart-items" aria-label="Menu">
                {menu.dishes.map((dish) => (
                  <li key={dish.id} className="cart-item">
                    <div className="cart-item-name">
                      <span>{dish.name}</span>
                      <span className="muted small">
                        {rupees(dish.price)}
                        {dish.allergens.length > 0 &&
                          ` · Contains ${dish.allergens.map(spaced).join(', ')}`}
                      </span>
                    </div>
                    <button
                      type="button"
                      className="button secondary small"
                      aria-label={`Add ${dish.name}`}
                      disabled={busy}
                      onClick={() =>
                        void change(() => call('POST', '/items', { dish_id: dish.id, quantity: 1 }))
                      }
                    >
                      Add
                    </button>
                  </li>
                ))}
              </ul>
              {menu.hidden_count > 0 && (
                <p className="muted small">
                  {menu.hidden_count} dishes are left out because of someone’s diet or allergies.
                </p>
              )}
            </>
          )}
        </>
      )}
    </>
  );
}
