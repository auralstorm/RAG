import { useQuery } from '@tanstack/react-query';

import { businessClient } from '@admin/api/businessClient';
import { HttpError, type ProviderAdminView } from '@enterprise-rag/api-client';

import type { RegistryStatus } from '../registryMeta';

export interface ProviderListQuery {
  readonly page: number;
  readonly page_size: number;
  readonly name?: string;
  readonly provider_type?: string;
  readonly status?: RegistryStatus;
}

type DeniedStatus = 401 | 403;

type ProviderListState =
  | {
      readonly status: 'loading';
      readonly items: readonly ProviderAdminView[];
      readonly total: number;
    }
  | {
      readonly status: 'ready';
      readonly items: readonly ProviderAdminView[];
      readonly total: number;
    }
  | {
      readonly status: 'error';
      readonly items: readonly ProviderAdminView[];
      readonly total: number;
      readonly requestId?: string;
      readonly accessDenied?: DeniedStatus;
    };

function deniedStatus(error: unknown): DeniedStatus | undefined {
  return error instanceof HttpError &&
    (error.status === 401 || error.status === 403)
    ? error.status
    : undefined;
}

/** 按分页与筛选拉取供应商列表；refreshKey 变化触发重取。 */
export function useProviderList(
  query: ProviderListQuery,
  refreshKey: number,
): ProviderListState {
  const { page, page_size, name, provider_type, status } = query;
  const { data, isError, error } = useQuery({
    queryKey: [
      'providers',
      'list',
      { page, page_size, name, provider_type, status },
      refreshKey,
    ],
    queryFn: ({ signal }) =>
      businessClient.providers.list(
        {
          page,
          page_size,
          ...(name ? { name } : {}),
          ...(provider_type ? { provider_type } : {}),
          ...(status ? { status } : {}),
        },
        signal,
      ),
  });

  if (isError) {
    const denied = deniedStatus(error);
    return {
      status: 'error' as const,
      items: [],
      total: 0,
      ...(denied ? { accessDenied: denied } : {}),
      ...(error instanceof HttpError && error.requestId
        ? { requestId: error.requestId }
        : {}),
    };
  }

  if (data) {
    return { status: 'ready' as const, items: data.items, total: data.total };
  }

  return { status: 'loading' as const, items: [], total: 0 };
}
