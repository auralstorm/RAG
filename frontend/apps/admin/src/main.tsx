import dayjs from 'dayjs';
import relativeTime from 'dayjs/plugin/relativeTime';
import 'dayjs/locale/zh-cn';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import '@admin/global.less';
import '../tailwind.css';
import { ConnectedApp } from '@admin/app/ConnectedApp';
import { router } from '@admin/routes';

dayjs.extend(relativeTime);
dayjs.locale('zh-cn');

const container = document.getElementById('root');
if (container === null) throw new Error('Application root is missing');

createRoot(container).render(
  <StrictMode>
    <ConnectedApp router={router} />
  </StrictMode>,
);
