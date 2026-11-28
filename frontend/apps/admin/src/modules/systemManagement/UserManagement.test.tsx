import '@testing-library/jest-dom/vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';

import { UserManagement } from './UserManagement';

it('shows the account and access boundaries without implying user APIs are connected', () => {
  render(<UserManagement />);

  expect(screen.getByText('用户目录接口尚未接入')).toBeVisible();
  expect(screen.getByRole('columnheader', { name: 'Chat 入口' })).toBeVisible();
  expect(
    screen.getByRole('columnheader', { name: 'Admin 入口' }),
  ).toBeVisible();
  expect(screen.getByRole('columnheader', { name: '后台角色' })).toBeVisible();
  expect(screen.getByRole('columnheader', { name: '账号状态' })).toBeVisible();
  expect(screen.getByRole('columnheader', { name: '创建时间' })).toBeVisible();
  expect(screen.getByRole('columnheader', { name: '性别' })).toBeVisible();
  expect(screen.getByText('用户目录服务接入后将在此展示')).toBeVisible();

  fireEvent.click(screen.getByRole('button', { name: '新建用户' }));

  expect(screen.getByText('默认开通 Chat 入口')).toBeVisible();
  expect(screen.getByText('初始密码由系统生成')).toBeVisible();
  expect(screen.getByLabelText('登录名')).toBeEnabled();
  expect(screen.getByLabelText('显示名称')).toBeEnabled();
  expect(screen.getByRole('combobox', { name: '性别（选填）' })).toBeEnabled();
  expect(screen.getByLabelText('所属部门')).toBeDisabled();
  expect(screen.queryByLabelText('Admin 入口')).not.toBeInTheDocument();
  expect(screen.queryByLabelText('后台角色')).not.toBeInTheDocument();
  expect(screen.getByTestId('user-create-fields')).toHaveStyle({
    gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
  });
});
