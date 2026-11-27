export type EventClientErrorCode =
  | 'CONNECT_TIMEOUT'
  | 'IDLE_TIMEOUT'
  | 'DEADLINE_EXCEEDED'
  | 'PROTOCOL_ERROR'
  | 'INTERRUPTED'
  | 'CONNECTION_FAILED';

const messages: Record<EventClientErrorCode, string> = {
  CONNECT_TIMEOUT: '实时连接建立超时。',
  IDLE_TIMEOUT: '实时连接长时间未收到事件或心跳。',
  DEADLINE_EXCEEDED: '实时请求超过业务时限。',
  PROTOCOL_ERROR: '实时响应不符合事件协议。',
  INTERRUPTED: '实时连接在业务完成前中断，请回查当前状态。',
  CONNECTION_FAILED: '实时连接失败，请回查当前状态。',
};

/** 只暴露固定安全摘要，不附带原始事件、供应商正文或认证信息。 */
export class EventClientError extends Error {
  constructor(readonly code: EventClientErrorCode) {
    super(messages[code]);
    this.name = 'EventClientError';
  }
}
