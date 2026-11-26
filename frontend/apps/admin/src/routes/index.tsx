import { lazy, Suspense, type ReactNode } from 'react';
import {
  createBrowserRouter,
  Navigate,
  Outlet,
  type RouteObject,
} from 'react-router';

import AppLayout from '@admin/layouts/AppLayout';
import Loading from '@admin/loading';

import { routes, type AppRouteMeta } from './meta';
import { RequirePermission, RequireSession } from './RouteBoundary';

function renderElement(meta: AppRouteMeta): ReactNode {
  let element: ReactNode;
  if (meta.redirect) {
    element = <Navigate to={meta.redirect} replace />;
  } else if (meta.lazy) {
    const Comp = lazy(meta.lazy);
    element = (
      <Suspense fallback={<Loading />}>
        <Comp />
      </Suspense>
    );
  } else if (meta.routes) {
    // 分组父级无独立页面，渲染 Outlet 以承载子路由
    element = <Outlet />;
  } else {
    element = null;
  }
  return meta.access ? (
    <RequirePermission permission={meta.access}>{element}</RequirePermission>
  ) : (
    element
  );
}

function toRoutes(meta: AppRouteMeta[]): RouteObject[] {
  return meta.map((item) => ({
    path: item.path,
    element: renderElement(item),
    ...(item.routes ? { children: toRoutes(item.routes) } : {}),
  }));
}

/**
 * 顶层拆分：layout:false 的路由平铺，其余统一挂到 AppLayout 下
 */
function splitTopLevel(meta: AppRouteMeta[]) {
  const bare: AppRouteMeta[] = [];
  const layout: AppRouteMeta[] = [];
  for (const item of meta) {
    (item.layout === false ? bare : layout).push(item);
  }
  return { bare, layout };
}

export function createAdminRoutes(): RouteObject[] {
  const { bare, layout } = splitTopLevel(routes);
  return [
    ...toRoutes(bare),
    {
      element: <RequireSession />,
      children: [
        {
          element: <AppLayout />,
          children: toRoutes(layout),
        },
      ],
    },
  ];
}

export const router = createBrowserRouter(createAdminRoutes());
