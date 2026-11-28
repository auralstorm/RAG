import {
  ApartmentOutlined,
  PlusOutlined,
  ReloadOutlined,
  SearchOutlined,
} from '@ant-design/icons';
import { PageContainer } from '@ant-design/pro-components/layout';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Alert,
  App as AntdApp,
  Button,
  Drawer,
  Empty,
  Form,
  Input,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  Typography,
  type TableColumnsType,
} from 'antd';
import { useMemo, useState } from 'react';

import { businessClient } from '@admin/api/businessClient';
import { useSessionState } from '@admin/app/session';
import type {
  DepartmentNode,
  UserDirectoryEntry,
} from '@enterprise-rag/api-client';

type DepartmentFormValues = {
  name: string;
  parentId?: string;
  leaders: string[];
  deputyLeaders: string[];
  status: boolean;
  description: string;
};

function flatten(items: readonly DepartmentNode[]): DepartmentNode[] {
  return items.flatMap((item) => [item, ...flatten(item.children)]);
}

function filterTree(
  items: readonly DepartmentNode[],
  search: string,
  status?: DepartmentNode['status'],
): DepartmentNode[] {
  return items.flatMap((item) => {
    const children = filterTree(item.children, search, status);
    const matches =
      (!search ||
        item.name.toLocaleLowerCase().includes(search.toLocaleLowerCase())) &&
      (!status || item.status === status);
    return matches || children.length ? [{ ...item, children }] : [];
  });
}

