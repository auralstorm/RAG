import { App as AntdApp } from 'antd';
import { useEffect, useRef, useState } from 'react';

import { businessClient } from '@admin/api/businessClient';
import { useSessionState } from '@admin/app/session';
import {
  HttpError,
  type CreateKnowledgeBase,
  type KnowledgeBaseAdminView,
  type KnowledgeBasePageResponse,
  type UpdateKnowledgeBase,
} from '@enterprise-rag/api-client';

type DeniedStatus = 401 | 403;
type KnowledgeBaseStatus = KnowledgeBaseAdminView['status'];

export interface KnowledgeBaseListQuery {
  readonly page: number;
  readonly page_size: number;
  readonly name?: string;
  readonly status?: KnowledgeBaseStatus;
}

export interface KnowledgeBaseFormValues {
  readonly name: string;
  readonly description: string;
  readonly status: 'ACTIVE' | 'DISABLED';
  readonly embedding_model_id: string;
}

type ListSnapshot =
  | {
      readonly key: string;
      readonly status: 'ready';
      readonly page: KnowledgeBasePageResponse;
    }
  | {
      readonly key: string;
      readonly status: 'error';
      readonly accessDenied?: DeniedStatus;
    };

type EmbeddingModelSnapshot =
  | {
      readonly key: string;
      readonly status: 'ready';
      readonly items: Awaited<
        ReturnType<typeof businessClient.knowledgeBases.embeddingModels>
      >;
    }
  | {
      readonly key: string;
      readonly status: 'error';
      readonly items: readonly [];
      readonly accessDenied?: DeniedStatus;
    };

function deniedStatus(error: unknown): DeniedStatus | undefined {
  return error instanceof HttpError &&
    (error.status === 401 || error.status === 403)
    ? error.status
    : undefined;
}

