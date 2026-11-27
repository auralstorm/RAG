import {
  Alert,
  Button,
  Drawer,
  Form,
  Input,
  Select,
  Space,
  Typography,
} from 'antd';

import type {
  EmbeddingModelOption,
  KnowledgeBaseAdminView,
} from '@enterprise-rag/api-client';

import type { KnowledgeBaseFormValues } from './useKnowledgeBaseManagement';

interface KnowledgeBaseEditorProps {
  readonly knowledgeBase?: KnowledgeBaseAdminView | undefined;
  readonly models: readonly EmbeddingModelOption[];
  readonly modelsLoading: boolean;
  readonly busy: boolean;
  readonly onSave: (values: KnowledgeBaseFormValues) => void;
  readonly onClose: () => void;
}

function valuesFromKnowledgeBase(
  knowledgeBase: KnowledgeBaseAdminView,
): KnowledgeBaseFormValues {
  return {
    name: knowledgeBase.name,
    description: knowledgeBase.description,
    status: knowledgeBase.status === 'DISABLED' ? 'DISABLED' : 'ACTIVE',
    embedding_model_id: knowledgeBase.embedding.embedding_model_id,
  };
}

function initialValues(
  knowledgeBase: KnowledgeBaseAdminView | undefined,
  models: readonly EmbeddingModelOption[],
): KnowledgeBaseFormValues {
  if (knowledgeBase) return valuesFromKnowledgeBase(knowledgeBase);
  return {
    name: '',
    description: '',
    status: 'ACTIVE',
    embedding_model_id: models[0]?.id ?? '',
  };
}

export function KnowledgeBaseEditor({
  knowledgeBase,
  models,
  modelsLoading,
  busy,
  onSave,
  onClose,
}: KnowledgeBaseEditorProps) {
  const [form] = Form.useForm<KnowledgeBaseFormValues>();
  const modelOptions = models.map((model) => ({
    value: model.id,
    label: `${model.display_name} · ${model.dimensions} 维`,
  }));
  if (
    knowledgeBase &&
    !modelOptions.some(
      (option) => option.value === knowledgeBase.embedding.embedding_model_id,
    )
  ) {
    modelOptions.push({
      value: knowledgeBase.embedding.embedding_model_id,
      label: `${knowledgeBase.embedding_model_name} · ${knowledgeBase.embedding.dimensions} 维（当前绑定）`,
    });
  }

  const canChangeModel =
    knowledgeBase === undefined ||
    knowledgeBase.active_index_version_id === null;

  return (
    <Drawer
      title={knowledgeBase ? '编辑知识库' : '新建知识库'}
      open
      onClose={onClose}
      closable={!busy}
      keyboard={!busy}
      mask={{ closable: !busy }}
      destroyOnHidden
      placement="right"
      size="min(100vw, 640px)"
      footer={
        <Space style={{ display: 'flex', justifyContent: 'flex-end' }}>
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
        </Space>
      }
    >
      <Form<KnowledgeBaseFormValues>
        form={form}
        layout="vertical"
        preserve={false}
        disabled={busy}
        scrollToFirstError
        initialValues={initialValues(knowledgeBase, models)}
        onFinish={onSave}
      >
        <Alert
          showIcon
          type="info"
          title="知识库配置"
          description="向量模型的配置版本和维度由服务端绑定。已有活动索引时不能更换模型。文档统计、索引构建与发布尚未接入；已上传原件只建立待处理记录，暂不会用于问答。"
          style={{ marginBottom: 24 }}
        />
        <Form.Item
          label="名称"
          name="name"
          rules={[
            { required: true, whitespace: true, message: '请输入知识库名称。' },
            { max: 200, message: '知识库名称不能超过 200 个字符。' },
          ]}
        >
          <Input showCount maxLength={200} placeholder="例如：产品使用手册" />
        </Form.Item>
        <Form.Item
          label="描述"
          name="description"
          rules={[{ max: 4000, message: '描述不能超过 4000 个字符。' }]}
        >
          <Input.TextArea
            showCount
            maxLength={4000}
            autoSize={{ minRows: 3, maxRows: 8 }}
            placeholder="说明知识库用途、收录范围与适用人群"
          />
        </Form.Item>
        <Form.Item
          label="嵌入模型"
          name="embedding_model_id"
          rules={[{ required: true, message: '请选择已启用的向量模型。' }]}
          extra={
            knowledgeBase?.active_index_version_id
              ? '当前知识库已有活动索引，模型绑定不可修改。'
              : '只显示已启用的供应商与 Embedding 模型。'
          }
        >
          <Select
            aria-label="嵌入模型"
            loading={modelsLoading}
            disabled={!canChangeModel || modelsLoading}
            placeholder="选择向量模型"
            options={modelOptions}
          />
        </Form.Item>
        {knowledgeBase ? (
          <Form.Item label="启用状态" name="status">
            <Select
              aria-label="启用状态"
              options={[
                { value: 'ACTIVE', label: '启用' },
                { value: 'DISABLED', label: '停用' },
              ]}
            />
          </Form.Item>
        ) : (
          <Typography.Text type="secondary">
            新建后默认启用，可在列表中停用。
          </Typography.Text>
        )}
      </Form>
    </Drawer>
  );
}
