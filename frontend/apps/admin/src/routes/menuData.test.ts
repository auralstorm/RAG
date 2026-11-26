import { describe, expect, it } from 'vitest';

import { buildMenuData } from './menuData';
import type { AppRouteMeta } from './meta';

const routes: AppRouteMeta[] = [
  { path: '/dashboard', name: '仪表盘', access: 'dashboard.read' },
  {
    path: '/admin',
    name: '模型网关',
    routes: [
      {
        path: '/admin/providers',
        name: '模型供应商',
        access: 'provider.read',
      },
    ],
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
      }),
    ).toEqual([
      { path: '/dashboard', name: '仪表盘', icon: undefined },
      {
        path: '/admin',
        name: '模型网关',
        icon: undefined,
        children: [
          {
            path: '/admin/providers',
            name: '模型供应商',
            icon: undefined,
          },
        ],
      },
    ]);
  });
});
