// @vitest-environment node
import { expect, it, vi } from 'vitest';

import {
  createApiClient,
  type ModelAdminView,
  type ProviderAdminView,
} from './index';

const provider: ProviderAdminView = {
  schema_version: '1.0',
  id: '00000000-0000-4000-8000-000000000001',
  name: '测试供应商',
  provider_type: 'openai_compatible',
  config_version: '00000000-0000-4000-8000-000000000002',
  status: 'ACTIVE',
  has_credential: true,
  created_at: '2026-11-26T00:00:00Z',
  updated_at: '2026-11-26T00:00:00Z',
  base_url: 'https://api.example/v1',
  timeout_seconds: 30,
  proxy_configured: false,
  remarks: '',
};
const model: ModelAdminView = {
  schema_version: '1.0',
  id: '00000000-0000-4000-8000-000000000003',
  provider_id: provider.id,
  config_version: '00000000-0000-4000-8000-000000000004',
  display_name: 'Chat model',
  status: 'ACTIVE',
  capabilities: ['chat', 'streaming'],
  tokenizer_version: 'tokenizer-v1',
  max_input_tokens: 32000,
  context_window: 32768,
  max_output_tokens: 4096,
  embedding_dimension: null,
  max_batch_size: null,
  rpm_limit: null,
  tpm_limit: null,
  max_concurrency: null,
  is_default: true,
  weight: 1,
  vendor_model_key: 'qwen3.8-flash',
  created_at: '2026-11-26T00:00:00Z',
  updated_at: '2026-11-26T00:00:00Z',
};
function json(payload: unknown, status = 200) {
  return new Response(JSON.stringify(payload), { status });
}

it('validates list pagination and rejects private fields or unsafe endpoints', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(
      json({ items: [provider], total: 1, page: 1, page_size: 20 }),
    );
  const client = createApiClient('https://api.example/backend/', fetcher);
  await expect(
    client.providers.list({
      page: 1,
      page_size: 20,
      name: '测试',
      status: 'ACTIVE',
    }),
  ).resolves.toMatchObject({ total: 1 });
  expect(fetcher.mock.calls[0]?.[0]?.toString()).toContain(
    '/backend/api/v1/admin/providers?page=1&page_size=20&name=',
  );
  for (const invalid of [
    { ...provider, credential_ref: { secret_id: provider.id } },
    { ...provider, base_url: 'https://user:password@api.example' },
    { ...provider, timeout_seconds: '30' },
  ]) {
    fetcher.mockResolvedValueOnce(json(invalid));
    await expect(client.providers.get(provider.id)).rejects.toThrow(
      'Invalid provider response',
    );
  }
});

it('fetches current CSRF and sends versioned writes without replaying a failure', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(json({ csrf_token: 'a'.repeat(64) }))
    .mockResolvedValueOnce(json({}, 409));
  const client = createApiClient('https://api.example/backend/', fetcher);
  const payload = {
    expected_policy_version: 'rbac-v1:1',
    expected_config_version: provider.config_version,
    confirm: true as const,
    clear_proxy: false,
    status: 'DISABLED' as const,
  };
  await expect(
    client.providers.update(provider.id, payload),
  ).rejects.toMatchObject({ status: 409 });
  expect(fetcher).toHaveBeenCalledTimes(2);
  const request = fetcher.mock.calls[1]?.[1];
  expect(request?.method).toBe('PATCH');
  expect(request?.credentials).toBe('include');
  expect(request?.body).toBe(JSON.stringify(payload));
  expect(new Headers(request?.headers).get('X-CSRF-Token')).toBe(
    'a'.repeat(64),
  );
});

