import type {
  CreateProvider,
  ProviderAdminView,
  UpdateProvider,
} from '@enterprise-rag/api-client';

import type { ProviderFormValues } from './providerForms';

/** 表单草稿 → 新建供应商请求体；空凭据/代理不下发。 */
export function buildProviderCreatePayload(
  values: ProviderFormValues,
  policyVersion: string,
): CreateProvider {
  return {
    name: values.name.trim(),
    provider_type: values.provider_type,
    base_url: values.base_url,
    timeout_seconds: values.timeout_seconds,
    remarks: values.remarks ?? '',
    expected_policy_version: policyVersion,
    confirm: true,
    ...(values.credential ? { credential: values.credential } : {}),
    ...(values.proxy_url ? { proxy_url: values.proxy_url } : {}),
  };
}

/** 表单草稿 → 更新供应商请求体，附带配置版本与代理清除标记。 */
export function buildProviderUpdatePayload(
  values: ProviderFormValues,
  provider: ProviderAdminView,
  policyVersion: string,
): UpdateProvider {
  return {
    ...buildProviderCreatePayload(values, policyVersion),
    expected_config_version: provider.config_version,
    clear_proxy: values.clear_proxy ?? false,
  };
}
