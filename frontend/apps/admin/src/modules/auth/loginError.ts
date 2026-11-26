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

/** 将登录接口失败归一为通知文案；面向用户，不暴露请求编号。 */
export function describeLoginError(error: unknown): LoginErrorNotice {
  if (error instanceof HttpError) {
    const title = error.status === 429 ? '登录过于频繁' : '登录失败';
    // 401 统一使用模糊的凭据错误提示，不透传后端笼统的“请先登录”。
    const description =
      error.status === 401
        ? fallbackMessage(401)
        : error.message || fallbackMessage(error.status);
    return { title, description };
  }
  return { title: '登录失败', description: fallbackMessage(0) };
}
