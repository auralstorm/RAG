import { expect, it, vi } from 'vitest';

import { createEventClient } from './client';
import { EventClientError } from './errors';

function streamResponse(chunks: readonly Uint8Array[], delayMs = 0): Response {
  let index = 0;
  return new Response(
    new ReadableStream<Uint8Array>({
      async pull(controller) {
        const chunk = chunks[index];
        if (!chunk) {
          controller.close();
          return;
        }
        index += 1;
        if (delayMs > 0)
          await new Promise((resolve) => setTimeout(resolve, delayMs));
        controller.enqueue(chunk);
      },
    }),
    {
      status: 200,
      headers: { 'Content-Type': 'text/event-stream; charset=utf-8' },
    },
  );
}

function utf8Chunks(text: string, boundaries: readonly number[]): Uint8Array[] {
  const bytes = new TextEncoder().encode(text);
  const cuts = [0, ...boundaries, bytes.length];
  return cuts
    .slice(0, -1)
    .map((start, index) => bytes.slice(start, cuts[index + 1]));
}

async function readEvents<T>(events: AsyncIterable<T>): Promise<T[]> {
  const values: T[] = [];
  for await (const value of events) values.push(value);
  return values;
}

const decode = (frame: { event: string; data: string }) => ({
  value: JSON.parse(frame.data) as { readonly text: string },
  terminal: frame.event === 'complete',
});

it('parses split UTF-8 SSE frames and ignores heartbeat comments', async () => {
  const payload = [
    ': heartbeat\n\n',
    'event: delta\ndata: {"text":"你"}\n\n',
    'event: delta\ndata: {"text":"好"}\n\n',
    'event: complete\ndata: {"text":"done"}\n\n',
  ].join('');
  const encoded = new TextEncoder().encode(payload);
  const client = createEventClient('https://example.test/', {
    fetcher: vi
      .fn<typeof fetch>()
      .mockResolvedValue(
        streamResponse(
          utf8Chunks(payload, [
            encoded.indexOf(0xe4),
            encoded.indexOf(0xe4) + 1,
          ]),
        ),
      ),
  });

  const subscription = client.subscribe('chat/messages', {
    method: 'POST',
    decode,
  });
  await expect(readEvents(subscription.events)).resolves.toEqual([
    { text: '你' },
    { text: '好' },
    { text: 'done' },
  ]);
});

it('treats EOF before a business terminal as an interruption', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValue(
      streamResponse(
        utf8Chunks('event: delta\ndata: {"text":"partial"}\n\n', []),
      ),
    );
  const client = createEventClient('https://example.test/', { fetcher });

  await expect(
    readEvents(client.subscribe('chat/messages', { decode }).events),
  ).rejects.toMatchObject({ code: 'INTERRUPTED' });
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it('does not reconnect or replay a POST after connection failure', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockRejectedValue(new TypeError('network down'));
  const client = createEventClient('https://example.test/', { fetcher });

  await expect(
    readEvents(
      client.subscribe('chat/messages', { method: 'POST', body: '{}', decode })
        .events,
    ),
  ).rejects.toMatchObject({ code: 'CONNECTION_FAILED' });
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it('surfaces HTTP error envelopes without attempting SSE parsing', async () => {
  const response = new Response(
    JSON.stringify({
      error: {
        code: 'ACCESS_DENIED',
        message: '无权访问',
        request_id: '00000000-0000-4000-8000-000000000001',
        retryable: false,
        details: {},
      },
    }),
    { status: 403, headers: { 'Content-Type': 'application/json' } },
  );
  const client = createEventClient('https://example.test/', {
    fetcher: vi.fn<typeof fetch>().mockResolvedValue(response),
  });

  await expect(
    readEvents(client.subscribe('chat/messages', { decode }).events),
  ).rejects.toMatchObject({
    name: 'HttpError',
    status: 403,
    code: 'ACCESS_DENIED',
  });
});

it('rejects a JSON response where the endpoint promised an SSE stream', async () => {
  const client = createEventClient('https://example.test/', {
    fetcher: vi.fn<typeof fetch>().mockResolvedValue(new Response('{}')),
  });

  await expect(
    readEvents(client.subscribe('chat/messages', { decode }).events),
  ).rejects.toMatchObject({
    code: 'PROTOCOL_ERROR',
  });
});

it('rejects typed events when the injected business decoder refuses their payload', async () => {
  const payload =
    'event: delta\ndata: {"text":"unexpected"}\n\n' +
    'event: complete\ndata: {"text":"done"}\n\n';
  const client = createEventClient('https://example.test/', {
    fetcher: vi
      .fn<typeof fetch>()
      .mockResolvedValue(streamResponse(utf8Chunks(payload, []))),
  });

  await expect(
    readEvents(
      client.subscribe('chat/messages', {
        decode(frame) {
          if (frame.event === 'delta')
            throw new Error('unknown version or malformed payload');
          return decode(frame);
        },
      }).events,
    ),
  ).rejects.toMatchObject({ code: 'PROTOCOL_ERROR' });
});

it('close only cancels local receipt and reports AbortError', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValue(
      streamResponse(
        utf8Chunks('event: delta\ndata: {"text":"partial"}\n\n', []),
        50,
      ),
    );
  const states: string[] = [];
  const client = createEventClient('https://example.test/', { fetcher });
  const subscription = client.subscribe('chat/messages', {
    decode,
    onStateChange: (state) => states.push(state),
  });
  const receiving = readEvents(subscription.events);
  await new Promise((resolve) => setTimeout(resolve, 5));
  subscription.close();

  await expect(receiving).rejects.toMatchObject({ name: 'AbortError' });
  expect(states).toContain('cancelled');
});

it('enforces an idle heartbeat deadline', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValue(streamResponse(utf8Chunks(': heartbeat\n\n', []), 20));
  const client = createEventClient('https://example.test/', {
    fetcher,
    idleTimeoutMs: 5,
  });

  await expect(
    readEvents(client.subscribe('chat/messages', { decode }).events),
  ).rejects.toMatchObject(new EventClientError('IDLE_TIMEOUT'));
});

it('rejects paths that can escape the configured API origin', () => {
  const client = createEventClient('https://example.test/backend');
  expect(() => client.subscribe('/chat/messages', { decode })).toThrow(
    'Invalid event API path',
  );
  expect(() => client.subscribe('../admin', { decode })).toThrow(
    'Invalid event API path',
  );
  expect(() => client.subscribe('chat/messages#leak', { decode })).toThrow(
    'Invalid event API path',
  );
});
