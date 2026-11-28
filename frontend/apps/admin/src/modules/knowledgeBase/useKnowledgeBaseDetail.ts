import { useQuery } from '@tanstack/react-query';

import { businessClient } from '@admin/api/businessClient';
import {
  HttpError,
  type KnowledgeBaseAdminView,
} from '@enterprise-rag/api-client';

export type KnowledgeBaseDetailState =
  | {
      readonly knowledgeBaseId: string;
      readonly status: 'ready';
      readonly knowledgeBase: KnowledgeBaseAdminView;
    }
  | {
      readonly knowledgeBaseId: string;
      readonly status: 'error';
      readonly httpStatus?: number;
    };

/** 拉取当前知识库详情；资源切换或卸载时由 Query 取消在途请求，迟到响应不覆盖新数据。 */
export function useKnowledgeBaseDetail(
  knowledgeBaseId: string,
): KnowledgeBaseDetailState | undefined {
  const { data, isError, error } = useQuery({
    queryKey: ['kb', 'detail', knowledgeBaseId],
    queryFn: ({ signal }) =>
      businessClient.knowledgeBases.get(knowledgeBaseId, signal),
  });

  if (isError) {
    return {
      knowledgeBaseId,
      status: 'error',
      ...(error instanceof HttpError ? { httpStatus: error.status } : {}),
    };
  }

  if (data) {
    return { knowledgeBaseId, status: 'ready', knowledgeBase: data };
  }

  return undefined;
}
