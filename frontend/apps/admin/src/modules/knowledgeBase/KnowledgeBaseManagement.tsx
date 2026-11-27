import { PlusOutlined } from '@ant-design/icons';
import { ProTable, type ProColumns } from '@ant-design/pro-components/table';
import {
  Alert,
  Button,
  Empty,
  Popconfirm,
  Result,
  Space,
  Tag,
  Typography,
} from 'antd';
import { useNavigate } from 'react-router';

import type { KnowledgeBaseAdminView } from '@enterprise-rag/api-client';

import { KnowledgeBaseEditor } from './KnowledgeBaseEditor';
import {
  formatKnowledgeBaseStatus,
  type KnowledgeBaseStatus,
} from './knowledgeBaseMeta';
import { useKnowledgeBaseManagement } from './useKnowledgeBaseManagement';

interface KnowledgeBaseSearch {
  readonly name?: string;
  readonly status?: KnowledgeBaseStatus;
}

/** Renders server-filtered KB records and the metadata management controls. */
export function KnowledgeBaseManagement() {
  const management = useKnowledgeBaseManagement();
  const navigate = useNavigate();
  const {
    items,
    total,
    listStatus,
    accessDenied,
    canManage,
    canCreate,
    models,
    modelsStatus,
    query,
    setQuery,
    busy,
    editor,
  } = management;

  const columns: ProColumns<KnowledgeBaseAdminView>[] = [
    {
      title: '知识库名称',
      dataIndex: 'name',
      width: 300,
      render: (_, record) => (
        <Space orientation="vertical" size={2}>
          <Button
            type="link"
            style={{ padding: 0, height: 'auto', fontWeight: 600 }}
            onClick={() => navigate(`/admin/knowledge-bases/${record.id}`)}
          >
            {record.name}
          </Button>
          <Typography.Text
            type="secondary"
            ellipsis={{ tooltip: record.description }}
          >
            {record.description || '暂无描述'}
          </Typography.Text>
        </Space>
      ),
      fieldProps: { maxLength: 200 },
    },
    {
      title: '嵌入模型',
      dataIndex: ['embedding', 'embedding_model_id'],
      search: false,
      width: 240,
      render: (_, record) => (
        <Space orientation="vertical" size={2}>
          <Typography.Text>{record.embedding_model_name}</Typography.Text>
          <Typography.Text type="secondary">
            {record.embedding.dimensions.toLocaleString()} 维
          </Typography.Text>
        </Space>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 130,
      valueType: 'select',
      valueEnum: {
        ACTIVE: { text: '启用', status: 'Success' },
        DISABLED: { text: '已停用', status: 'Default' },
        DELETING: { text: '删除中', status: 'Warning' },
        DELETED: { text: '已删除', status: 'Error' },
      },
      render: (_, record) => {
        const status = formatKnowledgeBaseStatus(record.status);
        return <Tag color={status.color}>{status.label}</Tag>;
      },
    },
    {
      title: '创建时间',
      dataIndex: 'created_at',
      search: false,
      valueType: 'dateTime',
      width: 190,
    },
    {
      title: '更新时间',
      dataIndex: 'updated_at',
      search: false,
      valueType: 'dateTime',
      width: 190,
    },
    {
      title: '操作',
      key: 'action',
      search: false,
      width: 250,
      render: (_: unknown, record: KnowledgeBaseAdminView) => {
        const editable =
          record.status === 'ACTIVE' || record.status === 'DISABLED';
        return (
          <Space size={0} wrap>
            <Button
              type="link"
              disabled={busy}
              onClick={() => navigate(`/admin/knowledge-bases/${record.id}`)}
            >
              详情
            </Button>
            {canManage && editable ? (
              <>
                <Button
                  type="link"
                  disabled={busy}
                  onClick={() => management.openEdit(record)}
                >
                  编辑
                </Button>
                <Popconfirm
                  title={
                    record.status === 'ACTIVE'
                      ? '停用此知识库？'
                      : '启用此知识库？'
                  }
                  description="状态变化会影响后续知识库访问。"
                  okText="确认"
                  cancelText="取消"
                  disabled={busy}
                  onConfirm={() => management.changeStatus(record)}
                >
                  <Button type="link" disabled={busy}>
                    {record.status === 'ACTIVE' ? '停用' : '启用'}
                  </Button>
                </Popconfirm>
                <Popconfirm
                  title="将知识库标记为删除中？"
                  description="当前操作不会直接删除文档或索引数据。"
                  okText="进入删除流程"
                  cancelText="取消"
                  okButtonProps={{ danger: true }}
                  disabled={busy}
                  onConfirm={() => management.remove(record)}
                >
                  <Button type="link" danger disabled={busy}>
                    删除
                  </Button>
                </Popconfirm>
              </>
            ) : null}
          </Space>
        );
      },
    },
  ];

  if (accessDenied)
    return (
      <Result
        status={accessDenied === 401 ? 'error' : '403'}
        title={accessDenied === 401 ? '登录已过期' : '暂无访问权限'}
        subTitle="请重新确认登录状态和知识库访问权限。"
        extra={
          <Button onClick={() => window.location.reload()}>重新确认登录</Button>
        }
      />
    );

  return (
    <>
      {canManage && modelsStatus === 'ready' && models.length === 0 ? (
        <Alert
          type="warning"
          showIcon
          title="暂无可用的 Embedding 模型"
          description="请先在模型管理中启用 Embedding 模型，再创建知识库。"
          style={{ marginBottom: 16 }}
        />
      ) : null}
      {canManage && modelsStatus === 'error' ? (
        <Alert
          type="warning"
          showIcon
          title="Embedding 模型列表暂不可用"
          description="当前不能新建知识库；请检查错误通知并重新加载页面。"
          style={{ marginBottom: 16 }}
        />
      ) : null}
      <ProTable<KnowledgeBaseAdminView, KnowledgeBaseSearch>
        rowKey="id"
        headerTitle="知识库列表"
        columns={columns}
        dataSource={items}
        loading={listStatus === 'loading'}
        manualRequest
        scroll={{ x: 1300 }}
        search={{
          labelWidth: 'auto',
          defaultCollapsed: false,
          collapseRender: false,
        }}
        options={{
          density: true,
          setting: true,
          reload: () => management.refresh(),
        }}
        onSubmit={(values) => {
          setQuery({
            page: 1,
            page_size: query.page_size,
            ...(values.name?.trim() ? { name: values.name.trim() } : {}),
            ...(values.status ? { status: values.status } : {}),
          });
        }}
        onReset={() => setQuery({ page: 1, page_size: query.page_size })}
        toolBarRender={() =>
          canManage
            ? [
                <Button
                  key="create"
                  type="primary"
                  icon={<PlusOutlined aria-hidden="true" />}
                  disabled={busy || !canCreate}
                  onClick={management.openCreate}
                >
                  新建知识库
                </Button>,
              ]
            : []
        }
        pagination={{
          current: query.page,
          pageSize: query.page_size,
          total,
          showSizeChanger: true,
          pageSizeOptions: [10, 20, 50, 100],
          showTotal: (count) => `共 ${count} 个知识库`,
          onChange: (nextPage, pageSize) =>
            setQuery((current) => ({
              ...current,
              page: nextPage,
              page_size: pageSize,
            })),
        }}
        locale={{
          emptyText: (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description={
                listStatus === 'error'
                  ? '知识库列表加载失败，请按错误通知检查后重试。'
                  : '暂无知识库配置。'
              }
            />
          ),
        }}
      />
      {editor ? (
        <KnowledgeBaseEditor
          key={editor === 'create' ? 'create' : editor.id}
          knowledgeBase={editor === 'create' ? undefined : editor}
          models={models}
          modelsLoading={modelsStatus === 'loading'}
          busy={busy}
          onSave={management.save}
          onClose={management.closeEditor}
        />
      ) : null}
    </>
  );
}
