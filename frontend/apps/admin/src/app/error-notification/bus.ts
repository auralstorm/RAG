import type { ApiErrorContext, HttpError } from '@enterprise-rag/api-client';

type HttpErrorHandler = (error: HttpError, context: ApiErrorContext) => void;

const listeners = new Set<HttpErrorHandler>();
/** 业务层已接手呈现的错误，不再进入兜底通知；随错误对象回收。 */
const consumedErrors = new WeakSet<HttpError>();

/** 订阅业务请求失败事件；返回退订函数。 */
export function subscribeHttpError(handler: HttpErrorHandler): () => void {
  listeners.add(handler);
  return () => {
    listeners.delete(handler);
  };
}

/**
 * 标记错误已由业务层接手（区域 Result、专属文案或权限收窄），
 * 通知桥不再对其兜底弹出，避免双重提示。
 */
export function consumeHttpError(error: HttpError): void {
  consumedErrors.add(error);
}

/** 由客户端错误钩子调用，向应用层广播失败事件；已消费错误不再广播。 */
export function notifyHttpError(
  error: HttpError,
  context: ApiErrorContext,
): void {
  if (consumedErrors.has(error)) return;
  for (const listener of listeners) listener(error, context);
}
