import { createParser } from 'eventsource-parser';

import { HttpError, responseError } from '@enterprise-rag/http';

import { EventClientError } from './errors';
import type {
  DecodedEvent,
  EventClient,
  EventClientOptions,
  EventSubscription,
  SseFrame,
  SubscribeOptions,
} from './types';

function positive(value: number, name: string): number {
  if (!Number.isSafeInteger(value) || value <= 0 || value > 2_147_483_647) {
    throw new Error(`Invalid event client option: ${name}`);
  }
  return value;
}

/**
 * 创建纯传输客户端：负责 SSE 与连接寿命，业务状态由注入的 decode 解释。
 * 每次订阅最多一次 Fetch；id/retry 字段不会触发自动重连或生成请求重放。
 */
export function createEventClient(
  baseUrl: string,
  options: EventClientOptions = {},
): EventClient {
  const origin = new URL(baseUrl);
  if (
    !['http:', 'https:'].includes(origin.protocol) ||
    origin.username ||
    origin.password
  ) {
    throw new Error('Invalid event API base URL');
  }
  origin.search = '';
  origin.hash = '';
  if (!origin.pathname.endsWith('/')) origin.pathname += '/';
  const fetcher = options.fetcher ?? fetch;
  const connectMs = positive(
    options.connectTimeoutMs ?? 10_000,
    'connectTimeoutMs',
  );
  const idleMs = positive(options.idleTimeoutMs ?? 45_000, 'idleTimeoutMs');
  const maxCharacters = positive(
    options.maxEventCharacters ?? 2 * 1024 * 1024,
    'maxEventCharacters',
  );
  const totalMs =
    options.totalTimeoutMs === undefined
      ? undefined
      : positive(options.totalTimeoutMs, 'totalTimeoutMs');

  function subscribe<T>(
    path: string,
    request: SubscribeOptions<T>,
  ): EventSubscription<T> {
    // 认证 Cookie 仅发往配置的 API 前缀，调用者不能覆盖目标主机或跳出部署子路径。
    if (!path || path.startsWith('/') || /[?#\\]/.test(path))
      throw new Error('Invalid event API path');
    const url = new URL(`api/v1/${path}`, origin);
    const prefix = new URL('api/v1/', origin);
    if (
      url.origin !== prefix.origin ||
      !url.pathname.startsWith(prefix.pathname) ||
      url.hash
    ) {
      throw new Error('Invalid event API path');
    }
    const controller = new AbortController();
    const signal = request.signal
      ? AbortSignal.any([request.signal, controller.signal])
      : controller.signal;
    let consumed = false;

    async function* receive(): AsyncGenerator<T> {
      if (consumed)
        throw new Error('Event subscription can only be consumed once');
      consumed = true;
      let reader: ReadableStreamDefaultReader<Uint8Array> | undefined;
      let response: Response | undefined;
      let connecting: ReturnType<typeof setTimeout> | undefined;
      let idle: ReturnType<typeof setTimeout> | undefined;
      let total: ReturnType<typeof setTimeout> | undefined;
      let terminal = false;
      let stateFinished = false;
      const change = (
        state: Parameters<NonNullable<typeof request.onStateChange>>[0],
      ) => {
        request.onStateChange?.(state);
        if (['closed', 'cancelled', 'interrupted', 'error'].includes(state))
          stateFinished = true;
      };
      const renewIdle = () => {
        clearTimeout(idle);
        idle = setTimeout(
          () => controller.abort(new EventClientError('IDLE_TIMEOUT')),
          idleMs,
        );
      };
      try {
        signal.throwIfAborted();
        change('connecting');
        connecting = setTimeout(
          () => controller.abort(new EventClientError('CONNECT_TIMEOUT')),
          connectMs,
        );
        if (totalMs !== undefined)
          total = setTimeout(
            () => controller.abort(new EventClientError('DEADLINE_EXCEEDED')),
            totalMs,
          );
        const headers = new Headers(request.headers);
        headers.set('Accept', 'text/event-stream');
        response = await fetcher(url, {
          method: request.method ?? 'GET',
          ...(request.body === undefined ? {} : { body: request.body }),
          headers,
          signal,
          credentials: 'include',
          cache: 'no-store',
          redirect: 'error',
        });
        signal.throwIfAborted();
        // 错误 Envelope 沿用公共归一化；错误体读取仍受连接/业务超时控制。
        if (!response.ok) throw await responseError(response);
        if (
          response.headers
            .get('Content-Type')
            ?.split(';')[0]
            ?.trim()
            .toLowerCase() !== 'text/event-stream' ||
          !response.body
        ) {
          throw new EventClientError('PROTOCOL_ERROR');
        }
        clearTimeout(connecting);
        reader = response.body.getReader();
        renewIdle();
        change('open');
        const queue: SseFrame[] = [];
        const protocolError = () => {
          throw new EventClientError('PROTOCOL_ERROR');
        };
        const parser = createParser({
          maxBufferSize: maxCharacters,
          onEvent(frame) {
            if (queue.length >= 1024) protocolError();
            queue.push({
              event: frame.event ?? 'message',
              data: frame.data,
              ...(frame.id === undefined ? {} : { id: frame.id }),
            });
            renewIdle();
          },
          onComment: renewIdle,
          // retry 只是协议提示；本包不会自动重连，更不会重发 POST。
          onRetry() {},
          onError: protocolError,
        });
        const decoder = new TextDecoder('utf-8', { fatal: true });
        while (!terminal) {
          const part = await reader.read();
          signal.throwIfAborted();
          if (part.done) {
            // 不 flush 未闭合 SSE 帧，缺失业务终态必须由调用方回查。
            throw new EventClientError('INTERRUPTED');
          }
          let text: string;
          try {
            text = decoder.decode(part.value, { stream: true });
          } catch {
            throw new EventClientError('PROTOCOL_ERROR');
          }
          // 分段喂正式解析器，避免一个大网络 chunk 产生无界待处理队列。
          for (
            let offset = 0;
            offset < text.length && !terminal;
            offset += 4096
          ) {
            parser.feed(text.slice(offset, offset + 4096));
            for (const frame of queue.splice(0)) {
              signal.throwIfAborted();
              if (terminal) throw new EventClientError('PROTOCOL_ERROR');
              let decoded: DecodedEvent<T>;
              try {
                decoded = request.decode(frame);
              } catch {
                throw new EventClientError('PROTOCOL_ERROR');
              }
              terminal = decoded.terminal;
              if (terminal) change('closed');
              yield decoded.value;
            }
          }
        }
      } catch (error) {
        const cause: unknown = signal.aborted ? signal.reason : error;
        if (cause instanceof EventClientError || cause instanceof HttpError) {
          change(
            cause instanceof EventClientError && cause.code === 'INTERRUPTED'
              ? 'interrupted'
              : 'error',
          );
          throw cause;
        }
        if (signal.aborted) {
          change('cancelled');
          throw new DOMException('Event subscription cancelled', 'AbortError');
        }
        change('error');
        throw new EventClientError('CONNECTION_FAILED');
      } finally {
        clearTimeout(connecting);
        clearTimeout(idle);
        clearTimeout(total);
        // for-await 提前 break 也必须释放网络与 reader；关闭读取不代表取消了后端执行。
        controller.abort();
        if (reader) {
          await reader.cancel().catch(() => undefined);
          reader.releaseLock();
        } else if (response?.body && !response.body.locked) {
          await response.body.cancel().catch(() => undefined);
        }
        if (!stateFinished) change(terminal ? 'closed' : 'cancelled');
      }
    }
    return {
      events: { [Symbol.asyncIterator]: receive },
      close: () => controller.abort(),
    };
  }
  return { subscribe };
}
