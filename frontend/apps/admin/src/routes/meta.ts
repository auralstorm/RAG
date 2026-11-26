import type { ComponentType, LazyExoticComponent } from 'react';

export interface AppRouteMeta {
  path: string;
  name?: string;
  icon?: string;
  /** 权限标识，待管理端业务权限码落地后按会话 permissionCodes 过滤 */
  access?: string;
  /** false = 不套 ProLayout（对齐原 Umi 路由配置 layout: false） */
  layout?: boolean;
  redirect?: string;
  /** 懒加载页面组件 */
  lazy?: () => Promise<{ default: ComponentType }>;
  routes?: AppRouteMeta[];
}

/**
 * 后台路由表：登录页平铺；「模型网关」分组下挂模型供应商页。
 * 业务页面随 Admin 业务重建逐步补充。
 */
export const routes: AppRouteMeta[] = [
  {
    path: '/user',
    layout: false,
    routes: [
      {
        path: '/user/login',
        name: 'login',
        lazy: () => import('@/pages/auth/LoginPage'),
      },
    ],
  },
  {
    path: '/dashboard',
    name: '仪表盘',
    icon: 'dashboard',
    lazy: () => import('@/pages/dashboard/DashboardPage'),
  },
  {
    path: '/admin',
    name: '模型网关',
    icon: 'crown',
    routes: [
      {
        path: '/admin/providers',
        name: '模型供应商',
        lazy: () => import('@/pages/providers/ProviderPage'),
      },
    ],
  },
  { path: '/', redirect: '/dashboard' },
  { path: '/*', layout: false, lazy: () => import('@/pages/exception/404') },
];

export type { LazyExoticComponent };
