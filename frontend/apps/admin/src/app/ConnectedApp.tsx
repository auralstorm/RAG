import { useEffect, useSyncExternalStore } from 'react';
import type { DataRouter } from 'react-router';

import { authClient } from '@admin/api/authClient';
import { createSessionStore } from '@enterprise-rag/auth';

import { App } from './App';

const sessionStore = createSessionStore(authClient, 'admin');

export function ConnectedApp({ router }: { readonly router: DataRouter }) {
  const snapshot = useSyncExternalStore(
    sessionStore.subscribe,
    sessionStore.getSnapshot,
  );
  useEffect(() => {
    const stop = sessionStore.start();
    const restore = () => {
      void sessionStore.restore(true);
    };
    window.addEventListener('focus', restore);
    return () => {
      window.removeEventListener('focus', restore);
      stop();
    };
  }, []);
  return (
    <App
      router={router}
      session={snapshot.state}
      actions={{
        mode: snapshot.mode,
        revalidate: () => sessionStore.restore(true),
        ...(snapshot.mode === 'local'
          ? { login: sessionStore.login, logout: sessionStore.logout }
          : {}),
      }}
    />
  );
}
