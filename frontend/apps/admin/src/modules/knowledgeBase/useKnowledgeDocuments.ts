import { useQuery } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';

import { businessClient } from '@admin/api/businessClient';
import { useSessionState } from '@admin/app/session';
import type {
  DocumentAdminView,
  DocumentUploadResponse,
} from '@enterprise-rag/api-client';

const PAGE_SIZE = 20;
const ACTIVE_JOB_POLL_INTERVAL_MS = 3_000;

/** 文档列表、分页、活跃任务轮询与上传编排；资源/身份变化时由 Query 取消在途请求。 */
export function useKnowledgeDocuments(
  knowledgeBaseId: string,
  uploadsAllowed: boolean,
) {
  const session = useSessionState();
  const permissionCodes =
    session.status === 'authenticated'
      ? session.authorization.permissionCodes
      : [];
  const canRead =
    permissionCodes.includes('document.read') &&
    permissionCodes.includes('kb.read');
  const canUpload =
    uploadsAllowed &&
    permissionCodes.includes('document.manage') &&
    permissionCodes.includes('kb.manage');

  const [pageState, setPageState] = useState({ knowledgeBaseId, page: 1 });
  const uploadControllers = useRef(new Set<AbortController>());

  const currentPage =
    pageState.knowledgeBaseId === knowledgeBaseId ? pageState.page : 1;

  const { data, isError, isPending, isFetching, refetch } = useQuery({
    queryKey: ['documents', knowledgeBaseId, currentPage],
    queryFn: ({ signal }) =>
      businessClient.documents.list(
        knowledgeBaseId,
        { page: currentPage, page_size: PAGE_SIZE },
        signal,
      ),
    refetchInterval: (query) => {
      const active = (query.state.data?.items ?? []).some(
        (item) =>
          item.ingestion_job.status === 'QUEUED' ||
          item.ingestion_job.status === 'RUNNING',
      );
      return active ? ACTIVE_JOB_POLL_INTERVAL_MS : false;
    },
    refetchIntervalInBackground: false,
  });

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const hasActiveJobs = items.some(
    (item) =>
      item.ingestion_job.status === 'QUEUED' ||
      item.ingestion_job.status === 'RUNNING',
  );
  const loadError = isError;
  const loading = isFetching || (isPending && !loadError);

  useEffect(
    () => () => {
      uploadControllers.current.forEach((controller) => controller.abort());
      uploadControllers.current.clear();
    },
    [],
  );

  function refresh(page: number) {
    setPageState({ knowledgeBaseId, page });
    void refetch();
  }

  function trackUpload(controller: AbortController) {
    uploadControllers.current.add(controller);
  }

  function untrackUpload(controller: AbortController) {
    uploadControllers.current.delete(controller);
  }

  function uploadDocument(
    file: File,
    signal: AbortSignal,
  ): Promise<DocumentUploadResponse> {
    return businessClient.documents.upload(knowledgeBaseId, file, signal);
  }

  function uploadVersion(
    record: DocumentAdminView,
    file: File,
    signal: AbortSignal,
  ): Promise<DocumentUploadResponse> {
    return businessClient.documents.uploadVersion(
      knowledgeBaseId,
      record.document.id,
      record.document.current_version,
      file,
      signal,
    );
  }

  return {
    items,
    total,
    currentPage,
    loading,
    loadError,
    hasActiveJobs,
    canRead,
    canUpload,
    refresh,
    trackUpload,
    untrackUpload,
    uploadDocument,
    uploadVersion,
  };
}
