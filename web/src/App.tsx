import { useCallback, useEffect, useState, type MouseEvent } from 'react';
import { api, ApiError, type Account } from './api';
import { AuthPage } from './pages/AuthPage';
import { ChatPage } from './pages/ChatPage';
import { ConnectPage } from './pages/ConnectPage';
import { GroupPage } from './pages/GroupPage';
import { OrdersPage } from './pages/OrdersPage';
import { ProfilePage } from './pages/ProfilePage';
import { ErrorNote, messageOf, Spinner } from './ui';

const PAGES = [
  { path: '/', label: 'Chat' },
  { path: '/orders', label: 'Orders' },
  { path: '/profile', label: 'Profile' },
  { path: '/connect', label: 'Connect' },
] as const;
type Path = (typeof PAGES)[number]['path'];

function currentPath(): Path {
  const found = PAGES.find((page) => page.path === window.location.pathname);
  return found?.path ?? '/';
}

export function App() {
  // Guests of a group order have no account, so their page skips signing in.
  return window.location.pathname === '/group' ? <GroupPage /> : <MemberApp />;
}

function MemberApp() {
  // undefined while loading, null when signed out.
  const [account, setAccount] = useState<Account | null | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);
  const [path, setPath] = useState<Path>(currentPath);

  const load = useCallback(async () => {
    setError(null);
    try {
      setAccount(await api.account());
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) setAccount(null);
      else setError(messageOf(failure));
    }
  }, []);

  useEffect(() => {
    void load();
    const onPop = () => setPath(currentPath());
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, [load]);

  useEffect(() => {
    const label = PAGES.find((page) => page.path === path)?.label ?? 'Chat';
    document.title = `${label} · Twiggy Genie`;
  }, [path]);

  function go(event: MouseEvent<HTMLAnchorElement>, to: Path) {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
    event.preventDefault();
    window.history.pushState(null, '', to);
    setPath(to);
  }

  async function logOut() {
    try {
      await api.logOut();
    } finally {
      setAccount(null);
      window.history.pushState(null, '', '/');
      setPath('/');
    }
  }

  if (error) return <ErrorNote message={error} onRetry={() => void load()} />;
  if (account === undefined) return <Spinner label="Loading Twiggy…" />;
  if (account === null) return <AuthPage onSignedIn={setAccount} />;
  if (!account.profile)
    return (
      <ProfilePage
        profile={null}
        setup
        onSaved={(profile) => setAccount({ ...account, profile })}
      />
    );

  return (
    <div className="shell">
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <header className="topbar">
        <span className="brand">
          <span aria-hidden="true">🧞</span> Twiggy Genie
        </span>
        <nav aria-label="Main">
          {PAGES.map((page) => (
            <a
              key={page.path}
              href={page.path}
              aria-current={path === page.path ? 'page' : undefined}
              onClick={(event) => go(event, page.path)}
            >
              {page.label}
            </a>
          ))}
        </nav>
        <button type="button" className="button link" onClick={() => void logOut()}>
          Log out
        </button>
      </header>
      <div id="main">
        {path === '/' && <ChatPage />}
        {path === '/orders' && <OrdersPage />}
        {path === '/profile' && (
          <ProfilePage
            profile={account.profile}
            setup={false}
            onSaved={(profile) => setAccount({ ...account, profile })}
          />
        )}
        {path === '/connect' && <ConnectPage />}
      </div>
    </div>
  );
}
