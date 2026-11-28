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
        path: '/knowledge-bases',
        name: '知识库',
        icon: resolveIcon('read'),
      },
    ]);
  });
});
