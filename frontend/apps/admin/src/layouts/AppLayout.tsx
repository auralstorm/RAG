import { ProLayout, SettingDrawer } from '@ant-design/pro-components';
import type React from 'react';
import { useMemo } from 'react';
import { Link, Outlet, useLocation } from 'react-router';

import { useSessionState } from '@admin/app/session';
import {
  AvatarDropdown,
  DocLink,
  Footer,
  VersionDropdown,
} from '@admin/components';
import { buildMenuData } from '@admin/routes/menuData';
import { routes } from '@admin/routes/meta';
import { useInitialStateStore } from '@admin/stores/initialState';

const EMPTY_PERMISSION_CODES: readonly string[] = [];

const AppLayout: React.FC = () => {
  const location = useLocation();

  const settings = useInitialStateStore((s) => s.settings);
  const settingDrawerOpen = useInitialStateStore((s) => s.settingDrawerOpen);
  const setInitialState = useInitialStateStore((s) => s.setInitialState);
  const session = useSessionState();
  const permissionCodes =
    session.status === 'authenticated'
      ? session.authorization.permissionCodes
      : EMPTY_PERMISSION_CODES;
  const accessMap = useMemo(
    () => Object.fromEntries(permissionCodes.map((code) => [code, true])),
    [permissionCodes],
  );

  const menuData = useMemo(() => buildMenuData(routes, accessMap), [accessMap]);

  const logo = (settings as { logo?: string }).logo;

  return (
    <ProLayout
      route={{ path: '/', children: menuData as unknown as never[] }}
      location={location}
      title={settings.title ?? 'EnterpriseRag Admin'}
      logo={logo}
      siderWidth={256}
      menuItemRender={(item, dom) =>
        item.path ? <Link to={item.path}>{dom}</Link> : dom
      }
      actionsRender={() => [
        <DocLink key="doc" />,
        <VersionDropdown key="version" />,
      ]}
      avatarProps={{
        title: '管理台用户',
        render: (_, avatarChildren) => (
          <AvatarDropdown>{avatarChildren}</AvatarDropdown>
        ),
      }}
      footerRender={() => <Footer />}
      bgLayoutImgList={[
        {
          src: 'https://mdn.alipayobjects.com/yuyan_qk0oxh/afts/img/D2LWSqNny4sAAAAAAAAAAAAAFl94AQBr',
          left: 85,
          bottom: 100,
          height: '303px',
        },
        {
          src: 'https://mdn.alipayobjects.com/yuyan_qk0oxh/afts/img/C2TWRpJpiC0AAAAAAAAAAAAAFl94AQBr',
          bottom: -68,
          right: -45,
          height: '303px',
        },
        {
          src: 'https://mdn.alipayobjects.com/yuyan_qk0oxh/afts/img/F6vSTbj8KpYAAAAAAAAAAAAAFl94AQBr',
          bottom: 0,
          left: 0,
          width: '331px',
        },
      ]}
      {...settings}
    >
      <>
        <Outlet />
        <SettingDrawer
          disableUrlParams
          enableDarkTheme
          collapse={settingDrawerOpen}
          onCollapseChange={(open) => {
            setInitialState({ settingDrawerOpen: open });
          }}
          settings={settings}
          onSettingChange={(next) => {
            setInitialState({ settings: next });
          }}
        />
      </>
    </ProLayout>
  );
};

export default AppLayout;
