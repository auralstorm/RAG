import { PlusOutlined, ReloadOutlined } from '@ant-design/icons';
import { ProTable, type ProColumns } from '@ant-design/pro-components/table';
import {
  Alert,
  App as AntdApp,
  Button,
  Checkbox,
  Collapse,
  Drawer,
  Flex,
  Form,
  Grid,
  Input,
  InputNumber,
  Popconfirm,
  Result,
  Select,
  Space,
  Switch,
  Tag,
  Typography,
} from 'antd';
import { useEffect, useState } from 'react';

import { businessClient } from '@admin/api/businessClient';
import { useSessionState } from '@admin/app/session';
import type {
  CreateModel,
  ModelAdminView,
  ModelCapability,
  ProviderAdminView,
  UpdateModel,
} from '@enterprise-rag/api-client';
import { HttpError } from '@enterprise-rag/api-client';

import styles from './model.module.css';

type ModelType = 'llm' | 'embedding' | 'reranker' | 'mixed';

type FormValues = {
  provider_id?: string | undefined;
  vendor_model_key: string;
  display_name: string;
  model_type: ModelType;
  status: 'ACTIVE' | 'DISABLED';
  supports_streaming: boolean;
  supports_function_call: boolean;
  supports_json_mode: boolean;
  tokenizer_version: string;
  max_input_tokens: number;
  context_window?: number | undefined;
  max_output_tokens?: number | undefined;
  embedding_dimension?: number | undefined;
  max_batch_size?: number | undefined;
  rpm_limit?: number | undefined;
  tpm_limit?: number | undefined;
  max_concurrency?: number | undefined;
  is_default: boolean;
  weight: number;
};

const CAPABILITIES: { label: string; value: ModelCapability }[] = [
  { label: 'LLM 对话', value: 'chat' },
  { label: 'Embedding 向量', value: 'embedding' },
  { label: 'Reranker 重排', value: 'reranker' },
];

const MODEL_CAPABILITY_LABELS: Record<ModelCapability, string> = {
  chat: 'LLM 对话',
  streaming: '流式输出',
  embedding: 'Embedding 向量',
  reranker: 'Reranker 重排',
  tool_call: 'FunctionCall',
  json_mode: 'JSON 模式',
};

const MODEL_TYPE_OPTIONS: { label: string; value: ModelType }[] = [
  { label: 'LLM 对话', value: 'llm' },
  { label: 'Embedding 向量', value: 'embedding' },
  { label: 'Reranker 重排', value: 'reranker' },
];

function modelTypeFor(model: ModelAdminView): ModelType {
  const core = model.capabilities.filter((capability) =>
    CAPABILITIES.some((item) => item.value === capability),
  );
  if (core.length !== 1) return 'mixed';
  if (core[0] === 'chat') return 'llm';
  if (core[0] === 'embedding') return 'embedding';
  return 'reranker';
}

function errorStatus(error: unknown): 401 | 403 | undefined {
  return error instanceof HttpError &&
    (error.status === 401 || error.status === 403)
    ? error.status
    : undefined;
}

