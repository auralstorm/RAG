import { App } from 'antd';
import { useEffect, useRef } from 'react';

import { subscribeHttpError } from './bus';

const DEDUP_WINDOW_MS = 3000;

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
  const recentKeys = useRef(new Map<string, number>());

  useEffect(() => {
    return subscribeHttpError((error, context) => {
      if (error.status === 401) return;

      const { type, title } = classify(error.status);
      const dedupKey = `${error.status}:${error.code ?? ''}:${context.method}:${context.path}`;
      const now = Date.now();
      for (const [key, shownAt] of recentKeys.current) {
        if (now - shownAt >= DEDUP_WINDOW_MS) recentKeys.current.delete(key);
      }
      const lastShown = recentKeys.current.get(dedupKey);
      if (lastShown !== undefined && now - lastShown < DEDUP_WINDOW_MS) return;
      if (recentKeys.current.size >= 500) {
        const oldest = recentKeys.current.keys().next().value;
        if (oldest !== undefined) recentKeys.current.delete(oldest);
      }
      recentKeys.current.set(dedupKey, now);

      notification[type]({
        title,
        description: error.message,
        placement: 'topRight',
        duration: 4.5,
        key: dedupKey,
      });
    });
  }, [notification]);

  return null;
}
