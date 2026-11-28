import { QueryClient } from '@tanstack/react-query';

import { HttpError } from '@enterprise-rag/api-client';

/** 列表 / 详情默认新鲜窗口（毫秒）。 */
export const QUERY_STALE_TIME_MS = 30_000;
/** 全局选项类（如向量模型选项）新鲜窗口（毫秒），在具体查询上覆盖。 */
export const OPTION_STALE_TIME_MS = 60_000;
/** 未观测缓存的回收时间（毫秒，v5 默认 5min）。 */
export const QUERY_GC_TIME_MS = 300_000;
/** 查询最大重试次数；写操作（mutation）不自动重试。 */
const MAX_RETRY_ATTEMPTS = 1;

/** 客户端 / 权限 / 冲突 / 校验错误重试无意义，不进入重试。 */
const NO_RETRY_STATUS = new Set([401, 403, 404, 409, 422]);

/**
 * 判定查询失败是否值得重试。
 * - 401/403/404/409/422：不重试；
 * - 网络错误（status 0）：重试；
 * - 5xx：仅当后端标记 `retryable` 时重试；
 * - 其余 4xx 客户端错误：不重试。
 * 重试白名单与通知桥分流口径保持一致。
 */
export function shouldRetryQuery(error: unknown): boolean {
  if (!(error instanceof HttpError)) return true;
  if (NO_RETRY_STATUS.has(error.status)) return false;
  if (error.status === 0) return true;
  if (error.status >= 500) return error.retryable;
  return false;
}

/**
 * 集中构造 Admin 的 QueryClient。策略基线见
 * ADR-0017 与异常分层方案第 4 节；不在各 Hook 分散设置默认值。
 * 错误兜底仍走 api-client `onError → 事件总线 → 通知桥`，Query 层不另起通知通道。
 */
export function createAdminQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: QUERY_STALE_TIME_MS,
        gcTime: QUERY_GC_TIME_MS,
        retry: (failureCount, error) =>
          failureCount < MAX_RETRY_ATTEMPTS && shouldRetryQuery(error),
        retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 3000),
        refetchOnWindowFocus: false,
        refetchOnReconnect: true,
        refetchOnMount: true,
      },
      mutations: {
        // 写操作幂等性不保证，不自动重试；由业务按需显式重试。
        retry: 0,
      },
    },
  });
}
