import '@testing-library/jest-dom/vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';

import { DepartmentManagement } from './DepartmentManagement';

it('shows the department directory fields without implying data is connected', async () => {
  render(<DepartmentManagement />);

  expect(screen.getByText('部门目录接口尚未接入')).toBeVisible();
  expect(
    screen.getByRole('columnheader', { name: '部门负责人' }),
  ).toBeVisible();
  expect(screen.getByRole('columnheader', { name: '成员数' })).toBeVisible();
  expect(screen.getByText('部门数据服务接入后将在此展示')).toBeVisible();
  expect(
    screen.queryByRole('columnheader', { name: '部门编码' }),
  ).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '新建部门' }));
  expect(screen.getByText('暂不可保存')).toBeVisible();
  expect(screen.getByLabelText('部门名称')).toBeEnabled();
  expect(screen.queryByLabelText('部门编码')).not.toBeInTheDocument();
  expect(screen.getByLabelText('部门负责人')).toBeDisabled();
  expect(screen.getByTestId('department-create-fields')).toHaveStyle({
    gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
  });
});
