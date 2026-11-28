import {
  Alert,
  Button,
  Empty,
  Form,
  Popconfirm,
  Result,
  Select,
  Space,
  Table,
  Tag,
  Typography,
} from 'antd';

import type { GrantView } from '@enterprise-rag/api-client';

import type { GrantFormValues } from '../knowledgeBaseForms';
import { useKnowledgePermissions } from '../useKnowledgePermissions';

type Application = GrantView['application'];

interface KnowledgeBasePermissionsProps {
  readonly knowledgeBaseId: string;
}

function principalTypeLabel(type: GrantView['grant']['principal_type']) {
  const labels: Record<GrantView['grant']['principal_type'], string> = {
    USER: '用户',
    ROLE: '角色',
    GROUP: '用户组',
    ADMIN_USER: '管理员账号',
    EMPLOYEE: '员工身份',
  };
  return labels[type];
}

/** Manages role-based READ grants while keeping ACL authorization server-owned. */
export function KnowledgeBasePermissions({
  knowledgeBaseId,
}: KnowledgeBasePermissionsProps) {
  const {
    grants,
    loadState,
    accessDenied,
    busy,
    setApplication,
    canManageAcl,
    assignableRoles,
    rolesById,
    refresh,
    submitGrant,
    revokeGrant,
  } = useKnowledgePermissions(knowledgeBaseId);
  const [form] = Form.useForm<GrantFormValues>();

  if (accessDenied)
    return (
      <Result
        status={accessDenied === 401 ? 'error' : '403'}
        title={accessDenied === 401 ? '登录已过期' : '暂无授权查看权限'}
        subTitle="请重新确认登录状态和知识库权限。"
      />
    );

  const columns = [
    {
      title: '授权主体',
      key: 'principal',
      render: (_: unknown, item: GrantView) => {
        const grant = item.grant;
        const role =
          grant.principal_type === 'ROLE'
            ? rolesById.get(grant.principal_id)
            : undefined;
        return (
          <Space orientation="vertical" size={2}>
            <Typography.Text>
              {role?.name ?? principalTypeLabel(grant.principal_type)}
            </Typography.Text>
            {role ? (
              <Typography.Text type="secondary">{role.code}</Typography.Text>
            ) : (
              <Typography.Text type="secondary" copyable>
                {grant.principal_id}
              </Typography.Text>
            )}
          </Space>
        );
      },
    },
    {
      title: '应用',
      dataIndex: 'application',
      width: 120,
      render: (_: unknown, item: GrantView) => (
        <Tag color={item.application === 'admin' ? 'blue' : 'purple'}>
          {item.application === 'admin' ? 'Admin' : 'Chat'}
        </Tag>
      ),
    },
    {
      title: '权限',
      dataIndex: ['grant', 'permission'],
      width: 120,
      render: (_: unknown, item: GrantView) => (
        <Tag
          color={item.grant.permission === 'MANAGE' ? 'orange' : 'processing'}
        >
          {item.grant.permission === 'MANAGE' ? '管理' : '读取'}
        </Tag>
      ),
    },
    {
      title: '操作',
      key: 'action',
      width: 120,
      render: (_: unknown, item: GrantView) =>
        canManageAcl ? (
          <Popconfirm
            title="撤销这条知识库授权？"
            description="撤销后，主体将不再通过此授权访问对应应用中的知识库。"
            okText="撤销授权"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            disabled={busy}
            onConfirm={() => revokeGrant(item.grant)}
          >
            <Button type="link" danger disabled={busy}>
              撤权
            </Button>
          </Popconfirm>
        ) : null,
    },
  ];

  return (
    <Space orientation="vertical" size="large" style={{ display: 'flex' }}>
      <Alert
        type="info"
        showIcon
        title="授权范围"
        description="当前页面支持按角色授予 READ 权限。Chat 授权由当前 Chat 身份与 KB Grant 共同判断；Admin 还要求角色拥有 kb.read。用户和用户组授权入口尚未接入。"
      />
      {canManageAcl ? (
        <Form<GrantFormValues>
          form={form}
          layout="inline"
          initialValues={{ application: 'chat' }}
          onFinish={(values) =>
            void submitGrant(values).then(() => form.resetFields(['roleId']))
          }
        >
          <Form.Item
            label="应用"
            name="application"
            rules={[{ required: true }]}
          >
            <Select
              aria-label="授权应用"
              style={{ width: 140 }}
              options={[
                { value: 'chat', label: 'Chat' },
                { value: 'admin', label: 'Admin' },
              ]}
              onChange={(value: Application) => {
                setApplication(value);
                form.setFieldValue('roleId', undefined);
              }}
            />
          </Form.Item>
          <Form.Item
            label="角色"
            name="roleId"
            rules={[{ required: true, message: '请选择需要授权的角色。' }]}
          >
            <Select
              aria-label="授权角色"
              showSearch={{ optionFilterProp: 'label' }}
              loading={loadState === 'loading'}
              disabled={loadState !== 'ready' || assignableRoles.length === 0}
              placeholder="选择具有知识库读取权限的角色"
              style={{ width: 280 }}
              options={assignableRoles.map(({ role }) => ({
                value: role.id,
                label: `${role.name}（${role.code}）`,
              }))}
            />
          </Form.Item>
          <Form.Item>
            <Button
              type="primary"
              htmlType="submit"
              loading={busy}
              disabled={loadState !== 'ready' || assignableRoles.length === 0}
            >
              授予读取权限
            </Button>
          </Form.Item>
        </Form>
      ) : null}
      {canManageAcl && loadState === 'ready' && assignableRoles.length === 0 ? (
        <Typography.Text type="secondary">
          当前应用没有可新增授权的角色，或符合条件的角色都已获得授权。
        </Typography.Text>
      ) : null}
      <Table<GrantView>
        rowKey={(item) => item.grant.id}
        columns={columns}
        dataSource={grants}
        loading={loadState === 'loading'}
        pagination={{
          pageSize: 10,
          showSizeChanger: true,
          pageSizeOptions: [10, 20, 50],
        }}
        locale={{
          emptyText: (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description={
                loadState === 'error'
                  ? '授权列表加载失败。'
                  : '暂无知识库授权记录。'
              }
            >
              {loadState === 'error' ? (
                <Button onClick={refresh}>重试</Button>
              ) : null}
            </Empty>
          ),
        }}
      />
    </Space>
  );
}
