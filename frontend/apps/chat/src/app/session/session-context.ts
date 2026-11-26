import { createContext, useContext } from 'react';

import { UNCONNECTED_SESSION } from '@enterprise-rag/shared';
import type { SessionActions, SessionState } from '@enterprise-rag/shared';

export const SessionContext = createContext<SessionState>(UNCONNECTED_SESSION);
export const SessionActionsContext = createContext<SessionActions>({
  mode: 'unavailable',
});

export function useSessionState() {
  return useContext(SessionContext);
}

export function useSessionActions() {
  return useContext(SessionActionsContext);
}
