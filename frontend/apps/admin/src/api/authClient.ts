import { createAuthApi } from '@enterprise-rag/auth';

const baseUrl = new URL(
  import.meta.env.VITE_API_BASE_URL || '/backend/',
  window.location.origin,
).href;

export const authClient = createAuthApi(baseUrl);
