import { notifyHttpError } from '@admin/app/error-notification';
import { createApiClient } from '@enterprise-rag/api-client';

const baseUrl = new URL(
  import.meta.env.VITE_API_BASE_URL || '/backend/',
  window.location.origin,
).href;

export const businessClient = createApiClient(baseUrl, fetch, {
  onError: (error, context) => notifyHttpError(error, context),
});
