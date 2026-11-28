import { InboxOutlined } from '@ant-design/icons';
import {
  Alert,
  App as AntdApp,
  Button,
  Drawer,
  Space,
  Typography,
  Upload,
  type UploadProps,
} from 'antd';
import { useCallback } from 'react';

import type { DocumentUploadResponse } from '@enterprise-rag/api-client';

interface DocumentUploadDrawerProps {
  readonly open: boolean;
  readonly onClose: () => void;
  readonly onUploaded: () => void;
  readonly trackUpload: (controller: AbortController) => void;
  readonly untrackUpload: (controller: AbortController) => void;
  readonly uploadDocument: (
    file: File,
    signal: AbortSignal,
    onProgress?: (percent: number) => void,
  ) => Promise<DocumentUploadResponse>;
}

/** Owns the document-selection and upload interaction for a knowledge base. */
export function DocumentUploadDrawer({
  open,
  onClose,
  onUploaded,
  trackUpload,
  untrackUpload,
  uploadDocument,
}: DocumentUploadDrawerProps) {
  const { message } = AntdApp.useApp();

  const customRequest = useCallback<NonNullable<UploadProps['customRequest']>>(
    (options) => {
      const file = options.file;
      if (!(file instanceof File)) {
        options.onError?.(new Error('请选择有效文件'));
        return;
      }

      const controller = new AbortController();
      trackUpload(controller);
      void uploadDocument(file, controller.signal, (percent) => {
        options.onProgress?.({ percent });
      })
        .then((result) => {
          if (controller.signal.aborted) return;
          options.onSuccess?.(result);
          message.success(
            result.duplicate
              ? '文件已存在，未重复创建入库任务'
              : '文档已上传，待处理任务已创建',
          );
          onUploaded();
        })
        .catch((error: unknown) => {
          if (!controller.signal.aborted) {
            const uploadError =
              error instanceof Error ? error : new Error('文档上传失败');
            options.onError?.(uploadError);
            message.error(uploadError.message);
          }
        })
        .finally(() => untrackUpload(controller));
      return { abort: () => controller.abort() };
    },
    [message, onUploaded, trackUpload, untrackUpload, uploadDocument],
  );

  return (
    <Drawer
      title="上传文档"
      open={open}
      onClose={onClose}
      size="large"
      destroyOnHidden={false}
      extra={<Button onClick={onClose}>关闭</Button>}
    >
      <Space orientation="vertical" size="large" style={{ display: 'flex' }}>
        <Alert
          type="info"
          showIcon
          title="支持 Markdown、PDF、DOCX"
          description="分片失败会自动重试；网络中断后重新选择同一文件可继续未完成的上传。上传完成后会创建入库任务。"
        />
        <Upload.Dragger
          accept=".md,.markdown,.pdf,.docx"
          multiple
          showUploadList
          customRequest={customRequest}
        >
          <p className="ant-upload-drag-icon">
            <InboxOutlined />
          </p>
          <Typography.Text strong>点击或拖拽文件到此处上传</Typography.Text>
          <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
            支持一次选择多个文件
          </Typography.Paragraph>
        </Upload.Dragger>
      </Space>
    </Drawer>
  );
}
