import { responseError } from './errors';

const REQUEST_TIMEOUT_MS = 10_000;

export interface HttpClient {
  /** Send a request under the `/api/v1` prefix. */
  request(path: string, init?: RequestInit): Promise<Response>;
  /** Send a request against the origin root (no `/api/v1` prefix). */
  requestRoot(path: string, init?: RequestInit): Promise<Response>;
}

/**
 * Build a cookie-credentialed fetch wrapper with a shared timeout, cache
 * policy and error normalization. Business clients compose this transport;
 * no application, auth or permission logic belongs here.
 */
export function createHttpClient(
  baseUrl: string,
  fetcher: typeof fetch = fetch,
): HttpClient {
  const origin = new URL(baseUrl);
  if (
    !['http:', 'https:'].includes(origin.protocol) ||
    origin.username ||
    origin.password
  ) {
    throw new Error('Invalid API base URL');
  }
  origin.search = '';
  origin.hash = '';
  if (!origin.pathname.endsWith('/')) origin.pathname += '/';

  async function fetchWith(
    prefix: string,
    path: string,
    init: RequestInit = {},
  ): Promise<Response> {
    const response = await fetcher(new URL(prefix + path, origin), {
      ...init,
      credentials: 'include',
      cache: 'no-store',
      signal: init.signal
        ? AbortSignal.any([
            init.signal,
            AbortSignal.timeout(REQUEST_TIMEOUT_MS),
          ])
        : AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    });
    if (!response.ok) throw await responseError(response);
    return response;
  }

  return {
    request: (path, init) => fetchWith('api/v1/', path, init),
    requestRoot: (path, init) => fetchWith('', path, init),
  };
}
