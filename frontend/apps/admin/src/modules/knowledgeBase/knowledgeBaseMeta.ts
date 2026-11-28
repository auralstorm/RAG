import type { KnowledgeBaseAdminView } from '@enterprise-rag/api-client';

/** 知识库状态，类型派生自后台契约。 */
export type KnowledgeBaseStatus = KnowledgeBaseAdminView['status'];

export const STATUS_ACTIVE = 'ACTIVE' as const;
export const STATUS_DISABLED = 'DISABLED' as const;

/** 可在启用/停用间切换的状态子集。 */
export type EditableStatus = typeof STATUS_ACTIVE | typeof STATUS_DISABLED;

/** 状态标签与 Tag 颜色。 */
export const KNOWLEDGE_BASE_STATUS: Record<
  KnowledgeBaseStatus,
  { readonly label: string; readonly color: string }
> = {
  ACTIVE: { label: '启用', color: 'success' },
  DISABLED: { label: '已停用', color: 'default' },
  DELETING: { label: '删除中', color: 'warning' },
  DELETED: { label: '已删除', color: 'error' },
};

/** ProTable 状态列 valueEnum，状态色首字母大写与 Tag color 取值不同。 */
export const STATUS_VALUE_ENUM: Record<
  KnowledgeBaseStatus,
  {
    readonly text: string;
    readonly status: 'Success' | 'Default' | 'Warning' | 'Error';
  }
> = {
  ACTIVE: { text: KNOWLEDGE_BASE_STATUS.ACTIVE.label, status: 'Success' },
  DISABLED: { text: KNOWLEDGE_BASE_STATUS.DISABLED.label, status: 'Default' },
  DELETING: { text: KNOWLEDGE_BASE_STATUS.DELETING.label, status: 'Warning' },
  DELETED: { text: KNOWLEDGE_BASE_STATUS.DELETED.label, status: 'Error' },
};

/** 编辑器启停下拉选项。 */
export const STATUS_OPTIONS: {
  readonly value: KnowledgeBaseStatus;
  readonly label: string;
}[] = [
  { value: STATUS_ACTIVE, label: KNOWLEDGE_BASE_STATUS.ACTIVE.label },
  { value: STATUS_DISABLED, label: KNOWLEDGE_BASE_STATUS.DISABLED.label },
];

export function formatKnowledgeBaseStatus(status: KnowledgeBaseStatus) {
  return KNOWLEDGE_BASE_STATUS[status];
}

export function isActiveStatus(status: KnowledgeBaseStatus): boolean {
  return status === STATUS_ACTIVE;
}

/** 仅启用/停用状态可进入编辑与上传；删除中/已删除不可操作。 */
export function isEditableStatus(status: KnowledgeBaseStatus): boolean {
  return status === STATUS_ACTIVE || status === STATUS_DISABLED;
}

export function toggleStatus(status: KnowledgeBaseStatus): EditableStatus {
  return status === STATUS_ACTIVE ? STATUS_DISABLED : STATUS_ACTIVE;
}
