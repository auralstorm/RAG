import type {
  DocumentAdminView,
  IngestionJobStatus,
  IngestionStage,
} from '@enterprise-rag/api-client';

export const VERSION_STATUS: Record<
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

export const JOB_STATUS: Record<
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

export const INGESTION_STAGE: Record<IngestionStage, string> = {
  PARSING: '解析',
  NORMALIZING: '标准化',
  CHUNKING: '切片',
  EMBEDDING: '向量化',
  INDEXING: '索引',
  VALIDATING: '校验',
  PUBLISHING: '发布',
  DELETING: '删除',
};

export function formatFileSize(size: number) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

export function formatUtcTimestamp(value: string) {
  return new Date(value).toISOString().replace('T', ' ').replace('Z', ' UTC');
}

export function versionStatus(status: DocumentAdminView['version']['status']) {
  return VERSION_STATUS[status];
}
