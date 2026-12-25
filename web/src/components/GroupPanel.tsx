import { useState, type FormEvent } from 'react';
import { api, type HostGroup } from '../api';
import { ErrorNote, messageOf } from '../ui';

/** The host's side of a group order: start it, share the link, see who joined, end it. */
export function GroupPanel({
  group,
  onChange,
}: {
  group: HostGroup | null;
  onChange: (group: HostGroup | null) => void;
}) {
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: () => Promise<HostGroup | null>) {
    setBusy(true);
    setError(null);
    setCopied(false);
    try {
      onChange(await action());
    } catch (failure) {
      setError(messageOf(failure));
    } finally {
      setBusy(false);
    }
  }

  function start(event: FormEvent) {
    event.preventDefault();
    void run(() => api.startGroup(name.trim()));
  }

  if (!group)
    return (
      <details className="group-panel">
        <summary>Order with friends</summary>
        <form className="form" onSubmit={start}>
          <p className="muted small">
            Share a link and friends can add dishes to this cart, without an account. Everyone’s
            diet and allergies apply to the whole order, and only you can place it.
          </p>
          <label>
            Your name, as friends will see it
            <input
              value={name}
              maxLength={30}
              required
              onChange={(event) => setName(event.target.value)}
            />
          </label>
          <button type="submit" className="button small" disabled={busy || !name.trim()}>
            Start a group order
          </button>
          {error && <ErrorNote message={error} />}
        </form>
      </details>
    );

  // After the # so that the browser never sends it to a server, where it could be logged.
  const link = `${window.location.origin}/group#${group.token}`;

  async function copy() {
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
    } catch {
      setError('Copying did not work. Select the link and copy it yourself.');
    }
  }

  return (
    <section className="group-panel" aria-label="Group order">
      <h2>Group order</h2>
      {group.link_expired ? (
        <p className="warning">
          The link has expired, so nobody can add dishes now. Your guests’ diets and allergies still
          apply until you order or end the group.
        </p>
      ) : (
        <>
          <label>
            Link for your friends
            <input readOnly value={link} onFocus={(event) => event.target.select()} />
          </label>
          <button type="button" className="button small" onClick={() => void copy()}>
            {copied ? 'Copied' : 'Copy link'}
          </button>
          <p className="muted small">
            It works until{' '}
            {new Date(group.expires_at).toLocaleTimeString('en-IN', { timeStyle: 'short' })}.
          </p>
        </>
      )}
      <p>
        {group.guests.length > 0 ? `Joined: ${group.guests.join(', ')}` : 'Nobody has joined yet.'}
      </p>
      <p className="muted small">
        Add a first dish yourself to choose the restaurant. Then friends can pick from its menu.
      </p>
      <button
        type="button"
        className="button link"
        disabled={busy}
        onClick={() =>
          void run(async () => {
            await api.endGroup();
            return null;
          })
        }
      >
        End the group order
      </button>
      {error && <ErrorNote message={error} />}
    </section>
  );
}
