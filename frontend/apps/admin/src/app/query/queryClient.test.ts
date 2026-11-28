import { describe, expect, it } from 'vitest';

import { HttpError } from '@enterprise-rag/api-client';

import {
  createAdminQueryClient,
  QUERY_GC_TIME_MS,
  QUERY_STALE_TIME_MS,
  shouldRetryQuery,
} from './queryClient';

function envelope(retryable: boolean) {
  return {
    code: 'UPSTREAM_UNAVAILABLE',
    message: 'upstream unavailable',
    request_id: '12345678-1234-1234-1234-123456789012',
    retryable,
    details: {},
  };
}

describe('shouldRetryQuery', () => {
  it.each([401, 403, 404, 409, 422])('does not retry %i', (status) => {
    expect(shouldRetryQuery(new HttpError(status))).toBe(false);
  });

  it('retries network failures (status 0)', () => {
    expect(shouldRetryQuery(new HttpError(0))).toBe(true);
  });

  it('retries 5xx only when retryable', () => {
    expect(shouldRetryQuery(new HttpError(503, envelope(true)))).toBe(true);
    expect(shouldRetryQuery(new HttpError(500, envelope(false)))).toBe(false);
  });

  it('does not retry other 4xx client errors', () => {
    expect(shouldRetryQuery(new HttpError(400))).toBe(false);
  });

  it('falls back to retry for non-HttpError failures', () => {
    expect(shouldRetryQuery(new Error('boom'))).toBe(true);
  });
});

describe('createAdminQueryClient', () => {
  it('applies locked query defaults and disables mutation retries', () => {
    const client = createAdminQueryClient();
    const options = client.getDefaultOptions();

    expect(options.queries?.staleTime).toBe(QUERY_STALE_TIME_MS);
    expect(options.queries?.gcTime).toBe(QUERY_GC_TIME_MS);
    expect(options.queries?.refetchOnWindowFocus).toBe(false);
    expect(options.queries?.refetchOnReconnect).toBe(true);
    expect(options.mutations?.retry).toBe(0);
  });

  it('allows at most one retry for a retryable query failure', () => {
    const client = createAdminQueryClient();
    const retry = client.getDefaultOptions().queries?.retry;
    expect(typeof retry).toBe('function');
    const retryFn = retry as (attempt: number, error: unknown) => boolean;
    const error = new HttpError(0);

    expect(retryFn(0, error)).toBe(true);
    expect(retryFn(1, error)).toBe(false);
  });
});
