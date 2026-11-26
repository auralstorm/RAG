import { createAuthApi } from '@enterprise-rag/auth';

export const apiClient = createAuthApi(
  new URL(
    import.meta.env.VITE_API_BASE_URL || '/backend/',
    window.location.origin,
  ).href,
);
