import { UploadOutlined } from '@ant-design/icons';
import {
  Alert,
  App as AntdApp,
  Button,
  Empty,
  Result,
  Space,
  Table,
  Tag,
  Typography,
  Upload,
  type TableProps,
  type UploadProps,
} from 'antd';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { businessClient } from '@admin/api/businessClient';
import { useSessionState } from '@admin/app/session';
import type {
  DocumentAdminView,
  IngestionJobStatus,
  IngestionStage,
} from '@enterprise-rag/api-client';

const PAGE_SIZE = 20;
const ACTIVE_JOB_POLL_INTERVAL_MS = 3_000;

const VERSION_STATUS: Record<
  DocumentAdminView['version']['status'],
  { readonly color: string; readonly label: string }
> = {
  UPLOADED: { color: 'default', label: '已上传' },
  PARSING: { color: 'processing', label: '解析中' },
  PARSED: { color: 'processing', label: '已解析' },
  CHUNKING: { color: 'processing', label: '切片中' },
  EMBEDDING: { color: 'processing', label: '向量化中' },
  INDEXING: { color: 'processing', label: '索引中' },
  INDEXED: { color: 'success', label: '已索引' },
  PUBLISHED: { color: 'success', label: '已发布' },
  FAILED: { color: 'error', label: '处理失败' },
  DELETING: { color: 'warning', label: '删除中' },
  DELETED: { color: 'default', label: '已删除' },
};

const JOB_STATUS: Record<
  IngestionJobStatus,
  { readonly color: string; readonly label: string }
> = {
  QUEUED: { color: 'processing', label: '排队中' },
  RUNNING: { color: 'processing', label: '处理中' },
  SUCCEEDED: { color: 'success', label: '已完成' },
  FAILED: { color: 'error', label: '处理失败' },
  CANCELLED: { color: 'default', label: '已取消' },
  TIMED_OUT: { color: 'error', label: '已超时' },
};

const INGESTION_STAGE: Record<IngestionStage, string> = {
  PARSING: '解析',
  NORMALIZING: '标准化',
  CHUNKING: '切片',
  EMBEDDING: '向量化',
  INDEXING: '索引',
  VALIDATING: '校验',
  PUBLISHING: '发布',
  DELETING: '删除',
};

function formatFileSize(size: number) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

function formatUtcTimestamp(value: string) {
  return new Date(value).toISOString().replace('T', ' ').replace('Z', ' UTC');
}

function versionStatus(status: DocumentAdminView['version']['status']) {
  return VERSION_STATUS[status];
}

/** Lists persisted document versions and sends the original bytes to the upload API. */
export function KnowledgeDocuments({
  knowledgeBaseId,
  uploadsAllowed = true,
}: {
  readonly knowledgeBaseId: string;
  readonly uploadsAllowed?: boolean;
}) {
  const session = useSessionState();
  const permissionCodes =
    session.status === 'authenticated'
      ? session.authorization.permissionCodes
      : [];
  const canUpload =
    uploadsAllowed &&
    permissionCodes.includes('document.manage') &&
    permissionCodes.includes('kb.manage');
  if (
    !permissionCodes.includes('document.read') ||
    !permissionCodes.includes('kb.read')
  )
    return <Result status="403" title="暂无文档查看权限" />;

  // Changing resource, identity or permissions discards the old list and aborts
  // uploads. A delayed result can never restore content from the previous scope.
  const scopeKey = JSON.stringify([
    knowledgeBaseId,
    session.status === 'authenticated' ? session.subjectId : null,
    session.status === 'authenticated'
      ? session.authorization.policyVersion
      : null,
    permissionCodes,
    canUpload,
  ]);
  return (
    <KnowledgeDocumentList
      key={scopeKey}
      knowledgeBaseId={knowledgeBaseId}
      canUpload={canUpload}
    />
  );
}

