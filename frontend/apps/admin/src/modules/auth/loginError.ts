import { HttpError } from '@enterprise-rag/api-client';

export interface LoginErrorNotice {
  readonly title: string;
  readonly description: string;
}

function fallbackMessage(status: number): string {
  if (status === 429) return '登录过于频繁，请稍后再试。';
  if (status === 401) return '账号或密码不正确，请检查后重试。';
  return '暂时无法登录，请稍后重试或联系管理员。';
}

/** 将登录接口失败归一为通知文案：保留可理解原因与请求编号。 */
export function describeLoginError(error: unknown): LoginErrorNotice {
  if (error instanceof HttpError) {
    const title = error.status === 429 ? '登录过于频繁' : '登录失败';
    const base = error.message || fallbackMessage(error.status);
    const description = error.requestId
      ? `${base}（请求编号：${error.requestId}）`
      : base;
    return { title, description };
  }
  return { title: '登录失败', description: fallbackMessage(0) };
}
