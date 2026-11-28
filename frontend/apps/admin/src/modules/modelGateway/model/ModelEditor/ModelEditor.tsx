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
  Space,
  Switch,
  Tag,
  Typography,
} from 'antd';

import type {
  ModelAdminView,
  ProviderAdminView,
} from '@enterprise-rag/api-client';

import {
  PROVIDER_TYPE_OPENAI_COMPATIBLE,
  STATUS_ACTIVE,
  STATUS_DISABLED,
  isActiveStatus,
} from '../../registryMeta';
import type { ModelFormValues } from '../modelForms';
import { MODEL_TYPE_OPTIONS, modelTypeFor, type ModelType } from '../modelMeta';

import styles from './modelEditor.module.css';

interface ModelEditorProps {
  readonly model?: ModelAdminView | undefined;
  readonly providers: readonly ProviderAdminView[];
  readonly activeProviders: readonly ProviderAdminView[];
  readonly fallbackProviderId?: string | undefined;
  readonly busy: boolean;
  readonly onSave: (values: ModelFormValues) => void;
  readonly onClose: () => void;
}

function valuesFromModel(model: ModelAdminView): ModelFormValues {
  return {
    provider_id: model.provider_id,
    vendor_model_key: model.vendor_model_key,
    display_name: model.display_name,
    model_type: modelTypeFor(model),
    status: model.status,
    supports_streaming: model.capabilities.includes('streaming'),
    supports_function_call: model.capabilities.includes('tool_call'),
    supports_json_mode: model.capabilities.includes('json_mode'),
    tokenizer_version: model.tokenizer_version ?? undefined,
    max_input_tokens: model.max_input_tokens,
    context_window: model.context_window ?? undefined,
    max_output_tokens: model.max_output_tokens ?? undefined,
    embedding_dimension: model.embedding_dimension ?? undefined,
    max_batch_size: model.max_batch_size ?? undefined,
    rpm_limit: model.rpm_limit ?? undefined,
    tpm_limit: model.tpm_limit ?? undefined,
    max_concurrency: model.max_concurrency ?? undefined,
    is_default: model.is_default,
    weight: Number(model.weight),
  };
}

function defaultValues(
  activeProviders: readonly ProviderAdminView[],
  fallbackProviderId?: string,
): ModelFormValues {
  return {
    provider_id:
      activeProviders.find((provider) => provider.id === fallbackProviderId)
        ?.id ?? activeProviders[0]?.id,
    vendor_model_key: '',
    display_name: '',
    model_type: 'llm',
    status: STATUS_ACTIVE,
    supports_streaming: true,
    supports_function_call: false,
    supports_json_mode: false,
    max_input_tokens: 32000,
    context_window: 32768,
    max_output_tokens: 4096,
    is_default: false,
    weight: 1,
  };
}

