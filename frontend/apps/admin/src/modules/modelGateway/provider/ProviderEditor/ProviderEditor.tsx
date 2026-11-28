import {
  Alert,
  Button,
  Checkbox,
  Collapse,
  Drawer,
  Form,
  Input,
  InputNumber,
  Select,
  Typography,
} from 'antd';

import type { ProviderAdminView } from '@enterprise-rag/api-client';

import { PROVIDER_TYPE_OPENAI_COMPATIBLE } from '../../registryMeta';
import type { ProviderFormValues } from '../providerForms';

import styles from './providerEditor.module.css';

interface ProviderEditorProps {
  readonly provider?: ProviderAdminView | undefined;
  readonly busy: boolean;
  readonly onSave: (values: ProviderFormValues) => Promise<void> | undefined;
  readonly onClose: () => void;
}

export function ProviderEditor({
  provider,
  busy,
  onSave,
  onClose,
}: ProviderEditorProps) {
  const [form] = Form.useForm<ProviderFormValues>();
  const providerTypeOptions: {
    label: string;
    value: string;
    disabled?: boolean;
  }[] = [
    {
      label: 'OpenAI 兼容（当前支持）',
      value: PROVIDER_TYPE_OPENAI_COMPATIBLE,
    },
    ...(provider && provider.provider_type !== PROVIDER_TYPE_OPENAI_COMPATIBLE
      ? [
          {
            label: `${provider.provider_type}（当前未支持）`,
            value: provider.provider_type,
            disabled: true,
          },
        ]
      : []),
  ];

  return (
    <Drawer
      open
      placement="right"
      size="min(100vw, 720px)"
      title={provider ? '编辑供应商' : '新建供应商'}
      onClose={onClose}
      closable={!busy}
      mask={{ closable: !busy }}
      keyboard={!busy}
      footer={
        <div className={styles.drawerFooter ?? ''}>
          <Button disabled={busy} onClick={onClose}>
            取消
          </Button>
          <Button type="primary" loading={busy} onClick={() => form.submit()}>
            确认保存
          </Button>
        </div>
      }
    >
      <Alert
        className={styles.editorAlert ?? ''}
        type="info"
        showIcon
        title="凭据保存后不会回显；编辑时留空表示保留原配置。"
      />
      <Form<ProviderFormValues>
        form={form}
        layout="vertical"
        preserve={false}
        disabled={busy}
        initialValues={{
          name: provider?.name ?? '',
          provider_type:
            provider?.provider_type ?? PROVIDER_TYPE_OPENAI_COMPATIBLE,
          base_url: provider?.base_url ?? '',
          timeout_seconds: provider?.timeout_seconds ?? 60,
          remarks: provider?.remarks ?? '',
          clear_proxy: false,
          confirm: false,
        }}
        onFinish={(values) => {
          const operation = onSave(values);
          form.setFieldsValue({
            credential: undefined,
            proxy_url: undefined,
            confirm: false,
          });
          void operation;
        }}
      >
        <section aria-labelledby="provider-basic-heading">
          <Typography.Title
            id="provider-basic-heading"
            level={5}
            className={styles.sectionTitle ?? ''}
          >
            基础信息
          </Typography.Title>
          <div className={styles.formGrid ?? ''}>
            <Form.Item
              name="name"
              label="供应商名称"
              rules={[
                {
                  required: true,
                  whitespace: true,
                  message: '请输入供应商名称。',
                },
              ]}
            >
              <Input maxLength={128} />
            </Form.Item>
            <Form.Item
              name="provider_type"
              label="供应商类型"
              extra="当前仅支持 OpenAI 兼容调用；模型请在模型管理页手动注册。"
              rules={[{ required: true, message: '请选择供应商类型。' }]}
            >
              <Select options={providerTypeOptions} />
            </Form.Item>
            <Form.Item
              name="base_url"
              label="服务地址"
              className={styles.fullWidth ?? ''}
              rules={[
                {
                  required: true,
                  type: 'url',
                  message: '请输入有效的 HTTP 或 HTTPS 地址。',
                },
              ]}
            >
              <Input
                type="url"
                maxLength={2048}
                placeholder="https://api.example.com/v1"
              />
            </Form.Item>
            <Form.Item
              name="timeout_seconds"
              label="请求超时（秒）"
              rules={[
                {
                  required: true,
                  type: 'integer',
                  min: 1,
                  max: 300,
                  message: '请输入 1 至 300 之间的整数。',
                },
              ]}
            >
              <InputNumber
                min={1}
                max={300}
                precision={0}
                className={styles.numberInput ?? ''}
              />
            </Form.Item>
            <Form.Item
              name="credential"
              label="API Key"
              className={styles.fullWidth ?? ''}
              extra={
                provider?.has_credential
                  ? '当前已配置；留空表示不修改。'
                  : '可选；保存后不回显，未配置时无法进行真实模型调用。'
              }
            >
              <Input.Password
                autoComplete="new-password"
                maxLength={4096}
                placeholder={
                  provider?.has_credential
                    ? '留空保留现有 Key'
                    : '输入 API Key（可留空）'
                }
              />
            </Form.Item>
          </div>
        </section>
        <Collapse
          className={styles.advanced ?? ''}
          items={[
            {
              key: 'advanced',
              label: '高级配置',
              forceRender: true,
              children: (
                <div className={styles.formGrid ?? ''}>
                  <Form.Item
                    name="proxy_url"
                    label="HTTP(S) 代理地址"
                    className={styles.fullWidth ?? ''}
                    extra={
                      provider?.proxy_configured
                        ? '当前已配置；留空表示不修改，勾选移除选项才会清除。'
                        : '可选；已配置的代理地址保存后不会回显。'
                    }
                  >
                    <Input.Password
                      autoComplete="new-password"
                      maxLength={2048}
                      placeholder={
                        provider?.proxy_configured
                          ? '留空保留现有代理'
                          : '可选，HTTP 或 HTTPS 代理地址'
                      }
                    />
                  </Form.Item>
                  {provider?.proxy_configured ? (
                    <Form.Item
                      name="clear_proxy"
                      valuePropName="checked"
                      className={styles.fullWidth ?? ''}
                    >
                      <Checkbox>移除当前代理（请勿同时填写新代理）</Checkbox>
                    </Form.Item>
                  ) : null}
                  <Form.Item
                    name="remarks"
                    label="备注"
                    className={styles.fullWidth ?? ''}
                  >
                    <Input.TextArea
                      maxLength={1000}
                      showCount
                      autoSize={{ minRows: 2, maxRows: 4 }}
                      placeholder="用途说明，请勿填写密钥或密码"
                    />
                  </Form.Item>
                </div>
              ),
            },
          ]}
        />
        <Form.Item
          name="confirm"
          valuePropName="checked"
          className={styles.confirm ?? ''}
          rules={[
            {
              validator: (_, value: unknown) =>
                value === true
                  ? Promise.resolve()
                  : Promise.reject(new Error('请确认后再保存。')),
            },
          ]}
        >
          <Checkbox>确认保存此配置并应用。</Checkbox>
        </Form.Item>
      </Form>
    </Drawer>
  );
}
