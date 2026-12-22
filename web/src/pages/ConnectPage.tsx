import { useCallback, useEffect, useState } from 'react';
import { api, type TokenStatus } from '../api';
import { ErrorNote, messageOf, Spinner } from '../ui';

export function ConnectPage() {
  const [status, setStatus] = useState<TokenStatus | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const url = `${window.location.origin}/mcp`;

  const load = useCallback(async () => {
    setError(null);
    try {
      setStatus(await api.tokenStatus());
    } catch (failure) {
      setError(messageOf(failure));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function create() {
    setBusy(true);
    setError(null);
    try {
      setToken((await api.newToken()).token);
      setCopied(false);
      await load();
    } catch (failure) {
      setError(messageOf(failure));
    } finally {
      setBusy(false);
    }
  }

  async function revoke() {
    setBusy(true);
    setError(null);
    try {
      await api.revokeToken();
      setToken(null);
      await load();
    } catch (failure) {
      setError(messageOf(failure));
    } finally {
      setBusy(false);
    }
  }

  async function copy() {
    if (!token) return;
    try {
      await navigator.clipboard.writeText(token);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  const shown = token ?? 'YOUR_TOKEN';
  const cursor = JSON.stringify(
    { mcpServers: { twiggy: { url, headers: { Authorization: `Bearer ${shown}` } } } },
    null,
    2,
  );
  const claude = JSON.stringify(
    {
      mcpServers: {
        twiggy: {
          command: 'npx',
          args: ['-y', 'mcp-remote', url, '--header', 'Authorization:${TWIGGY_AUTH}'],
          env: { TWIGGY_AUTH: `Bearer ${shown}` },
        },
      },
    },
    null,
    2,
  );

  return (
    <main className="page">
      <h1>Connect an assistant</h1>
      <p className="muted">
        Order from Claude, Cursor or any MCP client. It uses the same cart, orders and safety rules
        as Genie, and it still has to show you a preview before ordering.
      </p>

      <section className="panel">
        <h2>Your token</h2>
        {status === null && !error && <Spinner label="Checking your token…" />}
        {status && (
          <p>
            {status.active ? (
              <>
                You have an active token
                {status.expires_at && (
                  <>, valid until {new Date(status.expires_at).toLocaleDateString()}</>
                )}
                .
              </>
            ) : (
              'You have no active token.'
            )}
          </p>
        )}
        {token && (
          <div className="token-box">
            <p>
              <strong>Copy it now:</strong> it is shown only once.
            </p>
            <code className="token" aria-label="Your new token">
              {token}
            </code>
            <button type="button" className="button secondary small" onClick={() => void copy()}>
              {copied ? 'Copied' : 'Copy'}
            </button>
          </div>
        )}
        {error && <ErrorNote message={error} />}
        <div className="row">
          <button type="button" className="button" disabled={busy} onClick={() => void create()}>
            {status?.active ? 'Create a new token' : 'Create a token'}
          </button>
          {status?.active && (
            <button
              type="button"
              className="button secondary"
              disabled={busy}
              onClick={() => void revoke()}
            >
              Revoke
            </button>
          )}
        </div>
        {status?.active && <p className="muted small">Creating a new token ends the old one.</p>}
      </section>

      <section className="panel">
        <h2>Set up your client</h2>
        <p>
          Server address: <code>{url}</code>
          <br />
          Send the token as <code>Authorization: Bearer …</code>
        </p>
        <h3>Cursor</h3>
        <p className="muted small">
          In <code>.cursor/mcp.json</code>:
        </p>
        <pre>{cursor}</pre>
        <h3>Claude Desktop</h3>
        <p className="muted small">
          In <code>claude_desktop_config.json</code> (needs Node.js):
        </p>
        <pre>{claude}</pre>
        <p className="muted small">
          Then ask, for example: “Find me a veg biryani under ₹300 and order it.”
        </p>
      </section>
    </main>
  );
}
