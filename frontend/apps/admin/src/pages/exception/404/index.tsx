import { Button, Card, Result } from 'antd';
import type React from 'react';
import { Link } from 'react-router';

const Exception404: React.FC = () => {
  return (
    <Card variant="borderless">
      <Result
        status="404"
        title="404"
        subTitle="抱歉，您访问的页面不存在。"
        extra={
          <Link to="/">
            <Button type="primary">返回首页</Button>
          </Link>
        }
      />
    </Card>
  );
};

export default Exception404;
