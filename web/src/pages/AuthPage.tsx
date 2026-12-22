import { useState, type FormEvent } from 'react';
import { api, type Account } from '../api';
import { ErrorNote, messageOf } from '../ui';

export function AuthPage({ onSignedIn }: { onSignedIn: (account: Account) => void }) {
  const [mode, setMode] = useState<'login' | 'signup'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const account =
        mode === 'login' ? await api.logIn(email, password) : await api.signUp(email, password);
      onSignedIn(account);
    } catch (failure) {
      setError(messageOf(failure));
    } finally {
      setBusy(false);
    }
  }

  const signingUp = mode === 'signup';
  return (
    <main className="auth">
      <div className="auth-card">
        <h1 className="brand">
          <span aria-hidden="true">🧞</span> Twiggy Genie
        </h1>
        <p className="muted">Order food by chatting. Genie checks your diet and allergies.</p>
        <div className="tabs" role="tablist" aria-label="Account">
          <button
            type="button"
            role="tab"
            aria-selected={!signingUp}
            className={signingUp ? '' : 'active'}
            onClick={() => setMode('login')}
          >
            Log in
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={signingUp}
            className={signingUp ? 'active' : ''}
            onClick={() => setMode('signup')}
          >
            Sign up
          </button>
        </div>
        <form onSubmit={(event) => void submit(event)} className="form">
          <label>
            Email
            <input
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </label>
          <label>
            Password
            <input
              type="password"
              autoComplete={signingUp ? 'new-password' : 'current-password'}
              required
              minLength={8}
              maxLength={128}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
            {signingUp && <span className="hint">At least 8 characters.</span>}
          </label>
          {error && <ErrorNote message={error} />}
          <button type="submit" className="button" disabled={busy}>
            {busy ? 'Please wait…' : signingUp ? 'Create account' : 'Log in'}
          </button>
        </form>
      </div>
    </main>
  );
}
