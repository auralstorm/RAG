import { PlusOutlined, ReloadOutlined } from '@ant-design/icons';
import { ProTable, type ProColumns } from '@ant-design/pro-components/table';
import {
  Button,
  Empty,
  Flex,
  Grid,
  Popconfirm,
  Result,
  Select,
  Space,
  Tag,
  Typography,
} from 'antd';

import type { ModelAdminView } from '@enterprise-rag/api-client';

import {
  STATUS_LABELS,
  STATUS_TAG_COLORS,
  isActiveStatus,
} from '../../registryMeta';
import { ModelEditor } from '../ModelEditor';
import { MODEL_CAPABILITY_LABELS } from '../modelMeta';
import { useModelManagement } from '../useModelManagement';

export function ModelManagement() {
  const management = useModelManagement();
  const screens = Grid.useBreakpoint();
  const isCompact = !screens.sm;
  const {
    providers,
    activeProviders,
    selectedProvider,
    items,
    total,
    loading,
    error,
    accessDenied,
    providerId,
    setProviderId,
    page,
    setPage,
    busy,
    editor,
    canManage,
    openEditor,
    closeEditor,
    save,
    changeStatus,
    remove,
  } = management;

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
        <Tag color={STATUS_TAG_COLORS[model.status]}>
          {STATUS_LABELS[model.status]}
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
                isActiveStatus(model.status) ? '停用此模型？' : '启用此模型？'
              }
              okText="确认"
              cancelText="取消"
              onConfirm={() => changeStatus(model)}
            >
              <Button type="link" disabled={busy}>
                {isActiveStatus(model.status) ? '停用' : '启用'}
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

  if (accessDenied)
    return (
      <Result
        status={accessDenied === 401 ? 'info' : '403'}
        title={accessDenied === 401 ? '登录已过期' : '暂无访问权限'}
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
            onClick={management.refresh}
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
          emptyText: (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description={
                error
                  ? '列表加载失败。'
                  : providerId
                    ? '暂无模型配置'
                    : '请先选择或创建模型供应商'
              }
            >
              {error ? (
                <Button onClick={management.refresh}>重试</Button>
              ) : null}
            </Empty>
          ),
        }}
      />
      {editor !== null ? (
        <ModelEditor
          key={editor === 'create' ? 'create' : editor.id}
          model={editor === 'create' ? undefined : editor}
          providers={providers}
          activeProviders={activeProviders}
          fallbackProviderId={providerId}
          busy={busy}
          onSave={save}
          onClose={closeEditor}
        />
      ) : null}
    </>
  );
}
