import { describe, expect, it } from 'vitest';

import { resolveIcon } from './iconMap';
import { buildMenuData } from './menuData';
import type { AppRouteMeta } from './meta';

const routes: AppRouteMeta[] = [
  { path: '/dashboard', name: '仪表盘', access: 'dashboard.read' },
  {
    path: '/model-gateway',
    name: '模型网关',
    routes: [
      {
        path: '/model-gateway/providers',
        name: '模型供应商',
        access: 'provider.read',
      },
      {
        path: '/model-gateway/models',
        name: '模型管理',
        access: 'model.read',
      },
    ],
  },
  {
    path: '/system-management',
    name: '系统管理',
    icon: 'setting',
    routes: [
      { path: '/system-management/users', name: '用户管理', access: 'user.read' },
      { path: '/system-management/roles', name: '角色管理', access: 'role.read' },
      {
        path: '/system-management/departments',
        name: '部门管理',
        access: 'employee.read',
      },
      { path: '/system-management/menus', name: '菜单管理', access: 'role.read' },
    ],
  },
  {
    path: '/knowledge-bases/:knowledgeBaseId',
    access: 'kb.read',
    hideInMenu: true,
  },
  {
    path: '/knowledge-bases',
    name: '知识库',
    icon: 'read',
    access: 'kb.read',
  },
];

describe('buildMenuData', () => {
  it('keeps only routes allowed by the current permission snapshot', () => {
    expect(buildMenuData(routes, { 'dashboard.read': true })).toEqual([
      { path: '/dashboard', name: '仪表盘', icon: undefined },
    ]);
    expect(
      buildMenuData(routes, {
        'dashboard.read': true,
        'provider.read': true,
        'model.read': true,
        'kb.read': true,
        'user.read': true,
        'role.read': true,
        'employee.read': true,
      }),
    ).toEqual([
      { path: '/dashboard', name: '仪表盘', icon: undefined },
      {
        path: '/model-gateway',
        name: '模型网关',
        icon: undefined,
        children: [
          {
            path: '/model-gateway/providers',
            name: '模型供应商',
            icon: undefined,
          },
          {
            path: '/model-gateway/models',
            name: '模型管理',
            icon: undefined,
          },
        ],
      },
      {
        path: '/system-management',
        name: '系统管理',
        icon: resolveIcon('setting'),
        children: [
          { path: '/system-management/users', name: '用户管理', icon: undefined },
          { path: '/system-management/roles', name: '角色管理', icon: undefined },
          { path: '/system-management/departments', name: '部门管理', icon: undefined },
          { path: '/system-management/menus', name: '菜单管理', icon: undefined },
        ],
      },
      {
        path: '/knowledge-bases',
        name: '知识库',
        icon: resolveIcon('read'),
      },
    ]);
  });

  it('hides the system management group when none of its children are allowed', () => {
    expect(buildMenuData(routes, { 'dashboard.read': true })).toEqual([
      { path: '/dashboard', name: '仪表盘', icon: undefined },
    ]);
  });

  it('keeps only system management pages allowed by the current permission snapshot', () => {
    expect(
      buildMenuData(routes, {
        'user.read': true,
        'employee.read': true,
      }).find((item) => item.path === '/system-management'),
    ).toEqual({
      path: '/system-management',
      name: '系统管理',
      icon: resolveIcon('setting'),
      children: [
        { path: '/system-management/users', name: '用户管理', icon: undefined },
        { path: '/system-management/departments', name: '部门管理', icon: undefined },
      ],
    });
  });
});
