/** SSE 传输帧；id 只作协议数据，不表示服务端支持持久回放。 */
export interface SseFrame {
  readonly event: string;
  readonly data: string;
  readonly id?: string;
}

/** 由业务解码器明确指出终态，传输层不猜测 Chat/任务的事件名称。 */
export interface DecodedEvent<T> {
  readonly value: T;
  readonly terminal: boolean;
}

export type ConnectionState =
  'connecting' | 'open' | 'closed' | 'cancelled' | 'interrupted' | 'error';

export interface EventClientOptions {
  /** 注入 Fetch 便于测试或部署适配；不会复用普通 HTTP 的 10 秒总超时。 */
  readonly fetcher?: typeof fetch;
  /** 从发起连接到收到响应头的上限，缺省 10 秒。 */
  readonly connectTimeoutMs?: number;
  /** 两个完整事件/注释心跳之间的上限，缺省 45 秒。 */
  readonly idleTimeoutMs?: number;
  /** 整个订阅的可选时限；未提供时由业务截止时间或用户取消控制。 */
  readonly totalTimeoutMs?: number;
  /** 正式解析器未完成事件的字符上限，缺省 2 MiB 字符。 */
  readonly maxEventCharacters?: number;
}

export interface SubscribeOptions<T> {
  readonly method?: 'GET' | 'POST';
  /** Cookie 由 Fetch 携带；CSRF 等当前认证信息由应用注入，禁止放进 URL。 */
  readonly headers?: HeadersInit;
  readonly body?: string;
  readonly signal?: AbortSignal;
  /** 必须校验业务版本、事件名/载荷、资源绑定、顺序和终态；异常统一为协议错误。 */
  readonly decode: (frame: SseFrame) => DecodedEvent<T>;
  readonly onStateChange?: (state: ConnectionState) => void;
}

export interface EventSubscription<T> {
  /** 惰性启动且仅可消费一次；无业务终态的 EOF 会抛出 INTERRUPTED。 */
  readonly events: AsyncIterable<T>;
  /** 仅取消本地接收，幂等；取消服务端执行须另走业务接口并确认。 */
  close(): void;
}

export interface EventClient {
  /** 相对 API 路径，不接受外部 URL；不重连、不重发生成 POST。 */
  subscribe<T>(
    path: string,
    options: SubscribeOptions<T>,
  ): EventSubscription<T>;
}
