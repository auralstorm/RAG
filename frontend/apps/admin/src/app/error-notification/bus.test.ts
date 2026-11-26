import { describe, expect, it, vi } from 'vitest';

import { HttpError } from '@enterprise-rag/api-client';

import { notifyHttpError, subscribeHttpError } from './bus';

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
});
