import { useQuery } from '@tanstack/react-query';

import { businessClient } from '@admin/api/businessClient';
import { OPTION_STALE_TIME_MS } from '@admin/app/query';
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
  const { data, error } = useQuery({
    queryKey: ['providers', 'options'],
    queryFn: ({ signal }) =>
      businessClient.providers.list({ page: 1, page_size: 100 }, signal),
    staleTime: OPTION_STALE_TIME_MS,
  });

  const denied = deniedStatus(error);
  return denied === undefined
    ? { providers: data?.items ?? [] }
    : { providers: data?.items ?? [], accessDenied: denied };
}

export interface ModelListState {
  readonly items: readonly ModelAdminView[];
  readonly total: number;
  readonly loading: boolean;
  readonly error: boolean;
  readonly accessDenied?: DeniedStatus;
}

/** 按供应商、分页与刷新键拉取模型列表；未选供应商时不请求。 */
export function useModelList(
  providerId: string | undefined,
  page: number,
  refreshKey: number,
): ModelListState {
  const { data, isPending, isError, error } = useQuery({
    enabled: providerId !== undefined,
    queryKey: ['models', 'list', providerId, page, refreshKey],
    queryFn: ({ signal }) => {
      if (!providerId) throw new Error('Provider ID is required');
      return businessClient.models.list(
        providerId,
        { page, page_size: 20 },
        signal,
      );
    },
  });

  const denied = deniedStatus(error);
  return {
    items: data?.items ?? [],
    total: data?.total ?? 0,
    loading: providerId !== undefined && isPending,
    error: isError && denied === undefined,
    ...(denied === undefined ? {} : { accessDenied: denied }),
  };
}