export function ModelEditor({
  model,
  providers,
  activeProviders,
  fallbackProviderId,
  busy,
  onSave,
  onClose,
}: ModelEditorProps) {
  const [form] = Form.useForm<ModelFormValues>();
  const editorProviderId = Form.useWatch('provider_id', form);
  const editorModelType = Form.useWatch('model_type', form);
  const editorProvider = providers.find(
    (provider) => provider.id === editorProviderId,
  );
  const editorProviderOptions = model
    ? providers.filter(
        (provider) =>
          isActiveStatus(provider.status) || provider.id === editorProviderId,
      )
    : activeProviders;

  const showLlmFields =
    editorModelType === 'llm' ||
    (editorModelType === 'mixed' &&
      model !== undefined &&
      model.capabilities.includes('chat'));
  const showEmbeddingFields =
    editorModelType === 'embedding' ||
    (editorModelType === 'mixed' &&
      model !== undefined &&
      model.capabilities.includes('embedding'));
  const showRerankerFields =
    editorModelType === 'reranker' ||
    (editorModelType === 'mixed' &&
      model !== undefined &&
      model.capabilities.includes('reranker'));

  return (
    <Drawer
      title={model ? '编辑模型配置' : '手动注册模型'}
      open
      onClose={onClose}
      closable={!busy}
      keyboard={!busy}
      mask={{ closable: !busy }}
      destroyOnHidden
      placement="right"
      size="min(100vw, 720px)"
      footer={
        <div className={styles.drawerFooter ?? ''}>
          <div className={styles.probeControl ?? ''}>
            <Button
              disabled
              aria-describedby="model-probe-description"
              title="服务端暂未提供模型连通性探测接口"
            >
              连通性探测
            </Button>
            <Typography.Text id="model-probe-description" type="secondary">
              服务端暂未提供探测接口。
            </Typography.Text>
          </div>
          <div className={styles.drawerActions ?? ''}>
            <Button disabled={busy} onClick={onClose}>
              取消
            </Button>
            <Button
              type="primary"
              loading={busy}
              onClick={() => void form.submit()}
            >
              确认保存
            </Button>
          </div>
        </div>
      }
    >
      <Form<ModelFormValues>
        form={form}
        layout="vertical"
        className={styles.editorForm ?? ''}
        preserve={false}
        disabled={busy}
        scrollToFirstError
        initialValues={
          model
            ? valuesFromModel(model)
            : defaultValues(activeProviders, fallbackProviderId)
        }
        onValuesChange={(changedValues) => {
          const modelType = changedValues.model_type as ModelType | undefined;
          if (!modelType || modelType === 'mixed') return;
          form.setFieldsValue(
            modelType === 'llm'
              ? {
                  context_window: 32768,
                  max_output_tokens: 4096,
                  embedding_dimension: undefined,
                  max_batch_size: undefined,
                  supports_streaming: true,
                  supports_function_call: false,
                  supports_json_mode: false,
                }
              : {
                  context_window: undefined,
                  max_output_tokens: undefined,
                  embedding_dimension: undefined,
                  max_batch_size: undefined,
                  supports_streaming: false,
                  supports_function_call: false,
                  supports_json_mode: false,
                },
          );
        }}
        onFinish={(values) => onSave(values)}
      >
        <Alert
          className={styles.scopeNotice ?? ''}
          type="info"
          showIcon
          title="模型配置的当前支持范围"
          description="温度默认值、向量 Base64、自定义请求参数/请求头、模型版本与标签，以及保存前连通性探测，尚未接入服务端配置契约。"
        />
        <section aria-labelledby="model-basic-heading">
          <Typography.Title
            id="model-basic-heading"
            level={5}
            className={styles.sectionTitle ?? ''}
          >
            基础信息
          </Typography.Title>
          <div className={styles.formGrid ?? ''}>
            <Form.Item
              label="所属供应商"
              name="provider_id"
              rules={[{ required: true, message: '请选择已启用的供应商。' }]}
              className={styles.fullWidth ?? ''}
            >
              <Select
                aria-label="所属供应商"
                disabled={model !== undefined}
                placeholder="选择已启用的供应商"
                options={editorProviderOptions.map((provider) => ({
                  value: provider.id,
                  label: isActiveStatus(provider.status)
                    ? provider.name
                    : `${provider.name}（已停用）`,
                }))}
              />
            </Form.Item>
            {editorProvider ? (
              <Alert
                className={`${styles.providerSummary ?? ''} ${styles.fullWidth ?? ''}`}
                type={
                  editorProvider.provider_type ===
                  PROVIDER_TYPE_OPENAI_COMPATIBLE
                    ? 'info'
                    : 'warning'
                }
                showIcon
                title={`${editorProvider.name} · ${editorProvider.provider_type}`}
                description={
                  <div className={styles.providerDetails ?? ''}>
                    <Typography.Text>{editorProvider.base_url}</Typography.Text>
                    <Space wrap>
                      <Tag color="default">
                        {editorProvider.has_credential
                          ? '凭据已配置'
                          : '未配置凭据'}
                      </Tag>
                      {isActiveStatus(editorProvider.status) ? null : (
                        <Tag color="default">供应商已停用</Tag>
                      )}
                    </Space>
                    {editorProvider.provider_type !==
                    PROVIDER_TYPE_OPENAI_COMPATIBLE ? (
                      <Typography.Text type="warning">
                        当前没有此供应商类型的模型调用适配器。
                      </Typography.Text>
                    ) : null}
                  </div>
                }
              />
            ) : (
              <Alert
                className={styles.fullWidth ?? ''}
                type="warning"
                showIcon
                title="没有可用的启用供应商"
                description="请先在供应商管理中创建并启用供应商，再注册模型。"
              />
            )}
            <Form.Item
              label="模型调用编码"
              name="vendor_model_key"
              extra="必须与供应商接口要求的 model 参数完全一致。"
              rules={[
                {
                  required: true,
                  whitespace: true,
                  max: 256,
                  message: '请输入供应商要求的模型编码。',
                },
              ]}
            >
              <Input maxLength={256} autoComplete="off" />
            </Form.Item>
            <Form.Item
              label="模型展示名称"
              name="display_name"
              rules={[
                {
                  required: true,
                  whitespace: true,
                  max: 128,
                  message: '请输入模型展示名称。',
                },
              ]}
            >
              <Input maxLength={128} />
            </Form.Item>
            <Form.Item
              label="模型类型"
              name="model_type"
              extra={
                editorModelType === 'mixed'
                  ? '该历史模型包含多个核心能力，保存时会保留原能力。'
                  : undefined
              }
              rules={[{ required: true, message: '请选择模型类型。' }]}
            >
              <Select
                aria-label="模型类型"
                disabled={editorModelType === 'mixed'}
                options={[
                  ...MODEL_TYPE_OPTIONS,
                  ...(editorModelType === 'mixed'
                    ? [
                        {
                          label: '多能力（保留现有配置）',
                          value: 'mixed' as const,
                        },
                      ]
                    : []),
                ]}
              />
            </Form.Item>
            <Form.Item
              label="启用状态"
              name="status"
              getValueProps={(
                status: ModelFormValues['status'] | undefined,
              ) => ({
                checked: status === STATUS_ACTIVE,
              })}
              getValueFromEvent={(checked: boolean) =>
                checked ? STATUS_ACTIVE : STATUS_DISABLED
              }
            >
              <Switch
                checkedChildren="启用"
                unCheckedChildren="停用"
                aria-label="启用模型"
              />
            </Form.Item>
            <Form.Item
              label="最大输入 Token"
              name="max_input_tokens"
              rules={[
                {
                  required: true,
                  type: 'integer',
                  min: 1,
                  message: '请输入大于 0 的整数。',
                },
              ]}
            >
              <InputNumber
                min={1}
                precision={0}
                className={styles.numberInput ?? ''}
              />
            </Form.Item>
          </div>
        </section>

        {showLlmFields ? (
          <section aria-labelledby="model-llm-heading">
            <Typography.Title
              id="model-llm-heading"
              level={5}
              className={styles.sectionTitle ?? ''}
            >
              LLM 对话能力
            </Typography.Title>
            <div className={styles.formGrid ?? ''}>
              <Form.Item
                label="上下文窗口（Token）"
                name="context_window"
                rules={[
                  {
                    required: true,
                    type: 'integer',
                    min: 1,
                    message: '请输入大于 0 的整数。',
                  },
                ]}
              >
                <InputNumber
                  min={1}
                  precision={0}
                  className={styles.numberInput ?? ''}
                />
              </Form.Item>
              <Form.Item
                label="最大输出 Token"
                name="max_output_tokens"
                rules={[
                  {
                    required: true,
                    type: 'integer',
                    min: 1,
                    message: '请输入大于 0 的整数。',
                  },
                ]}
              >
                <InputNumber
                  min={1}
                  precision={0}
                  className={styles.numberInput ?? ''}
                />
              </Form.Item>
              <Form.Item
                label="支持流式输出"
                name="supports_streaming"
                valuePropName="checked"
              >
                <Switch aria-label="支持流式输出" />
              </Form.Item>
              <Form.Item
                label="支持 FunctionCall"
                name="supports_function_call"
                valuePropName="checked"
              >
                <Switch aria-label="支持 FunctionCall" />
              </Form.Item>
              <Form.Item
                label="支持 JSON 模式"
                name="supports_json_mode"
                valuePropName="checked"
              >
                <Switch aria-label="支持 JSON 模式" />
              </Form.Item>
            </div>
          </section>
        ) : null}

        {showEmbeddingFields ? (
          <section aria-labelledby="model-embedding-heading">
            <Typography.Title
              id="model-embedding-heading"
              level={5}
              className={styles.sectionTitle ?? ''}
            >
              Embedding 向量能力
            </Typography.Title>
            <div className={styles.formGrid ?? ''}>
              <Form.Item
                label="向量维度"
                name="embedding_dimension"
                rules={[
                  {
                    required: true,
                    type: 'integer',
                    min: 1,
                    message: '请输入大于 0 的整数。',
                  },
                ]}
              >
                <InputNumber
                  min={1}
                  precision={0}
                  className={styles.numberInput ?? ''}
                />
              </Form.Item>
              <Form.Item
                label="单次最大输入文本数"
                name="max_batch_size"
                rules={[
                  {
                    required: true,
                    type: 'integer',
                    min: 1,
                    message: '请输入大于 0 的整数。',
                  },
                ]}
              >
                <InputNumber
                  min={1}
                  precision={0}
                  className={styles.numberInput ?? ''}
                />
              </Form.Item>
              <Form.Item label="向量格式">
                <Input value="float（当前唯一支持）" readOnly />
              </Form.Item>
            </div>
          </section>
        ) : null}

        {showRerankerFields ? (
          <section aria-labelledby="model-reranker-heading">
            <Typography.Title
              id="model-reranker-heading"
              level={5}
              className={styles.sectionTitle ?? ''}
            >
              Reranker 重排能力
            </Typography.Title>
            <div className={styles.formGrid ?? ''}>
              <Form.Item
                label="单次最大候选条数"
                name="max_batch_size"
                rules={[
                  {
                    required: true,
                    type: 'integer',
                    min: 1,
                    message: '请输入大于 0 的整数。',
                  },
                ]}
              >
                <InputNumber
                  min={1}
                  precision={0}
                  className={styles.numberInput ?? ''}
                />
              </Form.Item>
            </div>
          </section>
        ) : null}

        <Form.Item noStyle>
          <Collapse
            className={styles.advanced ?? ''}
            items={[
              {
                key: 'advanced',
                label: '高级配置',
                children: (
                  <div className={styles.formGrid ?? ''}>
                    <Form.Item
                      label="Tokenizer 版本（可选）"
                      name="tokenizer_version"
                      extra="仅保留分词元数据，不参与当前托管模型调用准入。"
                      rules={[
                        {
                          whitespace: true,
                          max: 128,
                          message: '请输入有效版本或留空。',
                        },
                      ]}
                    >
                      <Input maxLength={128} allowClear />
                    </Form.Item>
                    <Form.Item label="每分钟请求上限" name="rpm_limit">
                      <InputNumber
                        min={1}
                        precision={0}
                        className={styles.numberInput ?? ''}
                      />
                    </Form.Item>
                    <Form.Item
                      label="每分钟 Token 上限"
                      name="tpm_limit"
                      extra="当前 MVP 未执行 TPM 限流；历史配置值仅保留展示。"
                    >
                      <InputNumber
                        disabled
                        min={1}
                        precision={0}
                        className={styles.numberInput ?? ''}
                      />
                    </Form.Item>
                    <Form.Item label="最大并发数" name="max_concurrency">
                      <InputNumber
                        min={1}
                        precision={0}
                        className={styles.numberInput ?? ''}
                      />
                    </Form.Item>
                    <Form.Item
                      label="权重 / 优先级"
                      name="weight"
                      extra="目前仅保存配置值，尚未用于模型负载均衡或故障降级。"
                      rules={[
                        {
                          required: true,
                          type: 'number',
                          min: 0.001,
                          message: '请输入大于 0 的权重。',
                        },
                      ]}
                    >
                      <InputNumber
                        min={0.001}
                        step={0.1}
                        className={styles.numberInput ?? ''}
                      />
                    </Form.Item>
                    <Form.Item
                      label="平台默认模型"
                      name="is_default"
                      valuePropName="checked"
                    >
                      <Checkbox>设为平台默认模型</Checkbox>
                    </Form.Item>
                    <Alert
                      className={styles.fullWidth ?? ''}
                      type="info"
                      showIcon
                      title="扩展配置尚未接入"
                      description="额外请求参数、自定义请求头、模型版本、标签和备注目前没有持久化字段。权重与限流字段仅作为配置保存。"
                    />
                  </div>
                ),
              },
            ]}
          />
        </Form.Item>
      </Form>
    </Drawer>
  );
}
