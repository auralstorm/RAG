import {
  PlusOutlined,
  ReloadOutlined,
  SearchOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { PageContainer } from '@ant-design/pro-components/layout';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Alert,
  App as AntdApp,
  Button,
  Checkbox,
  Drawer,
  Empty,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  type TableColumnsType,
} from 'antd';
import dayjs from 'dayjs';
import { useState } from 'react';

import { businessClient } from '@admin/api/businessClient';
import { useSessionState } from '@admin/app/session';
import type {
  CreatedDirectoryUser,
  UserDirectoryEntry,
  UserStatus,
} from '@enterprise-rag/api-client';

type UserFormValues = {
  username: string;
  displayName: string;
  gender?: UserDirectoryEntry['gender'];
  status: UserStatus;
  departmentIds: string[];
};

type AccessFormValues = { applications: ('chat' | 'admin')[] };
type RoleFormValues = { roleIds: string[] };

function statusLabel(status: UserStatus) {
  const labels: Record<UserStatus, string> = {
    ACTIVE: '正常',
    DISABLED: '已停用',
    LOCKED: '已锁定',
    PENDING_DEPARTURE: '待离职',
    DEPARTED: '已离职',
  };
  return labels[status];
}

export function UserManagement() {
  const session = useSessionState();
  const queryClient = useQueryClient();
  const { message } = AntdApp.useApp();
  const policyVersion =
    session.status === 'authenticated'
      ? session.authorization.policyVersion
      : undefined;
  const permissions =
    session.status === 'authenticated'
      ? session.authorization.permissionCodes
      : [];
  const canManageUsers = permissions.includes('user.manage');
  const canManageRoles = permissions.includes('role.manage');
  const [searchInput, setSearchInput] = useState('');
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState<UserStatus | undefined>();
  const [page, setPage] = useState(1);
  const [editor, setEditor] = useState<UserDirectoryEntry | 'create' | null>(
    null,
  );
  const [accessTarget, setAccessTarget] = useState<UserDirectoryEntry | null>(
    null,
  );
  const [created, setCreated] = useState<CreatedDirectoryUser | null>(null);
  const [form] = Form.useForm<UserFormValues>();
  const [accessForm] = Form.useForm<AccessFormValues>();
  const [roleForm] = Form.useForm<RoleFormValues>();

  const users = useQuery({
    queryKey: ['directory', 'users', { page, search, status }],
    queryFn: ({ signal }) =>
      businessClient.directory.users(
        {
          page,
          page_size: 20,
          ...(search ? { search } : {}),
          ...(status ? { status } : {}),
        },
        signal,
      ),
  });
  const departments = useQuery({
    queryKey: ['directory', 'departments', 'options'],
    queryFn: ({ signal }) => businessClient.directory.departments(signal),
  });
  const roles = useQuery({
    queryKey: ['directory', 'roles'],
    queryFn: ({ signal }) => businessClient.roles.list(signal),
    enabled: canManageRoles,
  });

  const createMutation = useMutation({
    mutationFn: (values: UserFormValues) => {
      if (!policyVersion) throw new Error('当前会话缺少策略版本');
      return businessClient.directory.createUser({
        expected_policy_version: policyVersion,
        confirm: true,
        username: values.username.trim(),
        display_name: values.displayName.trim(),
        gender: values.gender ?? null,
        status: values.status,
        department_ids: values.departmentIds ?? [],
      });
    },
    onSuccess: async (result) => {
      setEditor(null);
      setCreated(result);
      await queryClient.invalidateQueries({ queryKey: ['directory', 'users'] });
      message.success('用户创建成功');
    },
    onError: () =>
      message.error('创建用户失败，请检查权限、策略版本或字段冲突'),
  });
  const updateMutation = useMutation({
    mutationFn: ({
      user,
      values,
    }: {
      user: UserDirectoryEntry;
      values: UserFormValues;
    }) => {
      if (!policyVersion) throw new Error('当前会话缺少策略版本');
      return businessClient.directory.updateUser(user.id, {
        expected_policy_version: policyVersion,
        confirm: true,
        display_name: values.displayName.trim(),
        gender: values.gender ?? null,
        status: values.status,
        department_ids: values.departmentIds ?? [],
      });
    },
    onSuccess: async () => {
      setEditor(null);
      await queryClient.invalidateQueries({ queryKey: ['directory', 'users'] });
      await queryClient.invalidateQueries({
        queryKey: ['directory', 'departments'],
      });
      message.success('用户资料已更新');
    },
    onError: () =>
      message.error('更新用户失败，请检查权限、策略版本或字段冲突'),
  });
  const accessMutation = useMutation({
    mutationFn: (values: AccessFormValues) => {
      if (!policyVersion || !accessTarget)
        throw new Error('缺少授权目标或策略版本');
      return businessClient.directory.updateApplications(accessTarget.id, {
        expected_policy_version: policyVersion,
        confirm: true,
        applications: values.applications,
      });
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['directory', 'users'] });
      message.success('应用入口授权已更新');
    },
    onError: () =>
      message.error('应用入口授权失败，最后一个超级管理员不能被锁出 Admin'),
  });
  const rolesMutation = useMutation({
    mutationFn: (values: RoleFormValues) => {
      if (!policyVersion || !accessTarget)
        throw new Error('缺少授权目标或策略版本');
      return businessClient.directory.assignRoles(accessTarget.id, {
        expected_policy_version: policyVersion,
        confirm: true,
        role_ids: values.roleIds,
      });
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['directory', 'users'] });
      message.success('后台角色已更新');
    },
    onError: () => message.error('后台角色分配失败，请检查角色管理权限'),
  });

  function openCreate() {
    form.resetFields();
    form.setFieldsValue({ status: 'ACTIVE', departmentIds: [] });
    setEditor('create');
  }

  function openEdit(user: UserDirectoryEntry) {
    form.resetFields();
    form.setFieldsValue({
      displayName: user.display_name,
      ...(user.gender ? { gender: user.gender } : {}),
      status: user.status,
      departmentIds: user.departments.map((item) => item.id),
    });
    setEditor(user);
  }

  function openAccess(user: UserDirectoryEntry) {
    accessForm.setFieldsValue({ applications: [...user.applications] });
    roleForm.setFieldsValue({ roleIds: [...user.role_ids] });
    setAccessTarget(user);
  }

  async function submitUser(values: UserFormValues) {
    if (editor === 'create') await createMutation.mutateAsync(values);
    else if (editor) await updateMutation.mutateAsync({ user: editor, values });
  }

  const columns: TableColumnsType<UserDirectoryEntry> = [
    {
      title: '用户',
      dataIndex: 'display_name',
      width: 200,
      render: (name: string, user) => (
        <div>
          <Typography.Text strong style={{ display: 'block' }}>
            {name}
          </Typography.Text>
          <Typography.Text type="secondary">{user.username}</Typography.Text>
        </div>
      ),
    },
    {
      title: '性别',
      dataIndex: 'gender',
      width: 100,
      render: (gender: UserDirectoryEntry['gender']) =>
        gender === 'male' ? (
          '男'
        ) : gender === 'female' ? (
          '女'
        ) : gender === 'undisclosed' ? (
          '不便透露'
        ) : (
          <Typography.Text type="secondary">未填写</Typography.Text>
        ),
    },
    {
      title: '所属部门',
      dataIndex: 'departments',
      width: 220,
      render: (items: UserDirectoryEntry['departments']) =>
        items.length ? (
          <Space size={[0, 4]} wrap>
            {items.map((item) => (
              <Tag key={item.id}>{item.name}</Tag>
            ))}
          </Space>
        ) : (
          <Typography.Text type="secondary">未加入部门</Typography.Text>
        ),
    },
    {
      title: 'Chat 入口',
      width: 120,
      render: (_, user) =>
        user.applications.includes('chat') ? (
          <Tag color="success">已开通</Tag>
        ) : (
          <Tag>未开通</Tag>
        ),
    },
    {
      title: 'Admin 入口',
      width: 130,
      render: (_, user) =>
        user.applications.includes('admin') ? (
          <Tag color="processing">已授权</Tag>
        ) : (
          <Tag>未授权</Tag>
        ),
    },
    {
      title: '后台角色',
      dataIndex: 'role_names',
      width: 200,
      render: (items: UserDirectoryEntry['role_names']) =>
        items.length ? (
          items.join('、')
        ) : (
          <Typography.Text type="secondary">无</Typography.Text>
        ),
    },
    {
      title: '账号状态',
      dataIndex: 'status',
      width: 110,
      render: (value: UserStatus) =>
        value === 'ACTIVE' ? (
          <Tag color="success">正常</Tag>
        ) : (
          <Tag>{statusLabel(value)}</Tag>
        ),
    },
    {
      title: '创建时间',
      dataIndex: 'created_at',
      width: 180,
      render: (value: string) => dayjs(value).format('YYYY-MM-DD HH:mm'),
    },
    {
      title: '操作',
      key: 'actions',
      width: 160,
      render: (_, user) => (
        <Space size={0}>
          <Button
            type="link"
            disabled={!canManageUsers}
            onClick={() => openEdit(user)}
          >
            编辑
          </Button>
          <Button
            type="link"
            disabled={!canManageUsers && !canManageRoles}
            onClick={() => openAccess(user)}
          >
            授权
          </Button>
        </Space>
      ),
    },
  ];

  const editorOpen = editor !== null;
  const busy = createMutation.isPending || updateMutation.isPending;
  const departmentOptions = (departments.data?.items ?? []).flatMap(
    function flatten(node): { label: string; value: string }[] {
      return [
        { label: node.name, value: node.id },
        ...node.children.flatMap(flatten),
      ];
    },
  );

  return (
    <PageContainer
      title="用户管理"
      content="管理平台账号、部门成员关系和账号状态。"
    >
      {users.isError && (
        <Alert
          showIcon
          type="error"
          title="用户列表加载失败"
          description="请确认具有用户读取权限，或检查后端服务状态。"
          style={{ marginBottom: 16 }}
        />
      )}
      {departments.isError && (
        <Alert
          showIcon
          type="warning"
          title="部门选项暂不可用"
          description="用户列表可继续查看；编辑部门归属和新建用户需要部门读取权限。"
          style={{ marginBottom: 16 }}
        />
      )}
      <Space wrap style={{ marginBottom: 16 }}>
        <Input
          aria-label="搜索用户"
          placeholder="搜索姓名或登录名"
          prefix={<SearchOutlined aria-hidden="true" />}
          value={searchInput}
          style={{ width: 280 }}
          onChange={(event) => setSearchInput(event.target.value)}
          onPressEnter={() => {
            setPage(1);
            setSearch(searchInput.trim());
          }}
        />
        <Select
          aria-label="账号状态筛选"
          placeholder="全部状态"
          allowClear
          value={status}
          style={{ width: 150 }}
          options={(
            [
              'ACTIVE',
              'DISABLED',
              'LOCKED',
              'PENDING_DEPARTURE',
              'DEPARTED',
            ] as const
          ).map((value) => ({ label: statusLabel(value), value }))}
          onChange={(value: UserStatus | undefined) => {
            setPage(1);
            setStatus(value);
          }}
        />
        <Button
          icon={<SearchOutlined aria-hidden="true" />}
          onClick={() => {
            setPage(1);
            setSearch(searchInput.trim());
          }}
        >
          查询
        </Button>
        <Button
          icon={<ReloadOutlined aria-hidden="true" />}
          loading={users.isFetching}
          onClick={() => void users.refetch()}
        >
          刷新
        </Button>
        <Button
          type="primary"
          icon={<PlusOutlined aria-hidden="true" />}
          disabled={!canManageUsers}
          onClick={openCreate}
        >
          新建用户
        </Button>
      </Space>
      <Table<UserDirectoryEntry>
        rowKey="id"
        columns={columns}
        dataSource={[...(users.data?.items ?? [])]}
        loading={users.isPending}
        locale={{
          emptyText: (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description={users.isError ? '无法读取用户数据' : '暂无用户'}
            />
          ),
        }}
        pagination={{
          current: page,
          pageSize: 20,
          total: users.data?.total ?? 0,
          showSizeChanger: false,
          onChange: setPage,
        }}
        scroll={{ x: 1400 }}
      />
      <Drawer
        title={editor === 'create' ? '新建用户' : '编辑用户'}
        open={editorOpen}
        onClose={() => !busy && setEditor(null)}
        destroyOnHidden
        size={620}
        footer={
          <Space style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <Button onClick={() => setEditor(null)} disabled={busy}>
              取消
            </Button>
            <Button
              type="primary"
              loading={busy}
              disabled={!canManageUsers || departments.isError}
              onClick={() => void form.submit()}
            >
              {editor === 'create' ? '创建用户' : '保存'}
            </Button>
          </Space>
        }
      >
        <Alert
          showIcon
          type="info"
          title="新员工默认开通 Chat"
          description="Admin 入口授权与后台角色独立配置；部门负责人职责在部门管理中设置。"
          style={{ marginBottom: 20 }}
        />
        <Form<UserFormValues>
          form={form}
          layout="vertical"
          initialValues={{ status: 'ACTIVE', departmentIds: [] }}
          onFinish={(values) => void submitUser(values)}
        >
          <div
            data-testid="user-create-fields"
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
              columnGap: 16,
            }}
          >
            {editor === 'create' && (
              <Form.Item
                label="登录名"
                name="username"
                rules={[
                  { required: true, whitespace: true, message: '请输入登录名' },
                ]}
                extra="登录名创建后保持稳定。"
              >
                <Input
                  autoComplete="off"
                  maxLength={128}
                  prefix={<UserOutlined aria-hidden="true" />}
                  placeholder="输入平台登录名"
                />
              </Form.Item>
            )}
            <Form.Item
              label="显示名称"
              name="displayName"
              rules={[
                { required: true, whitespace: true, message: '请输入显示名称' },
              ]}
            >
              <Input maxLength={128} placeholder="输入员工姓名" />
            </Form.Item>
            <Form.Item label="性别（选填）" name="gender">
              <Select
                allowClear
                placeholder="请选择"
                options={[
                  { label: '男', value: 'male' },
                  { label: '女', value: 'female' },
                  { label: '不便透露', value: 'undisclosed' },
                ]}
              />
            </Form.Item>
            <Form.Item label="账号状态" name="status">
              <Select
                options={(
                  [
                    'ACTIVE',
                    'DISABLED',
                    'LOCKED',
                    'PENDING_DEPARTURE',
                    'DEPARTED',
                  ] as const
                ).map((value) => ({ label: statusLabel(value), value }))}
              />
            </Form.Item>
            <Form.Item
              label="所属部门"
              name="departmentIds"
              extra="用户可加入多个部门；负责人与副负责人在部门管理中配置。"
              style={{ gridColumn: '1 / -1' }}
            >
              <Select
                mode="multiple"
                loading={departments.isPending}
                placeholder="选择所属部门"
                options={departmentOptions}
              />
            </Form.Item>
          </div>
        </Form>
      </Drawer>
      <Drawer
        title={accessTarget ? `授权：${accessTarget.display_name}` : '用户授权'}
        open={accessTarget !== null}
        onClose={() => setAccessTarget(null)}
        destroyOnHidden
        size={560}
      >
        <Typography.Title level={5}>应用入口</Typography.Title>
        <Typography.Paragraph type="secondary">
          只有获得 Admin 入口的账号可以建立后台会话；后台角色另行控制具体操作。
        </Typography.Paragraph>
        <Form<AccessFormValues>
          form={accessForm}
          layout="vertical"
          onFinish={(values) => accessMutation.mutate(values)}
        >
          <Form.Item label="允许登录的应用" name="applications">
            <Checkbox.Group
              options={[
                { label: 'Chat', value: 'chat' },
                { label: 'Admin', value: 'admin' },
              ]}
            />
          </Form.Item>
          <Button
            type="primary"
            loading={accessMutation.isPending}
            disabled={!canManageUsers}
            onClick={() => void accessForm.submit()}
          >
            保存应用入口
          </Button>
        </Form>
        <Typography.Title level={5} style={{ marginTop: 32 }}>
          后台角色
        </Typography.Title>
        <Typography.Paragraph type="secondary">
          角色只控制 Admin 内操作权限，不会授予应用入口。
        </Typography.Paragraph>
        <Form<RoleFormValues>
          form={roleForm}
          layout="vertical"
          onFinish={(values) => rolesMutation.mutate(values)}
        >
          <Form.Item label="分配角色" name="roleIds">
            <Select
              mode="multiple"
              loading={roles.isPending}
              options={(roles.data ?? []).map((item) => ({
                label: item.role.name,
                value: item.role.id,
              }))}
            />
          </Form.Item>
          <Button
            type="primary"
            loading={rolesMutation.isPending}
            disabled={!canManageRoles}
            onClick={() => void roleForm.submit()}
          >
            保存后台角色
          </Button>
        </Form>
      </Drawer>
      <Modal
        title="用户已创建"
        open={created !== null}
        onCancel={() => setCreated(null)}
        footer={
          <Button type="primary" onClick={() => setCreated(null)}>
            完成
          </Button>
        }
        destroyOnHidden
      >
        {created && (
          <>
            <Alert
              showIcon
              type="warning"
              title="初始密码仅展示本次"
              description="请通过安全渠道交给用户。关闭后无法再次查看。"
            />
            <Typography.Paragraph style={{ marginTop: 16 }}>
              登录名：{created.user.username}
            </Typography.Paragraph>
            <Input
              aria-label="初始密码"
              value={created.initial_password}
              readOnly
              onClick={(event) => event.currentTarget.select()}
            />
          </>
        )}
      </Modal>
    </PageContainer>
  );
}
