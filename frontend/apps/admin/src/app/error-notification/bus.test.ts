import { describe, expect, it, vi } from 'vitest';

import { HttpError } from '@enterprise-rag/api-client';

import { consumeHttpError, notifyHttpError, subscribeHttpError } from './bus';

describe('HTTP error notification bus', () => {
  it('publishes to current subscribers and stops after unsubscribe', () => {
    const first = vi.fn();
    const second = vi.fn();
    const unsubscribe = subscribeHttpError(first);
    subscribeHttpError(second);
    const error = new HttpError(403);
    const context = { method: 'GET', path: 'admin/providers' };

    notifyHttpError(error, context);
    unsubscribe();
    notifyHttpError(error, context);

    expect(first).toHaveBeenCalledTimes(1);
    expect(second).toHaveBeenCalledTimes(2);
    expect(first).toHaveBeenCalledWith(error, context);
  });

  it('does not broadcast errors already consumed by the business layer', () => {
    const handler = vi.fn();
    subscribeHttpError(handler);
    const error = new HttpError(500);
    const context = { method: 'POST', path: 'admin/kb' };

    consumeHttpError(error);
    notifyHttpError(error, context);

    expect(handler).not.toHaveBeenCalled();
  });

  it('still broadcasts a different unconsumed error instance', () => {
    const handler = vi.fn();
    subscribeHttpError(handler);
    const consumed = new HttpError(500);
    const fresh = new HttpError(500);
    const context = { method: 'GET', path: 'admin/kb' };

    consumeHttpError(consumed);
    notifyHttpError(consumed, context);
    notifyHttpError(fresh, context);

    expect(handler).toHaveBeenCalledTimes(1);
    expect(handler).toHaveBeenCalledWith(fresh, context);
  });
});