export function DepartmentManagement() {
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
  const canManage = permissions.includes('employee.manage');
  const [searchInput, setSearchInput] = useState('');
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState<DepartmentNode['status'] | undefined>();
  const [editor, setEditor] = useState<DepartmentNode | 'create' | null>(null);
  const [form] = Form.useForm<DepartmentFormValues>();
  const departments = useQuery({
    queryKey: ['directory', 'departments'],
    queryFn: ({ signal }) => businessClient.directory.departments(signal),
  });
  const users = useQuery({
    queryKey: ['directory', 'active-users-for-departments'],
    queryFn: ({ signal }) =>
      businessClient.directory.users(
        { page: 1, page_size: 100, status: 'ACTIVE' },
        signal,
      ),
  });
  const mutation = useMutation({
    mutationFn: (values: DepartmentFormValues) => {
      const target = editor;
      if (!policyVersion || !target)
        throw new Error('当前会话缺少策略版本或编辑目标');
      const payload = {
        expected_policy_version: policyVersion,
        confirm: true as const,
        name: values.name.trim(),
        parent_id: values.parentId ?? null,
        description: values.description ?? '',
        status: values.status ? ('ACTIVE' as const) : ('DISABLED' as const),
        leader_ids: values.leaders ?? [],
        deputy_ids: values.deputyLeaders ?? [],
      };
      return target === 'create'
        ? businessClient.directory.createDepartment(payload)
        : businessClient.directory.updateDepartment(target.id, payload);
    },
    onSuccess: async () => {
      setEditor(null);
      await queryClient.invalidateQueries({
        queryKey: ['directory', 'departments'],
      });
      await queryClient.invalidateQueries({ queryKey: ['directory', 'users'] });
      message.success(editor === 'create' ? '部门创建成功' : '部门资料已更新');
    },
    onError: () =>
      message.error('保存部门失败，请检查上级关系、负责人状态和权限'),
  });

  const allDepartments = useMemo(
    () => flatten(departments.data?.items ?? []),
    [departments.data],
  );
  const departmentOptions = allDepartments
    .filter(
      (item) =>
        item.status === 'ACTIVE' &&
        (editor === 'create' || item.id !== editor?.id),
    )
    .map((item) => ({ label: item.name, value: item.id }));
  const userOptions = (users.data?.items ?? []).map(
    (user: UserDirectoryEntry) => ({
      label: `${user.display_name} (${user.username})`,
      value: user.id,
    }),
  );
  const rows = useMemo(
    () => filterTree(departments.data?.items ?? [], search, status),
    [departments.data, search, status],
  );
  const parentNames = useMemo(
    () => new Map(allDepartments.map((item) => [item.id, item.name])),
    [allDepartments],
  );
  const columns: TableColumnsType<DepartmentNode> = [
    {
      title: '部门名称',
      dataIndex: 'name',
      width: 220,
      render: (name: string) => (
        <Space>
          <ApartmentOutlined aria-hidden="true" />
          <Typography.Text strong>{name}</Typography.Text>
        </Space>
      ),
    },
    {
      title: '上级部门',
      dataIndex: 'parent_id',
      width: 180,
      render: (id: string | null) =>
        id ? (
          (parentNames.get(id) ?? '-')
        ) : (
          <Typography.Text type="secondary">-</Typography.Text>
        ),
    },
    {
      title: '部门负责人',
      dataIndex: 'leader_names',
      width: 240,
      render: (names: DepartmentNode['leader_names']) =>
        names.length ? (
          names.join('、')
        ) : (
          <Typography.Text type="secondary">未指定</Typography.Text>
        ),
    },
    {
      title: '副负责人',
      dataIndex: 'deputy_names',
      width: 220,
      render: (names: DepartmentNode['deputy_names']) =>
        names.length ? (
          names.join('、')
        ) : (
          <Typography.Text type="secondary">未指定</Typography.Text>
        ),
    },
    { title: '成员数', dataIndex: 'member_count', width: 100, align: 'right' },
    {
      title: '状态',
      dataIndex: 'status',
      width: 100,
      render: (value: DepartmentNode['status']) =>
        value === 'ACTIVE' ? <Tag color="success">启用</Tag> : <Tag>停用</Tag>,
    },
    {
      title: '操作',
      key: 'actions',
      width: 100,
      render: (_, department) => (
        <Button
          type="link"
          disabled={!canManage}
          onClick={() => {
            form.resetFields();
            form.setFieldsValue({
              name: department.name,
              ...(department.parent_id
                ? { parentId: department.parent_id }
                : {}),
              leaders: [...department.leader_ids],
              deputyLeaders: [...department.deputy_ids],
              status: department.status === 'ACTIVE',
              description: department.description,
            });
            setEditor(department);
          }}
        >
          编辑
        </Button>
      ),
    },
  ];

  function openCreate() {
    form.resetFields();
    form.setFieldsValue({
      status: true,
      leaders: [],
      deputyLeaders: [],
      description: '',
    });
    setEditor('create');
  }

  function submit(values: DepartmentFormValues) {
    void mutation.mutateAsync(values);
  }

  return (
    <PageContainer
      title="部门管理"
      content="维护部门层级、成员归属和部门负责人。"
    >
      {departments.isError && (
        <Alert
          showIcon
          type="error"
          title="部门列表加载失败"
          description="请确认具有部门读取权限，或检查后端服务状态。"
          style={{ marginBottom: 16 }}
        />
      )}
      {users.isError && (
        <Alert
          showIcon
          type="warning"
          title="负责人候选列表加载失败"
          description="负责人和副负责人需要从有效员工中选择，请检查用户读取权限。"
          style={{ marginBottom: 16 }}
        />
      )}
      <Space wrap style={{ marginBottom: 16 }}>
        <Input
          aria-label="搜索部门"
          placeholder="搜索部门名称"
          prefix={<SearchOutlined aria-hidden="true" />}
          value={searchInput}
          style={{ width: 280 }}
          onChange={(event) => setSearchInput(event.target.value)}
          onPressEnter={() => setSearch(searchInput.trim())}
        />
        <Select
          aria-label="部门状态"
          placeholder="全部状态"
          allowClear
          value={status}
          style={{ width: 140 }}
          options={[
            { label: '启用', value: 'ACTIVE' },
            { label: '停用', value: 'DISABLED' },
          ]}
          onChange={(value) => setStatus(value)}
        />
        <Button
          icon={<SearchOutlined aria-hidden="true" />}
          onClick={() => setSearch(searchInput.trim())}
        >
          查询
        </Button>
        <Button
          icon={<ReloadOutlined aria-hidden="true" />}
          loading={departments.isFetching}
          onClick={() => void departments.refetch()}
        >
          刷新
        </Button>
        <Button
          type="primary"
          icon={<PlusOutlined aria-hidden="true" />}
          disabled={!canManage}
          onClick={openCreate}
        >
          新建部门
        </Button>
      </Space>
      <Table<DepartmentNode>
        rowKey="id"
        columns={columns}
        dataSource={rows}
        loading={departments.isPending}
        expandable={{ childrenColumnName: 'children', indentSize: 24 }}
        pagination={false}
        locale={{
          emptyText: (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description={
                departments.isError ? '无法读取部门数据' : '暂无部门'
              }
            />
          ),
        }}
        scroll={{ x: 1160 }}
      />
      <Drawer
        title={editor === 'create' ? '新建部门' : '编辑部门'}
        open={editor !== null}
        onClose={() => !mutation.isPending && setEditor(null)}
        destroyOnHidden
        size={620}
        footer={
          <Space style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <Button
              onClick={() => setEditor(null)}
              disabled={mutation.isPending}
            >
              取消
            </Button>
            <Button
              type="primary"
              loading={mutation.isPending}
              disabled={!canManage || users.isError}
              onClick={() => void form.submit()}
            >
              保存
            </Button>
          </Space>
        }
      >
        <Form<DepartmentFormValues>
          form={form}
          layout="vertical"
          initialValues={{ status: true, leaders: [], deputyLeaders: [] }}
          onFinish={submit}
        >
          <div
            data-testid="department-create-fields"
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
              columnGap: 16,
            }}
          >
            <Form.Item
              label="部门名称"
              name="name"
              rules={[
                { required: true, whitespace: true, message: '请输入部门名称' },
              ]}
            >
              <Input maxLength={128} placeholder="例如：人力资源部" />
            </Form.Item>
            <Form.Item label="上级部门" name="parentId">
              <Select
                allowClear
                placeholder="无上级部门"
                options={departmentOptions}
              />
            </Form.Item>
            <Form.Item
              label="部门负责人"
              name="leaders"
              extra="可指定多位负责人；同一用户也可以负责多个部门。"
            >
              <Select
                mode="multiple"
                loading={users.isPending}
                placeholder="选择有效用户"
                options={userOptions}
              />
            </Form.Item>
            <Form.Item
              label="部门副负责人"
              name="deputyLeaders"
              extra="副负责人职责限定在当前部门。"
            >
              <Select
                mode="multiple"
                loading={users.isPending}
                placeholder="选择有效用户"
                options={userOptions}
              />
            </Form.Item>
            <Form.Item label="状态" name="status" valuePropName="checked">
              <Switch checkedChildren="启用" unCheckedChildren="停用" />
            </Form.Item>
            <Form.Item
              label="备注"
              name="description"
              style={{ gridColumn: '1 / -1' }}
            >
              <Input.TextArea
                maxLength={500}
                showCount
                autoSize={{ minRows: 3, maxRows: 6 }}
                placeholder="可填写部门职责说明"
              />
            </Form.Item>
          </div>
        </Form>
      </Drawer>
    </PageContainer>
  );
}
