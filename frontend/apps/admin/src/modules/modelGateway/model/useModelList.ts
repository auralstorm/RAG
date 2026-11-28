import { useEffect, useState } from 'react';

import { businessClient } from '@admin/api/businessClient';
import {
  HttpError,
  type ModelAdminView,
  type ProviderAdminView,
} from '@enterprise-rag/api-client';

type DeniedStatus = 401 | 403;

function deniedStatus(error: unknown): DeniedStatus | undefined {
  return error instanceof HttpError &&
    (error.status === 401 || error.status === 403)
    ? error.status
    : undefined;
}

export interface ProviderOptionsState {
  readonly providers: readonly ProviderAdminView[];
  readonly accessDenied?: DeniedStatus;
}

/** 模型页供应商下拉选项，挂载时拉取一次。 */
export function useProviderOptions(): ProviderOptionsState {
  const [providers, setProviders] = useState<readonly ProviderAdminView[]>([]);
  const [accessDenied, setAccessDenied] = useState<DeniedStatus>();

  useEffect(() => {
    const controller = new AbortController();
    void businessClient.providers
      .list({ page: 1, page_size: 100 }, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        setProviders(result.items);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setAccessDenied(deniedStatus(error));
      });
    return () => controller.abort();
  }, []);

  return accessDenied === undefined
    ? { providers }
    : { providers, accessDenied };
}

export interface ModelListState {
  readonly items: readonly ModelAdminView[];
  readonly total: number;
  readonly loading: boolean;
  readonly error: boolean;
  readonly accessDenied?: DeniedStatus;
}

/** 按供应商、分页与刷新键拉取模型列表，旧响应不覆盖新数据。 */
export function useModelList(
  providerId: string | undefined,
  page: number,
  refreshKey: number,
): ModelListState {
  const queryKey = providerId
    ? JSON.stringify([providerId, page, refreshKey])
    : null;
  const [snapshot, setSnapshot] = useState<{
    readonly queryKey: string;
    readonly items: readonly ModelAdminView[];
    readonly total: number;
    readonly error: boolean;
    readonly accessDenied?: DeniedStatus;
  }>();

  useEffect(() => {
    if (!providerId || !queryKey) return;
    const controller = new AbortController();
    void businessClient.models
      .list(providerId, { page, page_size: 20 }, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        setSnapshot({
          queryKey,
          items: result.items,
          total: result.total,
          error: false,
        });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        const denied = deniedStatus(error);
        setSnapshot({
          queryKey,
          items: [],
          total: 0,
          error: denied === undefined,
          ...(denied === undefined ? {} : { accessDenied: denied }),
        });
      });
    return () => controller.abort();
  }, [providerId, page, queryKey]);

  const current =
    queryKey && snapshot?.queryKey === queryKey ? snapshot : undefined;
  return {
    items: current?.items ?? [],
    total: current?.total ?? 0,
    loading: queryKey !== null && current === undefined,
    error: current?.error ?? false,
    ...(current?.accessDenied === undefined
      ? {}
      : { accessDenied: current.accessDenied }),
  };
}
