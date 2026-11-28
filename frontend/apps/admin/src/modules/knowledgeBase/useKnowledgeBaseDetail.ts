import { useEffect, useState } from 'react';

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

/** 拉取当前知识库详情；资源切换或卸载时取消在途请求，迟到响应不覆盖新数据。 */
export function useKnowledgeBaseDetail(knowledgeBaseId: string) {
  const [detail, setDetail] = useState<KnowledgeBaseDetailState>();

  useEffect(() => {
    const controller = new AbortController();
    void businessClient.knowledgeBases
      .get(knowledgeBaseId, controller.signal)
      .then((knowledgeBase) => {
        if (!controller.signal.aborted)
          setDetail({ knowledgeBaseId, status: 'ready', knowledgeBase });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setDetail({
          knowledgeBaseId,
          status: 'error',
          ...(error instanceof HttpError ? { httpStatus: error.status } : {}),
        });
      });
    return () => controller.abort();
  }, [knowledgeBaseId]);

  return detail;
}
