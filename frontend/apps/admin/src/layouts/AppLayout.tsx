import { ProLayout, SettingDrawer } from '@ant-design/pro-components';
import type React from 'react';
import { useMemo } from 'react';
import { Link, Outlet, useLocation } from 'react-router';

import { AvatarDropdown, DocLink, Footer, VersionDropdown } from '@/components';
import { buildMenuData } from '@/routes/menuData';
import { routes } from '@/routes/meta';
import { useInitialStateStore } from '@/stores/initialState';

const AppLayout: React.FC = () => {
  const location = useLocation();

  const settings = useInitialStateStore((s) => s.settings);
  const settingDrawerOpen = useInitialStateStore((s) => s.settingDrawerOpen);
  const setInitialState = useInitialStateStore((s) => s.setInitialState);

  const menuData = useMemo(() => buildMenuData(routes, {}), []);

  const logo = (settings as { logo?: string }).logo;

  return (
    <ProLayout
      route={{ path: '/', children: menuData as unknown as never[] }}
      location={location}
      title={settings.title}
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