export function ModelManagement() {
  const screens = Grid.useBreakpoint();
  const isCompact = !screens.sm;
  const session = useSessionState();
  const policyVersion =
    session.status === 'authenticated'
      ? session.authorization.policyVersion
      : undefined;
  const canManage =
    session.status === 'authenticated' &&
    session.authorization.permissionCodes.includes('model.manage');
  const [providers, setProviders] = useState<readonly ProviderAdminView[]>([]);
  const [providerId, setProviderId] = useState<string>();
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState(false);
  const [denied, setDenied] = useState<401 | 403>();
  const [editor, setEditor] = useState<ModelAdminView | 'create' | null>(null);
  const [form] = Form.useForm<FormValues>();
  const [refreshKey, setRefreshKey] = useState(0);
  const { message } = AntdApp.useApp();

  useEffect(() => {
    const controller = new AbortController();
    void businessClient.providers
      .list({ page: 1, page_size: 100 }, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        setProviders(result.items);
        setProviderId((current) => current ?? result.items[0]?.id);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setDenied(errorStatus(error));
      });
    return () => controller.abort();
  }, []);

  const queryKey = providerId
    ? JSON.stringify([providerId, page, refreshKey])
    : null;
  const [modelSnapshot, setModelSnapshot] = useState<{
    readonly queryKey: string;
    readonly items: readonly ModelAdminView[];
    readonly total: number;
  }>();

  useEffect(() => {
    if (!providerId || !queryKey) return;
    const controller = new AbortController();
    void businessClient.models
      .list(providerId, { page, page_size: 20 }, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        setModelSnapshot({
          queryKey,
          items: result.items,
          total: result.total,
        });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setDenied(errorStatus(error));
        setModelSnapshot({ queryKey, items: [], total: 0 });
      });
    return () => controller.abort();
  }, [providerId, page, queryKey]);

  const currentSnapshot =
    queryKey && modelSnapshot?.queryKey === queryKey
      ? modelSnapshot
      : undefined;
  const items = currentSnapshot?.items ?? [];
  const total = currentSnapshot?.total ?? 0;
  const loading = queryKey !== null && currentSnapshot === undefined;

  const selectedProvider = providers.find(
    (provider) => provider.id === providerId,
  );
  const activeProviders = providers.filter(
    (provider) => provider.status === 'ACTIVE',
  );
  const editorProviderId = Form.useWatch('provider_id', form);
  const editorModelType = Form.useWatch('model_type', form);
  const editorProvider = providers.find(
    (provider) => provider.id === editorProviderId,
  );
  const editorProviderOptions =
    editor === 'create'
      ? activeProviders
      : providers.filter(
          (provider) =>
            provider.status === 'ACTIVE' || provider.id === editorProviderId,
        );
  const showLlmFields =
    editorModelType === 'llm' ||
    (editorModelType === 'mixed' &&
      editor !== null &&
      editor !== 'create' &&
      editor.capabilities.includes('chat'));
  const showEmbeddingFields =
    editorModelType === 'embedding' ||
    (editorModelType === 'mixed' &&
      editor !== null &&
      editor !== 'create' &&
      editor.capabilities.includes('embedding'));
  const showRerankerFields =
    editorModelType === 'reranker' ||
    (editorModelType === 'mixed' &&
      editor !== null &&
      editor !== 'create' &&
      editor.capabilities.includes('reranker'));

  function openEditor(model?: ModelAdminView) {
    form.resetFields();
    setEditor(model ?? 'create');
    form.setFieldsValue(
      model
        ? {
            provider_id: model.provider_id,
            vendor_model_key: model.vendor_model_key,
            display_name: model.display_name,
            model_type: modelTypeFor(model),
            status: model.status,
            supports_streaming: model.capabilities.includes('streaming'),
            supports_function_call: model.capabilities.includes('tool_call'),
            supports_json_mode: model.capabilities.includes('json_mode'),
            tokenizer_version: model.tokenizer_version,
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
          }
        : {
            provider_id:
              activeProviders.find((provider) => provider.id === providerId)
                ?.id ?? activeProviders[0]?.id,
            model_type: 'llm',
            status: 'ACTIVE',
            supports_streaming: true,
            supports_function_call: false,
            supports_json_mode: false,
            tokenizer_version: 'tokenizer-v1',
            max_input_tokens: 32000,
            context_window: 32768,
            max_output_tokens: 4096,
            is_default: false,
            weight: 1,
          },
    );
  }

  async function save(values: FormValues) {
    const targetProviderId =
      editor === 'create' ? values.provider_id : editor?.provider_id;
    if (!targetProviderId || !policyVersion || !canManage || !editor) return;
    const capabilities: ModelCapability[] =
      editor !== 'create' && values.model_type === 'mixed'
        ? [...editor.capabilities]
        : values.model_type === 'llm'
          ? [
              'chat',
              ...(values.supports_streaming ? (['streaming'] as const) : []),
              ...(values.supports_function_call
                ? (['tool_call'] as const)
                : []),
              ...(values.supports_json_mode ? (['json_mode'] as const) : []),
            ]
          : values.model_type === 'embedding'
            ? ['embedding']
            : ['reranker'];
    const hasChat = capabilities.includes('chat');
    const hasBatch =
      capabilities.includes('embedding') || capabilities.includes('reranker');
    const common = {
      vendor_model_key: values.vendor_model_key.trim(),
      display_name: values.display_name.trim(),
      capabilities,
      tokenizer_version: values.tokenizer_version.trim(),
      max_input_tokens: values.max_input_tokens,
      context_window: hasChat ? (values.context_window ?? null) : null,
      max_output_tokens: hasChat ? (values.max_output_tokens ?? null) : null,
      embedding_dimension: capabilities.includes('embedding')
        ? (values.embedding_dimension ?? null)
        : null,
      max_batch_size: hasBatch ? (values.max_batch_size ?? null) : null,
      ...(values.rpm_limit
        ? { rpm_limit: values.rpm_limit }
        : { rpm_limit: null }),
      ...(values.tpm_limit
        ? { tpm_limit: values.tpm_limit }
        : { tpm_limit: null }),
      ...(values.max_concurrency
        ? { max_concurrency: values.max_concurrency }
        : { max_concurrency: null }),
      status: values.status,
      is_default: values.is_default,
      weight: values.weight,
    };
    setBusy(true);
    try {
      if (editor === 'create') {
        const payload: CreateModel = {
          ...common,
          expected_policy_version: policyVersion,
          confirm: true,
        };
        await businessClient.models.create(targetProviderId, payload);
      } else {
        const payload: UpdateModel = {
          ...common,
          expected_policy_version: policyVersion,
          expected_config_version: editor.config_version,
          confirm: true,
        };
        await businessClient.models.update(editor.id, payload);
      }
      setEditor(null);
      setPage(1);
      if (providerId !== targetProviderId) setProviderId(targetProviderId);
      setRefreshKey((value) => value + 1);
      message.success('模型配置已保存');
    } catch (error) {
      if (errorStatus(error)) setDenied(errorStatus(error));
    } finally {
      setBusy(false);
    }
  }

  async function changeStatus(model: ModelAdminView) {
    if (!policyVersion || !canManage) return;
    setBusy(true);
    try {
      await businessClient.models.update(model.id, {
        expected_policy_version: policyVersion,
        expected_config_version: model.config_version,
        confirm: true,
        status: model.status === 'ACTIVE' ? 'DISABLED' : 'ACTIVE',
      });
      setRefreshKey((value) => value + 1);
    } catch (error) {
      if (errorStatus(error)) setDenied(errorStatus(error));
    } finally {
      setBusy(false);
    }
  }

  async function remove(model: ModelAdminView) {
    if (!policyVersion || !canManage) return;
    setBusy(true);
    try {
      await businessClient.models.delete(model.id, {
        expected_policy_version: policyVersion,
        expected_config_version: model.config_version,
        confirm: true,
      });
      if (items.length === 1 && page > 1) setPage((value) => value - 1);
      else setRefreshKey((value) => value + 1);
    } catch (error) {
      if (errorStatus(error)) setDenied(errorStatus(error));
    } finally {
      setBusy(false);
    }
  }

  const columns: ProColumns<ModelAdminView>[] = [
    { title: '模型名称', dataIndex: 'display_name', width: 180 },
    {
      title: '供应商模型标识',
      dataIndex: 'vendor_model_key',
      width: 220,
      ellipsis: true,
    },
    {
      title: '能力',
      dataIndex: 'capabilities',
      width: 220,
      render: (_, model) => (
        <Space wrap>
          {model.capabilities.map((item) => (
            <Tag key={item}>{MODEL_CAPABILITY_LABELS[item]}</Tag>
          ))}
        </Space>
      ),
    },
    {
      title: '上下文',
      dataIndex: 'context_window',
      width: 100,
      render: (_, model) => model.context_window ?? '—',
    },
    {
      title: '向量维度',
      dataIndex: 'embedding_dimension',
      width: 100,
      render: (_, model) => model.embedding_dimension ?? '—',
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 90,
      render: (_, model) => (
        <Tag color={model.status === 'ACTIVE' ? 'success' : 'default'}>
          {model.status === 'ACTIVE' ? '启用' : '停用'}
        </Tag>
      ),
    },
    {
      title: '默认模型',
      dataIndex: 'is_default',
      width: 100,
      render: (_, model) =>
        model.is_default ? <Tag color="processing">默认</Tag> : '—',
    },
    {
      title: '操作',
      key: 'actions',
      width: 200,
      render: (_, model) =>
        canManage ? (
          <Space>
            <Button
              type="link"
              disabled={busy}
              onClick={() => openEditor(model)}
            >
              编辑
            </Button>
            <Popconfirm
              title={
                model.status === 'ACTIVE' ? '停用此模型？' : '启用此模型？'
              }
              okText="确认"
              cancelText="取消"
              onConfirm={() => changeStatus(model)}
            >
              <Button type="link" disabled={busy}>
                {model.status === 'ACTIVE' ? '停用' : '启用'}
              </Button>
            </Popconfirm>
            <Popconfirm
              title="删除此模型？"
              description="配置会软删除并保留版本历史。"
              okText="删除"
              cancelText="取消"
              okButtonProps={{ danger: true }}
              onConfirm={() => remove(model)}
            >
              <Button type="link" danger disabled={busy}>
                删除
              </Button>
            </Popconfirm>
          </Space>
        ) : null,
    },
  ];

  if (denied)
    return (
      <Result
        status={denied === 401 ? 'info' : '403'}
        title={denied === 401 ? '登录已过期' : '暂无访问权限'}
        subTitle="请重新确认登录状态和模型管理权限。"
        extra={
          <Button onClick={() => window.location.reload()}>重新确认登录</Button>
        }
      />
    );

  return (
    <>
      <Flex
        vertical={isCompact}
        align={isCompact ? 'stretch' : 'center'}
        gap="small"
        style={{ marginBottom: 16, width: isCompact ? '100%' : undefined }}
      >
        <Typography.Text>模型供应商</Typography.Text>
        <Select
          aria-label="选择模型供应商"
          placeholder="选择供应商"
          value={providerId}
          style={{
            width: isCompact ? '100%' : 260,
            maxWidth: '100%',
            minWidth: 0,
          }}
          options={providers.map((provider) => ({
            value: provider.id,
            label: provider.name,
          }))}
          onChange={(value) => {
            setPage(1);
            setProviderId(value);
          }}
        />
      </Flex>
      <ProTable<ModelAdminView>
        rowKey="id"
        headerTitle={
          selectedProvider ? `${selectedProvider.name} · 模型列表` : '模型列表'
        }
        columns={columns}
        dataSource={[...items]}
        scroll={{ x: 'max-content' }}
        loading={loading}
        search={false}
        options={false}
        pagination={{
          current: page,
          pageSize: 20,
          total,
          showSizeChanger: false,
          onChange: setPage,
        }}
        toolBarRender={() => [
          <Button
            key="refresh"
            icon={<ReloadOutlined />}
            disabled={busy}
            onClick={() => setRefreshKey((value) => value + 1)}
          >
            刷新
          </Button>,
          ...(canManage && providerId
            ? [
                <Button
                  key="create"
                  type="primary"
                  icon={<PlusOutlined />}
                  disabled={busy}
                  onClick={() => openEditor()}
                >
                  注册模型
                </Button>,
              ]
            : []),
        ]}
        locale={{
          emptyText: providerId ? '暂无模型配置' : '请先选择或创建模型供应商',
        }}
      />
      <Drawer
        title={editor === 'create' ? '手动注册模型' : '编辑模型配置'}
        open={editor !== null}
        onClose={() => !busy && setEditor(null)}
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
              <Button disabled={busy} onClick={() => setEditor(null)}>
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
        <Form<FormValues>
          form={form}
          layout="vertical"
          className={styles.editorForm ?? ''}
          preserve={false}
          disabled={busy}
          scrollToFirstError
          onValuesChange={(changedValues) => {
            const modelType = changedValues.model_type;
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
          onFinish={(values) => void save(values)}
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
                  disabled={editor !== 'create'}
                  placeholder="选择已启用的供应商"
                  options={editorProviderOptions.map((provider) => ({
                    value: provider.id,
                    label:
                      provider.status === 'ACTIVE'
                        ? provider.name
                        : `${provider.name}（已停用）`,
                  }))}
                />
              </Form.Item>
              {editorProvider ? (
                <Alert
                  className={`${styles.providerSummary ?? ''} ${styles.fullWidth ?? ''}`}
                  type={
                    editorProvider.provider_type === 'openai_compatible'
                      ? 'info'
                      : 'warning'
                  }
                  showIcon
                  title={`${editorProvider.name} · ${editorProvider.provider_type}`}
                  description={
                    <div className={styles.providerDetails ?? ''}>
                      <Typography.Text>
                        {editorProvider.base_url}
                      </Typography.Text>
                      <Space wrap>
                        <Tag color="default">
                          {editorProvider.has_credential
                            ? '凭据已配置'
                            : '未配置凭据'}
                        </Tag>
                        {editorProvider.status === 'ACTIVE' ? null : (
                          <Tag color="default">供应商已停用</Tag>
                        )}
                      </Space>
                      {editorProvider.provider_type !== 'openai_compatible' ? (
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
                getValueProps={(status: FormValues['status'] | undefined) => ({
                  checked: status === 'ACTIVE',
                })}
                getValueFromEvent={(checked: boolean) =>
                  checked ? 'ACTIVE' : 'DISABLED'
                }
              >
                <Switch
                  checkedChildren="启用"
                  unCheckedChildren="停用"
                  aria-label="启用模型"
                />
              </Form.Item>
              <Form.Item
                label="Tokenizer 版本"
                name="tokenizer_version"
                extra="用于调用侧 Token 计量与上下文处理。"
                rules={[
                  {
                    required: true,
                    whitespace: true,
                    max: 128,
                    message: '请输入 Tokenizer 版本。',
                  },
                ]}
              >
                <Input maxLength={128} />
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
                      <Form.Item label="每分钟请求上限" name="rpm_limit">
                        <InputNumber
                          min={1}
                          precision={0}
                          className={styles.numberInput ?? ''}
                        />
                      </Form.Item>
                      <Form.Item label="每分钟 Token 上限" name="tpm_limit">
                        <InputNumber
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
    </>
  );
}
