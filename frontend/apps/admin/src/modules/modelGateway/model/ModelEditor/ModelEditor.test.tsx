import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';

import type {
  ModelAdminView,
  ProviderAdminView,
} from '@enterprise-rag/api-client';

import { ModelEditor } from './ModelEditor';

const provider: ProviderAdminView = {
  schema_version: '1.0',
  id: '00000000-0000-4000-8000-000000000001',
  name: '测试供应商',
  provider_type: 'openai_compatible',
  config_version: '00000000-0000-4000-8000-000000000002',
  status: 'ACTIVE',
  has_credential: true,
  created_at: '2026-11-27T00:00:00Z',
  updated_at: '2026-11-27T00:00:00Z',
  base_url: 'https://api.example/v1',
  timeout_seconds: 30,
  proxy_configured: false,
  remarks: '',
};

it('saves a hosted model without opening or filling tokenizer settings', async () => {
  const save = vi.fn();
  render(
    <ModelEditor
      providers={[provider]}
      activeProviders={[provider]}
      busy={false}
      onSave={save}
      onClose={vi.fn()}
    />,
  );
  fireEvent.change(screen.getByLabelText('模型调用编码'), {
    target: { value: 'hosted-chat' },
  });
  fireEvent.change(screen.getByLabelText('模型展示名称'), {
    target: { value: 'Hosted Chat' },
  });
  fireEvent.click(screen.getByRole('button', { name: '确认保存' }));
  await waitFor(() => expect(save).toHaveBeenCalledOnce());
  expect(save.mock.calls[0]?.[0]).toMatchObject({
    vendor_model_key: 'hosted-chat',
  });
  expect(save.mock.calls[0]?.[0]?.tokenizer_version).toBeUndefined();
});

it('shows optional tokenizer metadata and the inactive TPM setting, and allows clearing metadata', async () => {
  const model: ModelAdminView = {
    schema_version: '1.0',
    id: '00000000-0000-4000-8000-000000000003',
    provider_id: provider.id,
    config_version: '00000000-0000-4000-8000-000000000004',
    display_name: 'Hosted Chat',
    status: 'ACTIVE',
    capabilities: ['chat'],
    tokenizer_version: 'legacy-tokenizer',
    max_input_tokens: 1000,
    context_window: 4096,
    max_output_tokens: 1024,
    tpm_limit: 100,
    rpm_limit: null,
    max_concurrency: null,
    embedding_dimension: null,
    max_batch_size: null,
    is_default: false,
    weight: 1,
    vendor_model_key: 'hosted-chat',
    created_at: '2026-11-27T00:00:00Z',
    updated_at: '2026-11-27T00:00:00Z',
  };
  const save = vi.fn();
  render(
    <ModelEditor
      model={model}
      providers={[provider]}
      activeProviders={[provider]}
      busy={false}
      onSave={save}
      onClose={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByRole('button', { name: '高级配置' }));
  const tokenizer = await screen.findByLabelText('Tokenizer 版本（可选）');
  expect(tokenizer).toHaveValue('legacy-tokenizer');
  expect(screen.getByLabelText('每分钟 Token 上限')).toBeDisabled();
  expect(
    screen.getByText('当前 MVP 未执行 TPM 限流；历史配置值仅保留展示。'),
  ).toBeInTheDocument();
  fireEvent.change(tokenizer, { target: { value: '' } });
  fireEvent.click(screen.getByRole('button', { name: '确认保存' }));
  await waitFor(() => expect(save).toHaveBeenCalledOnce());
  expect(save.mock.calls[0]?.[0]).toMatchObject({ tokenizer_version: '' });
});
