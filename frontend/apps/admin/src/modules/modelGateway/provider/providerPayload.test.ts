import { expect, it } from 'vitest';

import type { ProviderAdminView } from '@enterprise-rag/api-client';

import type { ProviderFormValues } from './providerForms';
import {
  buildProviderCreatePayload,
  buildProviderUpdatePayload,
} from './providerPayload';

const baseValues: ProviderFormValues = {
  name: '  内部网关  ',
  provider_type: 'openai_compatible',
  base_url: 'https://api.example/v1',
  timeout_seconds: 30,
  remarks: '',
  confirm: true,
};

const provider = {
  id: 'provider-1',
  config_version: 'conf-1',
} as ProviderAdminView;

it('trim 文本并省略空凭据与代理字段', () => {
  const payload = buildProviderCreatePayload(baseValues, 'policy-1');
  expect(payload).toEqual({
    name: '内部网关',
    provider_type: 'openai_compatible',
    base_url: 'https://api.example/v1',
    timeout_seconds: 30,
    remarks: '',
    expected_policy_version: 'policy-1',
    confirm: true,
  });
});

it('填写凭据与代理时随请求体下发', () => {
  const payload = buildProviderCreatePayload(
    {
      ...baseValues,
      credential: 'secret-key',
      proxy_url: 'http://proxy:8080',
    },
    'policy-1',
  );
  expect(payload.credential).toBe('secret-key');
  expect(payload.proxy_url).toBe('http://proxy:8080');
});

it('更新请求附带配置版本与代理清除标记', () => {
  const payload = buildProviderUpdatePayload(
    { ...baseValues, clear_proxy: true },
    provider,
    'policy-1',
  );
  expect(payload.expected_config_version).toBe('conf-1');
  expect(payload.clear_proxy).toBe(true);
});
