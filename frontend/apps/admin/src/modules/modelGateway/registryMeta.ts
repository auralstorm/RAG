import type { ProviderAdminView } from '@enterprise-rag/api-client';

/** 供应商与模型注册表共用的启停状态，类型派生自后台契约。 */
export type RegistryStatus = ProviderAdminView['status'];

export const STATUS_LABELS: Record<RegistryStatus, string> = {
  ACTIVE: '启用',
  DISABLED: '停用',
};

export const STATUS_TAG_COLORS: Record<RegistryStatus, string> = {
  ACTIVE: 'success',
  DISABLED: 'default',
};

/** ProTable 状态列 valueEnum，状态色首字母大写与 Tag color 取值不同。 */
export const STATUS_VALUE_ENUM: Record<
  RegistryStatus,
  { text: string; status: 'Success' | 'Default' }
> = {
  ACTIVE: { text: STATUS_LABELS.ACTIVE, status: 'Success' },
  DISABLED: { text: STATUS_LABELS.DISABLED, status: 'Default' },
};

/** 当前已接入的供应商类型。 */
export const PROVIDER_TYPE_OPENAI_COMPATIBLE = 'openai_compatible' as const;

export const STATUS_ACTIVE: RegistryStatus = 'ACTIVE';
export const STATUS_DISABLED: RegistryStatus = 'DISABLED';

export function isActiveStatus(status: RegistryStatus): boolean {
  return status === STATUS_ACTIVE;
}

export function toggleStatus(status: RegistryStatus): RegistryStatus {
  return status === STATUS_ACTIVE ? STATUS_DISABLED : STATUS_ACTIVE;
}