it('does not send a write if CSRF acquisition fails', async () => {
  const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(json({}, 401));
  const client = createApiClient('https://api.example/', fetcher);
  await expect(
    client.providers.delete(provider.id, {
      expected_policy_version: 'rbac-v1:1',
      expected_config_version: provider.config_version,
      confirm: true,
    }),
  ).rejects.toMatchObject({ status: 401 });
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it('validates model listing and uses the provider-scoped route', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(
      json({ items: [model], total: 1, page: 1, page_size: 20 }),
    );
  const client = createApiClient('https://api.example/backend/', fetcher);
  await expect(
    client.models.list(provider.id, {
      page: 1,
      page_size: 20,
      capability: 'chat',
    }),
  ).resolves.toMatchObject({
    total: 1,
    items: [{ vendor_model_key: 'qwen3.8-flash' }],
  });
  expect(fetcher.mock.calls[0]?.[0]?.toString()).toContain(
    `/backend/api/v1/admin/providers/${provider.id}/models?page=1&page_size=20&capability=chat`,
  );
  fetcher.mockResolvedValueOnce(
    json({
      items: [{ ...model, credential_ref: {} }],
      total: 1,
      page: 1,
      page_size: 20,
    }),
  );
  await expect(
    client.models.list(provider.id, { page: 1, page_size: 20 }),
  ).rejects.toThrow('Invalid model list response');
});

it('accepts decimal-string weights in model mutation responses', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(json({ csrf_token: 'c'.repeat(64) }))
    .mockResolvedValueOnce(json({ ...model, weight: '1' }, 201));
  const client = createApiClient('https://api.example/backend/', fetcher);
  await expect(
    client.models.create(provider.id, {
      expected_policy_version: 'rbac-v1:1',
      confirm: true,
      vendor_model_key: model.vendor_model_key,
      display_name: model.display_name,
      capabilities: model.capabilities,
      tokenizer_version: model.tokenizer_version,
      max_input_tokens: model.max_input_tokens,
      context_window: model.context_window,
      max_output_tokens: model.max_output_tokens,
      is_default: model.is_default,
      weight: 1,
    }),
  ).resolves.toMatchObject({ weight: '1' });
});

it('gets fresh CSRF for model writes and binds update to the viewed configuration version', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(json({ csrf_token: 'b'.repeat(64) }))
    .mockResolvedValueOnce(json(model));
  const client = createApiClient('https://api.example/backend/', fetcher);
  const payload = {
    expected_policy_version: 'rbac-v1:1',
    expected_config_version: model.config_version,
    confirm: true as const,
    display_name: 'Chat model updated',
  };
  await expect(client.models.update(model.id, payload)).resolves.toEqual(model);
  const request = fetcher.mock.calls[1]?.[1];
  expect(fetcher.mock.calls[1]?.[0]?.toString()).toContain(
    `/admin/models/${model.id}`,
  );
  expect(request?.method).toBe('PATCH');
  expect(request?.body).toBe(JSON.stringify(payload));
  expect(new Headers(request?.headers).get('X-CSRF-Token')).toBe(
    'b'.repeat(64),
  );
});

it.each([null, undefined])(
  'accepts hosted models without tokenizer metadata (%s)',
  async (tokenizerVersion) => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(
      json({
        items: [{ ...model, tokenizer_version: tokenizerVersion }],
        total: 1,
        page: 1,
        page_size: 20,
      }),
    );
    const client = createApiClient('https://api.example/backend/', fetcher);
    await expect(
      client.models.list(provider.id, { page: 1, page_size: 20 }),
    ).resolves.toMatchObject({
      total: 1,
    });
  },
);

it('creates without tokenizer metadata and explicitly clears it in updates', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(json({ csrf_token: 'c'.repeat(64) }))
    .mockResolvedValueOnce(json({ ...model, tokenizer_version: null }, 201))
    .mockResolvedValueOnce(json({ csrf_token: 'c'.repeat(64) }))
    .mockResolvedValueOnce(json({ ...model, tokenizer_version: null }));
  const client = createApiClient('https://api.example/backend/', fetcher);
  await expect(
    client.models.create(provider.id, {
      expected_policy_version: 'rbac-v1:1',
      confirm: true,
      vendor_model_key: model.vendor_model_key,
      display_name: model.display_name,
      capabilities: ['chat'],
      max_input_tokens: 32000,
      context_window: 32768,
      max_output_tokens: 4096,
    }),
  ).resolves.toMatchObject({ tokenizer_version: null });
  await expect(
    client.models.update(model.id, {
      expected_policy_version: 'rbac-v1:1',
      expected_config_version: model.config_version,
      confirm: true,
      tokenizer_version: null,
    }),
  ).resolves.toMatchObject({ tokenizer_version: null });
  const createBody = fetcher.mock.calls[1]?.[1]?.body;
  const updateBody = fetcher.mock.calls[3]?.[1]?.body;
  expect(typeof createBody).toBe('string');
  expect(typeof updateBody).toBe('string');
  expect(JSON.parse(String(createBody))).not.toHaveProperty(
    'tokenizer_version',
  );
  expect(JSON.parse(String(updateBody))).toMatchObject({
    tokenizer_version: null,
  });
});
