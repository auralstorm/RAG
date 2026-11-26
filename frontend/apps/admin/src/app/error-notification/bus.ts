import type { ApiErrorContext, HttpError } from '@enterprise-rag/api-client';

type HttpErrorHandler = (error: HttpError, context: ApiErrorContext) => void;

const listeners = new Set<HttpErrorHandler>();

/** 订阅业务请求失败事件；返回退订函数。 */
export function subscribeHttpError(handler: HttpErrorHandler): () => void {
  listeners.add(handler);
  return () => {
    listeners.delete(handler);
  };
}

/** 由客户端错误钩子调用，向应用层广播失败事件。 */
export function notifyHttpError(
  error: HttpError,
  context: ApiErrorContext,
): void {
  for (const listener of listeners) listener(error, context);
}
