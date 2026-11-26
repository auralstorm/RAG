import { createApiClient } from '@enterprise-rag/api-client';

import { notifyHttpError } from '@/app/error-notification';

const baseUrl = new URL(
  import.meta.env.VITE_API_BASE_URL || '/backend/',
  window.location.origin,
).href;

export const businessClient = createApiClient(baseUrl, fetch, {
  onError: (error, context) => notifyHttpError(error, context),
});
