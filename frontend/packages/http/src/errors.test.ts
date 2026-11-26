// @vitest-environment node
import { expect, it } from 'vitest';

import { HttpError, responseError } from './errors';

const VALID_REQUEST_ID = '12345678-1234-4321-8123-123456789abc';
const VALID_TRACE_ID = '1234567890abcdef1234567890abcdef';

it('reads a validated public error envelope and correlation headers', async () => {
  const response = new Response(
    JSON.stringify({
      error: {
        code: 'API_VALIDATION_ERROR',
        message: '请求参数不合法',
        request_id: VALID_REQUEST_ID,
        retryable: true,
        details: { error_count: 1 },
      },
    }),
    {
      status: 422,
      headers: {
        'Content-Type': 'application/json',
        'X-Request-ID': VALID_REQUEST_ID,
        'X-Trace-ID': VALID_TRACE_ID,
      },
    },
  );

  const error = await responseError(response);

  expect(error).toBeInstanceOf(HttpError);
  expect(error).toMatchObject({
    status: 422,
    code: 'API_VALIDATION_ERROR',
    message: '请求参数不合法',
    requestId: VALID_REQUEST_ID,
    traceId: VALID_TRACE_ID,
    retryable: true,
    details: { error_count: 1 },
  });
});

it('falls back to a status-only message for a malformed envelope', async () => {
  const response = new Response(
    JSON.stringify({
      error: {
        code: 'INTERNAL_ERROR',
        message: 'private diagnostic',
        request_id: 'not-a-uuid',
        retryable: false,
        details: {},
      },
    }),
    { status: 500, headers: { 'Content-Type': 'application/json' } },
  );

  const error = await responseError(response);

  expect(error).toMatchObject({
    status: 500,
    message: 'HTTP request failed (500)',
    code: undefined,
    requestId: undefined,
    retryable: false,
    details: {},
  });
});

it('keeps a valid request id from headers even when the body is non-JSON', async () => {
  const response = new Response('<html>private upstream diagnostic</html>', {
    status: 503,
    headers: {
      'Content-Type': 'text/html',
      'X-Request-ID': VALID_REQUEST_ID,
      'X-Trace-ID': 'invalid-trace',
    },
  });

  const error = await responseError(response);

  expect(error).toMatchObject({
    status: 503,
    message: 'HTTP request failed (503)',
    requestId: VALID_REQUEST_ID,
    traceId: undefined,
    retryable: false,
  });
});

it('defaults retryable to false and details to an empty object', async () => {
  const response = new Response(null, { status: 502 });
  const error = await responseError(response);

  expect(error.retryable).toBe(false);
  expect(error.details).toEqual({});
});