function KnowledgeDocumentList({
  knowledgeBaseId,
  canUpload,
}: {
  readonly knowledgeBaseId: string;
  readonly canUpload: boolean;
}) {
  const { message } = AntdApp.useApp();
  const [snapshot, setSnapshot] = useState<{
    readonly knowledgeBaseId: string;
    readonly items: readonly DocumentAdminView[];
    readonly total: number;
  }>();
  const [pageState, setPageState] = useState({ knowledgeBaseId, page: 1 });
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
  const [refreshing, setRefreshing] = useState(false);
  const [failedKnowledgeBaseId, setFailedKnowledgeBaseId] = useState<string>();
  const loadError = failedKnowledgeBaseId === knowledgeBaseId;
  const loading =
    refreshing || (snapshot?.knowledgeBaseId !== knowledgeBaseId && !loadError);
  const listController = useRef<AbortController | undefined>(undefined);
  const uploadControllers = useRef(new Set<AbortController>());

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
    // Refresh the current KB page while work is active and release the timer
    // on scope changes or unmount to avoid polling a stale resource.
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

  const customRequest = useCallback<NonNullable<UploadProps['customRequest']>>(
    (options) => {
      const file = options.file;
      if (!(file instanceof File)) {
        options.onError?.(new Error('请选择有效文件'));
        return;
      }
      const controller = new AbortController();
      uploadControllers.current.add(controller);
      void businessClient.documents
        .upload(knowledgeBaseId, file, controller.signal)
        .then((result) => {
          if (controller.signal.aborted) return;
          options.onSuccess?.(result);
          message.success(
            result.duplicate
              ? '文件已存在，未重复创建入库任务'
              : '文档已上传，待处理任务已创建',
          );
          setPageState({ knowledgeBaseId, page: 1 });
          setRefreshing(true);
          load(1);
        })
        .catch((error: unknown) => {
          if (!controller.signal.aborted) {
            options.onError?.(
              error instanceof Error ? error : new Error('文档上传失败'),
            );
          }
        })
        .finally(() => uploadControllers.current.delete(controller));
      return { abort: () => controller.abort() };
    },
    [knowledgeBaseId, load, message],
  );

  const versionCustomRequest = useCallback(
    (
      record: DocumentAdminView,
      options: Parameters<NonNullable<UploadProps['customRequest']>>[0],
    ) => {
      const file = options.file;
      if (!(file instanceof File)) {
        options.onError?.(new Error('请选择有效文件'));
        return;
      }
      const controller = new AbortController();
      uploadControllers.current.add(controller);
      void businessClient.documents
        .uploadVersion(
          knowledgeBaseId,
          record.document.id,
          record.document.current_version,
          file,
          controller.signal,
        )
        .then((result) => {
          if (controller.signal.aborted) return;
          options.onSuccess?.(result);
          message.success(
            result.duplicate
              ? '该内容已是当前版本'
              : '新版本已上传，待处理任务已创建',
          );
          setPageState({ knowledgeBaseId, page: currentPage });
          setRefreshing(true);
          load(currentPage);
        })
        .catch((error: unknown) => {
          if (!controller.signal.aborted) {
            options.onError?.(
              error instanceof Error ? error : new Error('新版本上传失败'),
            );
          }
        })
        .finally(() => uploadControllers.current.delete(controller));
      return { abort: () => controller.abort() };
    },
    [currentPage, knowledgeBaseId, load, message],
  );

  const columns = useMemo<
    NonNullable<TableProps<DocumentAdminView>['columns']>
  >(
    () => [
      {
        title: '标题',
        key: 'title',
        render: (_, record) => (
          <Space orientation="vertical" size={0}>
            <Typography.Text strong>{record.document.title}</Typography.Text>
            <Typography.Text type="secondary">
              {record.document.source_type === 'UPLOAD' ? '上传' : '连接器'}
            </Typography.Text>
          </Space>
        ),
      },
      {
        title: '版本',
        dataIndex: ['version', 'document_version'],
        key: 'version',
        render: (version: number) => `v${version}`,
      },
      {
        title: '处理状态',
        key: 'status',
        render: (_, record) => {
          const status = versionStatus(record.version.status);
          return <Tag color={status.color}>{status.label}</Tag>;
        },
      },
      {
        title: '大小 / 类型',
        key: 'file',
        render: (_, record) => (
          <Space orientation="vertical" size={0}>
            <span>{formatFileSize(record.version.file_size)}</span>
            <Typography.Text type="secondary">
              {record.version.mime_type}
            </Typography.Text>
          </Space>
        ),
      },
      {
        title: '入库任务',
        key: 'job',
        render: (_, record) => {
          const job = record.ingestion_job;
          const status = JOB_STATUS[job.status];
          const label =
            job.status === 'RUNNING'
              ? `${INGESTION_STAGE[job.stage]}中`
              : status.label;
          const progressLabel =
            job.progress.total_units !== null && job.progress.total_units > 0
              ? `已处理 ${job.progress.completed_units}/${job.progress.total_units}`
              : job.progress.completed_units > 0
                ? `已处理 ${job.progress.completed_units} 项`
                : null;
          return (
            <Space orientation="vertical" size={0}>
              <Tag color={status.color} title={job.failure?.message}>
                {label}
              </Tag>
              {progressLabel ? (
                <Typography.Text type="secondary">
                  {progressLabel}
                </Typography.Text>
              ) : null}
              {job.retry_count > 0 ? (
                <Typography.Text type="secondary">
                  已重试 {job.retry_count}/{job.max_retries} 次
                </Typography.Text>
              ) : null}
              {job.failure ? (
                <Typography.Text
                  type="danger"
                  title={`${job.failure.code}: ${job.failure.message}`}
                  ellipsis
                  style={{ maxWidth: 240 }}
                >
                  {job.failure.message}
                </Typography.Text>
              ) : null}
            </Space>
          );
        },
      },
      {
        title: '安全扫描',
        key: 'scan',
        render: (_, record) => (
          <Typography.Text type="warning">
            {record.security_scan_status === 'NOT_CONFIGURED'
              ? '未接入扫描器'
              : record.security_scan_status}
          </Typography.Text>
        ),
      },
      {
        title: '更新时间',
        key: 'updated_at',
        render: (_, record) => formatUtcTimestamp(record.version.updated_at),
      },
      ...(canUpload
        ? [
            {
              title: '操作',
              key: 'actions',
              render: (_: unknown, record: DocumentAdminView) => (
                <Upload
                  accept=".md,.markdown,.pdf,.docx"
                  showUploadList={false}
                  customRequest={(options) =>
                    versionCustomRequest(record, options)
                  }
                >
                  <Button icon={<UploadOutlined />}>上传新版本</Button>
                </Upload>
              ),
            },
          ]
        : []),
    ],
    [canUpload, versionCustomRequest],
  );

  if (loading && items.length === 0)
    return <Typography.Text>正在加载文档…</Typography.Text>;
  if (loadError)
    return (
      <Space orientation="vertical" size="small">
        <Typography.Text type="danger">
          文档列表加载失败，请稍后重试。
        </Typography.Text>
        <Button
          onClick={() => {
            setFailedKnowledgeBaseId(undefined);
            setRefreshing(true);
            load(currentPage);
          }}
        >
          重试
        </Button>
      </Space>
    );

  return (
    <Space orientation="vertical" size="middle" style={{ display: 'flex' }}>
      <Alert
        type="info"
        showIcon
        title="上传说明"
        description="支持 Markdown、PDF、DOCX。上传后可查看文件和待处理任务；自动入库与安全扫描尚未启用，文件暂不可用于问答。"
        action={
          canUpload ? (
            <Upload
              accept=".md,.markdown,.pdf,.docx"
              multiple
              showUploadList
              customRequest={customRequest}
            >
              <Button type="primary" icon={<UploadOutlined />}>
                上传文档
              </Button>
            </Upload>
          ) : undefined
        }
      />
      {items.length === 0 ? (
        <Empty description="暂无文档" />
      ) : (
        <Table<DocumentAdminView>
          rowKey={(record) => record.document.id}
          loading={loading}
          columns={columns}
          dataSource={items}
          scroll={{ x: canUpload ? 1160 : 1000 }}
          pagination={
            total > PAGE_SIZE
              ? {
                  current: currentPage,
                  pageSize: PAGE_SIZE,
                  total,
                  showSizeChanger: false,
                  onChange: (nextPage) => {
                    setPageState({ knowledgeBaseId, page: nextPage });
                    setRefreshing(true);
                    load(nextPage);
                  },
                }
              : false
          }
        />
      )}
    </Space>
  );
}
