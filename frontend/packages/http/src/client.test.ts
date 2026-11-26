// @vitest-environment node
import { expect, it, vi } from 'vitest';

import { createHttpClient } from './client';
import { HttpError } from './errors';

function okResponse() {
  return new Response('{}', { status: 200 });
}

it('prefixes request() with api/v1 and leaves requestRoot at the origin root', async () => {
  const fetcher = vi.fn<typeof fetch>().mockResolvedValue(okResponse());
  const client = createHttpClient('http://example.com/backend', fetcher);

  await client.request('chat/stream');
  expect(fetcher.mock.calls[0]?.[0]?.toString()).toBe(
    'http://example.com/backend/api/v1/chat/stream',
  );

  await client.requestRoot('health/live');
  expect(fetcher.mock.calls[1]?.[0]?.toString()).toBe(
    'http://example.com/backend/health/live',
  );
});

it('sends cookie credentials and no-store cache policy on every request', async () => {
  const fetcher = vi.fn<typeof fetch>().mockResolvedValue(okResponse());
  const client = createHttpClient('http://example.com/', fetcher);

  await client.request('chat/stream');

  const init = fetcher.mock.calls[0]?.[1];
  expect(init?.credentials).toBe('include');
  expect(init?.cache).toBe('no-store');
});

it('trims search and hash from the base URL and ensures a trailing slash', async () => {
  const fetcher = vi.fn<typeof fetch>().mockResolvedValue(okResponse());
  const client = createHttpClient(
    'http://example.com/backend?x=1#frag',
    fetcher,
  );

  await client.request('health');

  expect(fetcher.mock.calls[0]?.[0]?.toString()).toBe(
    'http://example.com/backend/api/v1/health',
  );
});

it.each(['javascript:alert(1)', 'https://user:password@example.com'])(
  'rejects unsafe base URL %s',
  (url) => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(okResponse());
    expect(() => createHttpClient(url, fetcher)).toThrow(
      'Invalid API base URL',
    );
  },
);

it('propagates a caller abort signal to the fetcher', async () => {
  const controller = new AbortController();
  controller.abort();
  const fetcher = vi
    .fn<typeof fetch>()
    .mockRejectedValue(new DOMException('Aborted', 'AbortError'));

  await expect(
    createHttpClient('http://example.com/', fetcher).request('chat', {
      signal: controller.signal,
    }),
  ).rejects.toMatchObject({ name: 'AbortError' });
});

it('normalizes a non-ok response into an HttpError', async () => {
  const fetcher = vi.fn<typeof fetch>().mockResolvedValue(
    new Response(JSON.stringify({ error: { code: 'UPSTREAM_ERROR' } }), {
      status: 503,
      headers: { 'Content-Type': 'application/json' },
    }),
  );

  await expect(
    createHttpClient('http://example.com/', fetcher).request('chat'),
  ).rejects.toBeInstanceOf(HttpError);
});
