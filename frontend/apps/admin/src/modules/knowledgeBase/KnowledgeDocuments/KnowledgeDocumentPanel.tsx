import { UploadOutlined } from '@ant-design/icons';
import {
  Alert,
  App as AntdApp,
  Button,
  Empty,
  Space,
  Table,
  Tag,
  Typography,
  Upload,
  type TableProps,
  type UploadProps,
} from 'antd';
import { useCallback, useMemo } from 'react';

import type { DocumentAdminView } from '@enterprise-rag/api-client';

import {
  INGESTION_STAGE,
  JOB_STATUS,
  formatFileSize,
  formatUtcTimestamp,
  versionStatus,
} from '../documentsMeta';
import { useKnowledgeDocuments } from '../useKnowledgeDocuments';

interface KnowledgeDocumentPanelProps {
  readonly knowledgeBaseId: string;
  readonly uploadsAllowed: boolean;
}

export function KnowledgeDocumentPanel({
  knowledgeBaseId,
  uploadsAllowed,
}: KnowledgeDocumentPanelProps) {
  const { message } = AntdApp.useApp();
  const {
    items,
    total,
    currentPage,
    loading,
    loadError,
    canUpload,
    refresh,
    trackUpload,
    untrackUpload,
    uploadDocument,
    uploadVersion,
  } = useKnowledgeDocuments(knowledgeBaseId, uploadsAllowed);

  const customRequest = useCallback<NonNullable<UploadProps['customRequest']>>(
    (options) => {
      const file = options.file;
      if (!(file instanceof File)) {
        options.onError?.(new Error('请选择有效文件'));
        return;
      }
      const controller = new AbortController();
      trackUpload(controller);
      void uploadDocument(file, controller.signal)
        .then((result) => {
          if (controller.signal.aborted) return;
          options.onSuccess?.(result);
          message.success(
            result.duplicate
              ? '文件已存在，未重复创建入库任务'
              : '文档已上传，待处理任务已创建',
          );
          refresh(1);
        })
        .catch((error: unknown) => {
          if (!controller.signal.aborted) {
            options.onError?.(
              error instanceof Error ? error : new Error('文档上传失败'),
            );
          }
        })
        .finally(() => untrackUpload(controller));
      return { abort: () => controller.abort() };
    },
    [message, refresh, trackUpload, untrackUpload, uploadDocument],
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
      trackUpload(controller);
      void uploadVersion(record, file, controller.signal)
        .then((result) => {
          if (controller.signal.aborted) return;
          options.onSuccess?.(result);
          message.success(
            result.duplicate
              ? '该内容已是当前版本'
              : '新版本已上传，待处理任务已创建',
          );
          refresh(currentPage);
        })
        .catch((error: unknown) => {
          if (!controller.signal.aborted) {
            options.onError?.(
              error instanceof Error ? error : new Error('新版本上传失败'),
            );
          }
        })
        .finally(() => untrackUpload(controller));
      return { abort: () => controller.abort() };
    },
    [currentPage, message, refresh, trackUpload, untrackUpload, uploadVersion],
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
        <Button onClick={() => refresh(currentPage)}>重试</Button>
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
            total > 20
              ? {
                  current: currentPage,
                  pageSize: 20,
                  total,
                  showSizeChanger: false,
                  onChange: (nextPage) => refresh(nextPage),
                }
              : false
          }
        />
      )}
    </Space>
  );
}
