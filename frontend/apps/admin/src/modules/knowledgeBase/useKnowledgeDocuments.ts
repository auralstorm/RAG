import { useCallback, useEffect, useRef, useState } from 'react';

import { businessClient } from '@admin/api/businessClient';
import { useSessionState } from '@admin/app/session';
import type {
  DocumentAdminView,
  DocumentUploadResponse,
} from '@enterprise-rag/api-client';

const PAGE_SIZE = 20;
const ACTIVE_JOB_POLL_INTERVAL_MS = 3_000;

interface DocumentSnapshot {
  readonly knowledgeBaseId: string;
  readonly items: readonly DocumentAdminView[];
  readonly total: number;
}

/** 文档列表、分页、活跃任务轮询与上传编排；资源/身份变化时丢弃旧列表并取消在途请求。 */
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

  const [snapshot, setSnapshot] = useState<DocumentSnapshot>();
  const [pageState, setPageState] = useState({ knowledgeBaseId, page: 1 });
  const [refreshing, setRefreshing] = useState(false);
  const [failedKnowledgeBaseId, setFailedKnowledgeBaseId] = useState<string>();
  const listController = useRef<AbortController | undefined>(undefined);
  const uploadControllers = useRef(new Set<AbortController>());

  const items =
    snapshot?.knowledgeBaseId === knowledgeBaseId ? snapshot.items : [];
  const total =
    snapshot?.knowledgeBaseId === knowledgeBaseId ? snapshot.total : 0;
  const currentPage =
    pageState.knowledgeBaseId === knowledgeBaseId ? pageState.page : 1;
  const hasActiveJobs = items.some(
    (item) =>
      item.ingestion_job.status === 'QUEUED' ||
      item.ingestion_job.status === 'RUNNING',
  );
  const loadError = failedKnowledgeBaseId === knowledgeBaseId;
  const loading =
    refreshing || (snapshot?.knowledgeBaseId !== knowledgeBaseId && !loadError);

  const load = useCallback(
    (page: number) => {
      listController.current?.abort();
      const controller = new AbortController();
      listController.current = controller;
      void businessClient.documents
        .list(
          knowledgeBaseId,
          { page, page_size: PAGE_SIZE },
          controller.signal,
        )
        .then((result) => {
          if (controller.signal.aborted) return;
          setSnapshot({
            knowledgeBaseId,
            items: result.items,
            total: result.total,
          });
          setFailedKnowledgeBaseId(undefined);
        })
        .catch((error: unknown) => {
          if (controller.signal.aborted) return;
          setFailedKnowledgeBaseId(knowledgeBaseId);
          void error;
        })
        .finally(() => {
          if (
            !controller.signal.aborted &&
            listController.current === controller
          ) {
            listController.current = undefined;
            setRefreshing(false);
          }
        });
    },
    [knowledgeBaseId],
  );

  useEffect(() => {
    load(1);
    return () => {
      listController.current?.abort();
      listController.current = undefined;
    };
  }, [load]);

  useEffect(() => {
    if (!hasActiveJobs) return;
    const intervalId = window.setInterval(
      () => load(currentPage),
      ACTIVE_JOB_POLL_INTERVAL_MS,
    );
    return () => window.clearInterval(intervalId);
  }, [currentPage, hasActiveJobs, load]);

  useEffect(
    () => () => {
      uploadControllers.current.forEach((controller) => controller.abort());
      uploadControllers.current.clear();
    },
    [],
  );

  function refresh(page: number) {
    setFailedKnowledgeBaseId(undefined);
    setPageState({ knowledgeBaseId, page });
    setRefreshing(true);
    load(page);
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