/** Owns the KB list query, editor state and version-bound management writes. */
export function useKnowledgeBaseManagement() {
  const session = useSessionState();
  const policyVersion =
    session.status === 'authenticated'
      ? session.authorization.policyVersion
      : undefined;
  const permissionCodes =
    session.status === 'authenticated'
      ? session.authorization.permissionCodes
      : [];
  const canManage = permissionCodes.includes('kb.manage');

  const [query, setQuery] = useState<KnowledgeBaseListQuery>({
    page: 1,
    page_size: 20,
  });
  const [revision, setRevision] = useState(0);
  const [snapshot, setSnapshot] = useState<ListSnapshot>();
  const [embeddingModels, setEmbeddingModels] =
    useState<EmbeddingModelSnapshot>();
  const [denied, setDenied] = useState<DeniedStatus>();
  const [busy, setBusy] = useState(false);
  const [editor, setEditor] = useState<
    KnowledgeBaseAdminView | 'create' | null
  >(null);
  const pending = useRef(false);
  const active = useRef(false);
  const mutation = useRef<AbortController | null>(null);
  const { message } = AntdApp.useApp();

  const { page, page_size, name, status } = query;
  const queryKey = JSON.stringify([
    page,
    page_size,
    name ?? null,
    status ?? null,
    revision,
  ]);
  const embeddingKey = JSON.stringify([session.status, policyVersion]);

  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      mutation.current?.abort();
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void businessClient.knowledgeBases
      .list(
        {
          page,
          page_size,
          ...(name ? { name } : {}),
          ...(status ? { status } : {}),
        },
        controller.signal,
      )
      .then((result) => {
        if (!controller.signal.aborted)
          setSnapshot({ key: queryKey, status: 'ready', page: result });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        const accessDenied = deniedStatus(error);
        setSnapshot({
          key: queryKey,
          status: 'error',
          ...(accessDenied ? { accessDenied } : {}),
        });
      });
    return () => controller.abort();
  }, [name, page, page_size, queryKey, status]);

  useEffect(() => {
    if (!canManage) return;
    const controller = new AbortController();
    void businessClient.knowledgeBases
      .embeddingModels(controller.signal)
      .then((items) => {
        if (!controller.signal.aborted)
          setEmbeddingModels({ key: embeddingKey, status: 'ready', items });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        const accessDenied = deniedStatus(error);
        setEmbeddingModels({
          key: embeddingKey,
          status: 'error',
          items: [],
          ...(accessDenied ? { accessDenied } : {}),
        });
      });
    return () => controller.abort();
  }, [canManage, embeddingKey]);

  const listState = snapshot?.key === queryKey ? snapshot : undefined;
  const current = listState?.status === 'ready' ? listState.page : undefined;
  const embeddingState =
    embeddingModels?.key === embeddingKey ? embeddingModels : undefined;
  const modelsStatus = !canManage
    ? 'unavailable'
    : (embeddingState?.status ?? 'loading');
  const accessDenied =
    denied ??
    (listState?.status === 'error' ? listState.accessDenied : undefined) ??
    (embeddingState?.status === 'error'
      ? embeddingState.accessDenied
      : undefined);
  const canCreate =
    canManage &&
    !accessDenied &&
    embeddingState?.status === 'ready' &&
    embeddingState.items.length > 0;

  function refresh() {
    setRevision((value) => value + 1);
  }

  function openCreate() {
    if (canCreate && !pending.current) setEditor('create');
  }

  function openEdit(record: KnowledgeBaseAdminView) {
    const isEditable =
      record.status === 'ACTIVE' || record.status === 'DISABLED';
    if (canManage && !accessDenied && isEditable && !pending.current)
      setEditor(record);
  }

  function closeEditor() {
    if (!pending.current) setEditor(null);
  }

  async function write(
    operation: (signal: AbortSignal) => Promise<unknown>,
    onSuccess: () => void,
  ) {
    if (pending.current || !policyVersion || !canManage || accessDenied) return;
    pending.current = true;
    const controller = new AbortController();
    mutation.current = controller;
    setBusy(true);
    try {
      await operation(controller.signal);
      if (!active.current) return;
      onSuccess();
      refresh();
    } catch (error) {
      if (!active.current) return;
      const denied = deniedStatus(error);
      if (denied) {
        setDenied(denied);
        setEditor(null);
      } else if (error instanceof HttpError && error.status === 409) {
        refresh();
      }
    } finally {
      pending.current = false;
      mutation.current = null;
      if (active.current) setBusy(false);
    }
  }

  function save(values: KnowledgeBaseFormValues) {
    if (!policyVersion || !canManage || !editor) return;
    if (editor === 'create') {
      const payload: CreateKnowledgeBase = {
        expected_policy_version: policyVersion,
        confirm: true,
        name: values.name.trim(),
        description: values.description.trim(),
        embedding_model_id: values.embedding_model_id,
      };
      return write(
        (signal) => businessClient.knowledgeBases.create(payload, signal),
        () => {
          setEditor(null);
          setQuery((current) => ({ ...current, page: 1 }));
          message.success('知识库已创建');
        },
      );
    }

    const payload: UpdateKnowledgeBase = {
      expected_policy_version: policyVersion,
      expected_updated_at: editor.updated_at,
      confirm: true,
      name: values.name.trim(),
      description: values.description.trim(),
      status: values.status,
      ...(values.embedding_model_id === editor.embedding.embedding_model_id
        ? {}
        : { embedding_model_id: values.embedding_model_id }),
    };
    return write(
      (signal) =>
        businessClient.knowledgeBases.update(editor.id, payload, signal),
      () => {
        setEditor(null);
        message.success('知识库配置已保存');
      },
    );
  }

  function changeStatus(record: KnowledgeBaseAdminView) {
    if (!policyVersion || !canManage) return;
    const payload: UpdateKnowledgeBase = {
      expected_policy_version: policyVersion,
      expected_updated_at: record.updated_at,
      confirm: true,
      status: record.status === 'ACTIVE' ? 'DISABLED' : 'ACTIVE',
    };
    return write(
      (signal) =>
        businessClient.knowledgeBases.update(record.id, payload, signal),
      () =>
        message.success(
          `知识库已${record.status === 'ACTIVE' ? '停用' : '启用'}`,
        ),
    );
  }

  function remove(record: KnowledgeBaseAdminView) {
    if (!policyVersion || !canManage) return;
    return write(
      (signal) =>
        businessClient.knowledgeBases.delete(
          record.id,
          {
            expected_policy_version: policyVersion,
            expected_updated_at: record.updated_at,
            confirm: true,
          },
          signal,
        ),
      () => {
        if (current?.items.length === 1 && page > 1)
          setQuery((value) => ({ ...value, page: value.page - 1 }));
        message.info('知识库已进入删除流程');
      },
    );
  }

  return {
    items: current?.items ?? [],
    total: current?.total ?? 0,
    listStatus:
      listState?.status === 'error' ? 'error' : current ? 'ready' : 'loading',
    accessDenied,
    canManage,
    canCreate,
    models: embeddingState?.status === 'ready' ? embeddingState.items : [],
    modelsStatus,
    query,
    setQuery,
    busy,
    editor,
    openCreate,
    openEdit,
    closeEditor,
    save,
    changeStatus,
    remove,
    refresh,
  };
}
