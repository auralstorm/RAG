import {
  Alert,
  Button,
  Drawer,
  Empty,
  Form,
  Popconfirm,
  Result,
  Segmented,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  Typography,
  type TableColumnsType,
} from 'antd';
import { useDeferredValue, useState } from 'react';

import type { DepartmentNode, GrantView } from '@enterprise-rag/api-client';

import type { GrantFormValues } from '../knowledgeBaseForms';
import { useKnowledgePermissions } from '../useKnowledgePermissions';

type Grant = GrantView['grant'];
type PrincipalType = GrantFormValues['principalType'];

interface KnowledgeBasePermissionsProps {
  readonly knowledgeBaseId: string;
}

interface PrincipalRow {
  readonly key: string;
  readonly principalType: Grant['principal_type'];
  readonly principalId: string;
  readonly name: string;
  readonly detail: string;
  readonly builtIn: boolean;
  readonly adminGrant?: Grant;
  readonly chatGrant?: Grant;
}

function principalTypeLabel(type: Grant['principal_type']) {
  const labels: Record<Grant['principal_type'], string> = {
    USER: '用户',
    ROLE: '角色',
    DEPARTMENT: '部门',
    GROUP: '部门 / 用户组',
    ADMIN_USER: '管理员账号',
    EMPLOYEE: '员工身份',
  };
  return labels[type];
}

function isEditablePrincipalType(
  type: Grant['principal_type'],
): type is PrincipalType {
  return type === 'USER' || type === 'ROLE' || type === 'DEPARTMENT';
}

/** Combine application-specific ACL grants into one row per principal. */
function buildPrincipalRows(
  grants: readonly GrantView[],
  rolesById: ReadonlyMap<
    string,
    { code: string; name: string; protected: boolean }
  >,
  usersById: ReadonlyMap<string, { display_name: string; username: string }>,
  departmentsById: ReadonlyMap<string, DepartmentNode>,
): PrincipalRow[] {
  const rows = new Map<string, PrincipalRow>();
  const superAdmin = [...rolesById.entries()].find(
    ([, role]) => role.code === 'SUPER_ADMIN',
  );

  if (superAdmin) {
    const [id, role] = superAdmin;
    rows.set(`ROLE:${id}`, {
      key: `ROLE:${id}`,
      principalType: 'ROLE',
      principalId: id,
      name: role.name,
      detail: role.code,
      builtIn: true,
    });
  }

  for (const item of grants) {
    const grant = item.grant;
    const key = `${grant.principal_type}:${grant.principal_id}`;
    const role =
      grant.principal_type === 'ROLE'
        ? rolesById.get(grant.principal_id)
        : undefined;
    const user =
      grant.principal_type === 'USER'
        ? usersById.get(grant.principal_id)
        : undefined;
    const department =
      grant.principal_type === 'DEPARTMENT'
        ? departmentsById.get(grant.principal_id)
        : undefined;
    const current = rows.get(key) ?? {
      key,
      principalType: grant.principal_type,
      principalId: grant.principal_id,
      name:
        role?.name ??
        user?.display_name ??
        department?.name ??
        principalTypeLabel(grant.principal_type),
      detail:
        role?.code ??
        user?.username ??
        (department
          ? `${department.member_count} 人 · 负责人 ${department.leader_names.join('、') || '未指定'}`
          : grant.principal_id),
      builtIn: false,
    };
    rows.set(key, {
      ...current,
      ...(item.application === 'admin' ? { adminGrant: grant } : {}),
      ...(item.application === 'chat' ? { chatGrant: grant } : {}),
    });
  }

  return [...rows.values()].sort((left, right) => {
    if (left.builtIn !== right.builtIn) return left.builtIn ? -1 : 1;
    return left.name.localeCompare(right.name, 'zh-CN');
  });
}

