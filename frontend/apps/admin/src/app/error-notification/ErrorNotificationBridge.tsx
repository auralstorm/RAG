import { App } from 'antd';
import { useEffect } from 'react';

import { subscribeHttpError } from './bus';

const DEDUP_WINDOW_MS = 3000;
const recentKeys = new Map<string, number>();

type NoticeType = 'warning' | 'error';

function classify(status: number): { type: NoticeType; title: string } {
  switch (status) {
    case 403:
      return { type: 'warning', title: '暂无访问权限' };
    case 404:
      return { type: 'error', title: '资源不存在或已被删除' };
    case 409:
      return { type: 'warning', title: '配置或权限已变化' };
    case 422:
      return { type: 'error', title: '提交内容未通过校验' };
    default:
      if (status >= 500 || status === 0)
        return { type: 'error', title: '服务暂时不可用，请稍后重试' };
      return { type: 'error', title: '请求处理失败' };
  }
}

/**
 * 挂载在 AntdApp 内部：订阅客户端错误事件，用应用级 notification 兜底提示。
 * 401 会话失效交会话边界处理，不在此弹普通通知；表单级校验仍由页面按需回写。
 */
export function ErrorNotificationBridge() {
  const { notification } = App.useApp();

  useEffect(() => {
    return subscribeHttpError((error, context) => {
      if (error.status === 401) return;

      const { type, title } = classify(error.status);
      const dedupKey = `${error.status}:${error.code ?? ''}:${error.requestId ?? context.path}`;
      const now = Date.now();
      const lastShown = recentKeys.get(dedupKey);
      if (lastShown !== undefined && now - lastShown < DEDUP_WINDOW_MS) return;
      recentKeys.set(dedupKey, now);

      const description = error.requestId
        ? `${error.message}（请求编号：${error.requestId}）`
        : error.message;

      notification[type]({
        title,
        description,
        placement: 'topRight',
        duration: 4.5,
        key: dedupKey,
      });
    });
  }, [notification]);

  return null;
}
