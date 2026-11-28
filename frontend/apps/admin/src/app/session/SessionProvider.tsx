import type { ReactNode } from 'react';

import type { SessionActions, SessionState } from '@enterprise-rag/shared';

import { SessionActionsContext, SessionContext } from './session-context';

export function SessionProvider({
  state,
  children,
  actions,
}: {
  readonly state: SessionState;
  readonly children: ReactNode;
  readonly actions?: SessionActions | undefined;
}) {
  return (
    <SessionActionsContext.Provider value={actions ?? { mode: 'unavailable' }}>
      <SessionContext.Provider value={state}>
        {children}
      </SessionContext.Provider>
    </SessionActionsContext.Provider>
  );
}