/** Manages per-KB Admin and Chat access in a principal-centered matrix. */
export function KnowledgeBasePermissions({
  knowledgeBaseId,
}: KnowledgeBasePermissionsProps) {
  const [userSearchInput, setUserSearchInput] = useState('');
  const userSearch = useDeferredValue(userSearchInput.trim());
  const {
    grants,
    roles,
    users,
    loadState,
    accessDenied,
    busy,
    canManageAcl,
    assignableRoles,
    assignableUsers,
    assignableDepartments,
    departments,
    refresh,
    submitGrant,
    revokeGrant,
  } = useKnowledgePermissions(knowledgeBaseId, userSearch);
  const [form] = Form.useForm<GrantFormValues>();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [target, setTarget] = useState<PrincipalRow>();
  const principalType = Form.useWatch('principalType', form) as
    PrincipalType | undefined;
  const adminPermission = Form.useWatch('adminPermission', form) as
    GrantFormValues['adminPermission'] | undefined;
  const chatEnabled = Form.useWatch('chatEnabled', form) as boolean | undefined;

  if (accessDenied)
    return (
      <Result
        status={accessDenied === 401 ? 'error' : '403'}
        title={accessDenied === 401 ? '登录已过期' : '暂无授权查看权限'}
        subTitle="请重新确认登录状态和知识库权限。"
      />
    );

  const rolesById = new Map(
    roles.map((item) => [
      item.role.id,
      {
        code: item.role.code,
        name: item.role.name,
        protected: item.role.protected,
      },
    ]),
  );
  const usersById = new Map(
    users.map((user) => [
      user.id,
      { display_name: user.display_name, username: user.username },
    ]),
  );
  const departmentsById = new Map(
    departments.map((department) => [department.id, department]),
  );
  const rows = buildPrincipalRows(
    grants,
    rolesById,
    usersById,
    departmentsById,
  );

  function openDrawer(principal?: PrincipalRow) {
    if (principal && !isEditablePrincipalType(principal.principalType)) return;
    const principalType: PrincipalType =
      principal && isEditablePrincipalType(principal.principalType)
        ? principal.principalType
        : 'DEPARTMENT';
    setTarget(principal);
    form.resetFields();
    form.setFieldsValue({
      principalType,
      ...(principal ? { principalId: principal.principalId } : {}),
      adminPermission: principal?.adminGrant?.permission ?? 'NONE',
      chatEnabled: principal ? Boolean(principal.chatGrant) : true,
    });
    setDrawerOpen(true);
  }

  function closeDrawer() {
    if (busy) return;
    setDrawerOpen(false);
    setTarget(undefined);
    form.resetFields();
  }

  async function saveGrant() {
    const values = await form.validateFields();
    const currentGrants: GrantView[] = [
      ...(target?.adminGrant
        ? [{ application: 'admin' as const, grant: target.adminGrant }]
        : []),
      ...(target?.chatGrant
        ? [{ application: 'chat' as const, grant: target.chatGrant }]
        : []),
    ];
    if (await submitGrant(values, currentGrants)) closeDrawer();
  }

  function revokeCell(grant: Grant | undefined) {
    if (!grant || !canManageAcl) return null;
    return (
      <Popconfirm
        title="撤销此项授权？"
        description="其他应用范围内的授权不受影响。"
        okText="撤销"
        cancelText="取消"
        okButtonProps={{ danger: true }}
        disabled={busy}
        onConfirm={() => revokeGrant(grant)}
      >
        <Button type="link" danger size="small" disabled={busy}>
          撤销
        </Button>
      </Popconfirm>
    );
  }

  const columns: TableColumnsType<PrincipalRow> = [
    {
      title: '授权对象',
      key: 'principal',
      render: (_value, row) => (
        <Space orientation="vertical" size={2}>
          <Space size="small">
            <Typography.Text strong={row.builtIn}>{row.name}</Typography.Text>
            {row.builtIn ? <Tag color="blue">内置</Tag> : null}
          </Space>
          <Typography.Text type="secondary" copyable={!row.builtIn}>
            {row.detail}
          </Typography.Text>
        </Space>
      ),
    },
    {
      title: '类型',
      dataIndex: 'principalType',
      width: 140,
      render: (_value, row) => principalTypeLabel(row.principalType),
    },
    {
      title: 'Admin 管理',
      key: 'admin',
      width: 220,
      render: (_value, row) => {
        if (row.builtIn)
          return (
            <Space size="small">
              <Tag color="orange">管理</Tag>
              <Typography.Text type="secondary">系统策略</Typography.Text>
            </Space>
          );
        if (!row.adminGrant)
          return <Typography.Text type="secondary">—</Typography.Text>;
        return (
          <Space size="small">
            <Tag
              color={
                row.adminGrant.permission === 'MANAGE' ? 'orange' : 'processing'
              }
            >
              {row.adminGrant.permission === 'MANAGE' ? '管理' : '读取'}
            </Tag>
            {revokeCell(row.adminGrant)}
          </Space>
        );
      },
    },
    {
      title: 'Chat 检索',
      key: 'chat',
      width: 220,
      render: (_value, row) =>
        row.chatGrant ? (
          <Space size="small">
            <Tag color="green">可检索</Tag>
            {revokeCell(row.chatGrant)}
          </Space>
        ) : (
          <Typography.Text type="secondary">—</Typography.Text>
        ),
    },
    {
      title: '操作',
      key: 'action',
      width: 120,
      render: (_value, row) =>
        canManageAcl &&
        !row.builtIn &&
        isEditablePrincipalType(row.principalType) ? (
          <Button type="link" disabled={busy} onClick={() => openDrawer(row)}>
            调整授权
          </Button>
        ) : null,
    },
  ];

  return (
    <Space orientation="vertical" size="middle" style={{ display: 'flex' }}>
      <Alert
        type="info"
        showIcon
        title="Admin 管理还需 Admin 入口与对应操作权限；Chat 检索还需有效 Chat 入口。"
        description="SUPER_ADMIN 由服务端固定获得全库 Admin 管理权限；Chat 检索仍需单独授权。部门 Chat 授权按当前有效成员关系生效，Admin 管理仅匹配部门负责人及副负责人。"
      />
      {canManageAcl ? (
        <Space style={{ display: 'flex', justifyContent: 'flex-end' }}>
          <Button type="primary" onClick={() => openDrawer()}>
            添加授权
          </Button>
        </Space>
      ) : null}
      <Table<PrincipalRow>
        rowKey="key"
        columns={columns}
        dataSource={rows}
        loading={loadState === 'loading'}
        pagination={false}
        locale={{
          emptyText: (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description={
                loadState === 'error'
                  ? '授权列表加载失败。'
                  : '暂无知识库授权。'
              }
            >
              {loadState === 'error' ? (
                <Button onClick={refresh}>重试</Button>
              ) : null}
            </Empty>
          ),
        }}
      />

      <Drawer
        title={target ? `为${target.name}添加授权` : '添加知识库授权'}
        open={drawerOpen}
        onClose={closeDrawer}
        size="min(520px, 100vw)"
        footer={
          <Space style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <Button onClick={closeDrawer} disabled={busy}>
              取消
            </Button>
            <Button
              type="primary"
              onClick={() => void saveGrant()}
              loading={busy}
              disabled={adminPermission === 'NONE' && !chatEnabled}
            >
              确认授权
            </Button>
          </Space>
        }
      >
        <Space orientation="vertical" size="middle" style={{ display: 'flex' }}>
          <Alert
            type="info"
            showIcon
            title="授权仅作用于当前知识库。Admin 入口/操作角色与 Chat 入口仍单独校验。"
          />
          <Form<GrantFormValues>
            form={form}
            layout="vertical"
            initialValues={{
              principalType: 'DEPARTMENT',
              adminPermission: 'NONE',
              chatEnabled: true,
            }}
            preserve={false}
          >
            <Form.Item
              label="授权对象类型"
              name="principalType"
              rules={[{ required: true }]}
            >
              <Segmented
                block
                disabled={target !== undefined}
                options={[
                  { label: '部门', value: 'DEPARTMENT' },
                  { label: '用户', value: 'USER' },
                  { label: '角色', value: 'ROLE' },
                ]}
                onChange={() => form.setFieldValue('principalId', undefined)}
              />
            </Form.Item>
            <Form.Item
              label={
                principalType === 'ROLE'
                  ? '角色'
                  : principalType === 'DEPARTMENT'
                    ? '部门'
                    : '用户'
              }
              name="principalId"
              rules={[{ required: true, message: '请选择授权对象。' }]}
              extra={
                principalType === 'DEPARTMENT'
                  ? '主路径：部门成员随当前组织关系获得检索权，移出部门后自动失效；不继承下级部门。'
                  : principalType === 'ROLE'
                    ? '适合同岗共享授权，不随成员部门变化。'
                    : '适用于跨部门个人或临时协作授权。'
              }
            >
              <Select
                aria-label={
                  principalType === 'ROLE'
                    ? '授权角色'
                    : principalType === 'DEPARTMENT'
                      ? '授权部门'
                      : '授权用户'
                }
                disabled={target !== undefined || loadState !== 'ready'}
                loading={loadState === 'loading'}
                showSearch={
                  principalType === 'USER'
                    ? { filterOption: false, onSearch: setUserSearchInput }
                    : { optionFilterProp: 'label' }
                }
                placeholder={
                  principalType === 'ROLE'
                    ? '选择角色'
                    : principalType === 'DEPARTMENT'
                      ? '选择有效部门'
                      : '搜索有效用户'
                }
                options={
                  principalType === 'ROLE'
                    ? assignableRoles.map(({ role }) => ({
                        value: role.id,
                        label: `${role.name}（${role.code}）`,
                      }))
                    : principalType === 'DEPARTMENT'
                      ? assignableDepartments.map((department) => ({
                          value: department.id,
                          label: `${department.name}（${department.member_count} 人）`,
                        }))
                      : assignableUsers.map((user) => ({
                          value: user.id,
                          label: `${user.display_name}（${user.username}）`,
                        }))
                }
              />
            </Form.Item>
            <Typography.Text strong>授予能力</Typography.Text>
            <Form.Item label="Admin 管理" name="adminPermission">
              <Select
                options={[
                  { label: '不授权', value: 'NONE' },
                  { label: '读取', value: 'READ' },
                  { label: '管理（含读取）', value: 'MANAGE' },
                ]}
              />
            </Form.Item>
            {principalType === 'DEPARTMENT' && adminPermission === 'MANAGE' ? (
              <Typography.Text type="secondary">
                管理权限只对该部门负责人及副负责人生效。
              </Typography.Text>
            ) : null}
            <Form.Item
              label="Chat 检索"
              name="chatEnabled"
              valuePropName="checked"
              extra={
                principalType === 'DEPARTMENT'
                  ? '开启后，该部门当前有效成员可检索此知识库。'
                  : '开启后，该对象可检索此知识库。'
              }
            >
              <Switch checkedChildren="可检索" unCheckedChildren="未授权" />
            </Form.Item>
          </Form>
        </Space>
      </Drawer>
    </Space>
  );
}
