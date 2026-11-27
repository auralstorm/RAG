import { expect, test } from '@playwright/test';

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function requireString(value: unknown, key: string): string {
  if (!isRecord(value) || typeof value[key] !== 'string')
    throw new Error(`Missing string field: ${key}`);
  return value[key];
}

test('Model management enforces read-only access and supports registry lifecycle', async ({
  browser,
}, testInfo) => {
  const origin = process.env['ENTERPRISE_RAG_E2E_ADMIN_ORIGIN'];
  if (!origin)
    throw new Error('Run make frontend-e2e to provision isolated servers.');
  const context = await browser.newContext({
    baseURL: origin,
    viewport: { width: 1440, height: 900 },
  });
  const page = await context.newPage();
  const errors: string[] = [];
  let modelCreateRequests = 0;
  let cleanupProvider:
    | {
        readonly id: string;
        readonly configVersion: string;
        readonly csrfToken: string;
        readonly policyVersion: string;
      }
    | undefined;
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('request', (request) => {
    if (
      request.method() === 'POST' &&
      request.url().includes('/api/v1/admin/providers/') &&
      request.url().endsWith('/models')
    ) {
      modelCreateRequests += 1;
    }
  });

  try {
    const login = await page.request.post('/backend/api/v1/auth/admin/login', {
      headers: { Origin: origin },
      data: {
        username: 'fixture',
        password: 'synthetic-private-password-1234',
      },
    });
    expect(login.status()).toBe(200);
    await page.goto('/admin/models');

    const [sessionResponse, authorizationResponse] = await Promise.all([
      page.request.get('/backend/api/v1/auth/admin/me'),
      page.request.get('/backend/api/v1/authorization/admin/me'),
    ]);
    expect(sessionResponse.status()).toBe(200);
    expect(authorizationResponse.status()).toBe(200);
    const session: unknown = await sessionResponse.json();
    const authorization: unknown = await authorizationResponse.json();
    const csrfToken = requireString(session, 'csrf_token');
    const policyVersion = requireString(authorization, 'policy_version');
    const providerResponse = await page.request.post(
      '/backend/api/v1/admin/providers',
      {
        headers: {
          Origin: origin,
          'X-CSRF-Token': csrfToken,
        },
        data: {
          expected_policy_version: policyVersion,
          confirm: true,
          name: '模型管理合成供应商',
          provider_type: 'openai_compatible',
          base_url: 'https://api.example.com/v1',
          timeout_seconds: 30,
          credential: 'synthetic-model-provider-key',
          remarks: '浏览器验收合成数据',
        },
      },
    );
    expect(providerResponse.status()).toBe(201);
    const provider: unknown = await providerResponse.json();
    cleanupProvider = {
      id: requireString(provider, 'id'),
      configVersion: requireString(provider, 'config_version'),
      csrfToken,
      policyVersion,
    };

    await page.reload();

    await expect(page.getByText('暂无模型配置', { exact: true })).toBeVisible();

    await page.getByRole('button', { name: /注册模型/ }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByLabel('所属供应商')).toBeVisible();
    await expect(dialog.getByText('https://api.example.com/v1')).toBeVisible();
    await expect(
      dialog.getByRole('switch', { name: '启用模型' }),
    ).toBeChecked();
    await expect(dialog.getByLabel('上下文窗口（Token）')).toBeVisible();
    await dialog.evaluate(async (element) => {
      await Promise.all(
        element
          .getAnimations({ subtree: true })
          .map((animation) => animation.finished.catch(() => undefined)),
      );
    });
    const modelTypeSelect = dialog.getByLabel('模型类型');
    await modelTypeSelect.click();
    await modelTypeSelect.press('ArrowDown');
    await modelTypeSelect.press('Enter');
    await expect(dialog.getByLabel('向量维度')).toBeVisible();
    await expect(dialog.getByLabel('单次最大输入文本数')).toBeVisible();
    await expect(dialog.getByLabel('上下文窗口（Token）')).toHaveCount(0);
    await modelTypeSelect.click();
    await modelTypeSelect.press('ArrowDown');
    await modelTypeSelect.press('Enter');
    await expect(dialog.getByLabel('单次最大候选条数')).toBeVisible();
    await expect(dialog.getByLabel('向量维度')).toHaveCount(0);
    await modelTypeSelect.click();
    await modelTypeSelect.press('ArrowUp');
    await modelTypeSelect.press('Enter');
    await modelTypeSelect.click();
    await modelTypeSelect.press('ArrowUp');
    await modelTypeSelect.press('Enter');
    await expect(dialog.getByLabel('上下文窗口（Token）')).toBeVisible();
    await dialog
      .getByLabel('模型调用编码', { exact: true })
      .fill('qwen3.8-flash');
    await dialog
      .getByLabel('模型展示名称', { exact: true })
      .fill('合成 Chat 模型');
    await dialog
      .getByLabel('Tokenizer 版本', { exact: true })
      .fill('tokenizer-v1');
    await dialog.getByText('高级配置', { exact: true }).click();
    await dialog.getByLabel('设为平台默认模型', { exact: true }).check();
    const createModelResponse = page.waitForResponse(
      (response) =>
        response.request().method() === 'POST' &&
        response.url().includes('/api/v1/admin/providers/') &&
        response.url().endsWith('/models'),
    );
    await dialog.getByRole('button', { name: '确认保存' }).click();
    const modelResponse = await createModelResponse;
    const modelResponseBody = await modelResponse.text();
    expect(
      modelResponse.status(),
      `${modelResponseBody}; POST count=${modelCreateRequests}`,
    ).toBe(201);
    await expect(dialog).not.toBeVisible();

    const row = page.getByRole('row').filter({ hasText: '合成 Chat 模型' });
    await expect(row).toBeVisible();
    await expect(row.getByText('默认', { exact: true })).toBeVisible();
    expect(await page.content()).not.toContain('synthetic-model-provider-key');

    await row.getByRole('button', { name: '编辑', exact: true }).click();
    const editor = page.getByRole('dialog');
    await expect(editor.getByLabel('所属供应商')).toBeDisabled();

    const readerContext = await browser.newContext({ baseURL: origin });
    try {
      const login = await readerContext.request.post(
        '/backend/api/v1/auth/admin/login',
        {
          headers: { Origin: origin },
          data: {
            username: 'AUDIT_READONLY',
            password: 'synthetic-rbac-password-1234',
          },
        },
      );
      expect(login.status()).toBe(200);
      const reader = await readerContext.newPage();
      await reader.goto('/admin/models');
      await expect(
        reader.getByRole('cell', { name: '合成 Chat 模型', exact: true }),
      ).toBeVisible();
      await expect(
        reader.getByRole('button', { name: '注册模型', exact: true }),
      ).toHaveCount(0);
      await expect(
        reader.getByRole('button', { name: '编辑', exact: true }),
      ).toHaveCount(0);
    } finally {
      await readerContext.close().catch(() => {});
    }

    for (const width of [1440, 768, 390, 320]) {
      await page.setViewportSize({ width, height: 900 });
      await page.screenshot({
        path: testInfo.outputPath(`models-${width}.png`),
        fullPage: true,
        animations: 'disabled',
      });
      const overflow = await page.evaluate(() => ({
        viewport: innerWidth,
        document: document.documentElement.scrollWidth,
        body: document.body.scrollWidth,
        elements: [...document.querySelectorAll('body *')]
          .map((element) => {
            const rect = element.getBoundingClientRect();
            return {
              tag: element.tagName.toLowerCase(),
              role: element.getAttribute('role'),
              label: element.getAttribute('aria-label'),
              className:
                typeof element.className === 'string'
                  ? element.className.slice(0, 100)
                  : '',
              left: Math.round(rect.left),
              right: Math.round(rect.right),
              width: Math.round(rect.width),
            };
          })
          .filter(
            (element) => element.width > 0 && element.right > innerWidth + 1,
          )
          .sort((left, right) => right.right - left.right)
          .slice(0, 8),
      }));
      expect(overflow.document, JSON.stringify(overflow)).toBeLessThanOrEqual(
        width,
      );
    }

    await page.setViewportSize({ width: 1440, height: 900 });
    await editor.getByRole('button', { name: '关闭', exact: true }).click();
    await expect(editor).not.toBeVisible();
    await row.getByRole('button', { name: '停用', exact: true }).click();
    await page.getByRole('button', { name: /确\s*认/, exact: true }).click();
    await expect(row.getByText('停用', { exact: true })).toBeVisible();
    await row.getByRole('button', { name: '删除', exact: true }).click();
    await page
      .getByRole('button', { name: /删\s*除/, exact: true })
      .last()
      .click();
    await expect(row).toHaveCount(0);
    expect(errors).toEqual([]);
  } finally {
    if (cleanupProvider) {
      await page.request
        .delete(`/backend/api/v1/admin/providers/${cleanupProvider.id}`, {
          headers: {
            Origin: origin,
            'X-CSRF-Token': cleanupProvider.csrfToken,
          },
          data: {
            expected_policy_version: cleanupProvider.policyVersion,
            expected_config_version: cleanupProvider.configVersion,
            confirm: true,
          },
        })
        .catch(() => {});
    }
    await context.close().catch(() => {});
  }
});
