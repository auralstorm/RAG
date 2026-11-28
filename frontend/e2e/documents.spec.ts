import { Buffer } from 'node:buffer';

import { expect, test } from '@playwright/test';

test('resumes a 50 MB multipart upload after a browser refresh', async ({
  browser,
}) => {
  const origin = process.env['ENTERPRISE_RAG_E2E_ADMIN_ORIGIN'];
  const knowledgeBaseId = process.env['ENTERPRISE_RAG_E2E_KB_ID'];
  const storageOrigin = process.env['ENTERPRISE_RAG_E2E_STORAGE_ORIGIN'];
  if (!origin || !knowledgeBaseId || !storageOrigin)
    throw new Error('Run make frontend-e2e to provision isolated services.');

  const context = await browser.newContext({
    baseURL: origin,
    viewport: { width: 1440, height: 900 },
  });
  const page = await context.newPage();
  const firstPartUrl = (url: string) =>
    new URL(url).searchParams.get('partNumber') === '1';

  try {
    const login = await page.request.post('/backend/api/v1/auth/admin/login', {
      headers: { Origin: origin },
      data: {
        username: 'fixture',
        password: 'synthetic-private-password-1234',
      },
    });
    expect(login.status()).toBe(200);
    await page.goto(`/knowledge-bases/${knowledgeBaseId}?tab=documents`);
    await expect(page.getByRole('button', { name: '上传文档' })).toBeVisible();

    const storagePattern = `${storageOrigin}/**`;
    await page.route(storagePattern, (route) => {
      if (firstPartUrl(route.request().url())) return route.continue();
      return route.abort('failed');
    });

    const file = {
      name: 'browser-resume-50mb.md',
      mimeType: 'text/markdown',
      buffer: Buffer.alloc(50_000_000, 0x61),
    };
    await page.getByRole('button', { name: '上传文档' }).click();
    const uploadInput = page.locator('.ant-drawer input[type="file"]');
    const firstPartResponse = page.waitForResponse(
      (response) =>
        response.request().method() === 'PUT' && firstPartUrl(response.url()),
    );
    await uploadInput.setInputFiles(file);
    expect((await firstPartResponse).status()).toBe(200);

    await page.reload();
    await expect(page.getByRole('button', { name: '上传文档' })).toBeVisible();
    await page.unroute(storagePattern);

    let repeatedFirstPartCount = 0;
    page.on('request', (request) => {
      if (
        request.method() === 'PUT' &&
        request.url().startsWith(storageOrigin) &&
        firstPartUrl(request.url())
      ) {
        repeatedFirstPartCount += 1;
      }
    });

    await page.getByRole('button', { name: '上传文档' }).click();
    const completeResponse = page.waitForResponse(
      (response) =>
        response.request().method() === 'POST' &&
        response.url().includes('/document-upload-sessions/') &&
        response.url().endsWith('/complete'),
    );
    await page.locator('.ant-drawer input[type="file"]').setInputFiles(file);
    const completion = await completeResponse;
    expect(completion.status(), await completion.text()).toBe(201);

    const row = page.getByRole('row').filter({
      hasText: 'browser-resume-50mb.md',
    });
    await expect(row).toBeVisible();
    await expect(row.getByText('47.7 MB', { exact: true })).toBeVisible();
    expect(repeatedFirstPartCount).toBe(0);
  } finally {
    await context.close();
  }
});
