// @vitest-environment node
import { expect, it, vi } from 'vitest';

import { createApiClient, type UserDirectoryEntry } from './index';

const user: UserDirectoryEntry = {
  schema_version: '1.0',
  id: '00000000-0000-4000-8000-000000000001',
  username: 'employee-001',
  display_name: '员工一',
  gender: null,
  status: 'ACTIVE',
  created_at: '2026-11-28T00:00:00Z',
  departments: [],
  applications: ['chat'],
  role_ids: [],
  role_names: [],
};

function json(payload: unknown, status = 200) {
  return new Response(JSON.stringify(payload), { status });
}

it('validates user directory pages and rejects unexpected credential fields', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(
      json({ items: [user], total: 1, page: 1, page_size: 20 }),
    );
  const client = createApiClient('https://api.example/backend/', fetcher);
  await expect(
    client.directory.users({
      page: 1,
      page_size: 20,
      search: 'employee',
      status: 'ACTIVE',
    }),
  ).resolves.toMatchObject({ items: [user], total: 1 });
  expect(fetcher.mock.calls[0]?.[0]?.toString()).toContain(
    '/backend/api/v1/admin/users?page=1&page_size=20&search=employee&status=ACTIVE',
  );

  fetcher.mockResolvedValueOnce(
    json({
      items: [{ ...user, password_hash: '$argon2id$not-for-client' }],
      total: 1,
      page: 1,
      page_size: 20,
    }),
  );
  await expect(
    client.directory.users({ page: 1, page_size: 20 }),
  ).rejects.toThrow('Invalid user directory response');
});

it('fetches fresh CSRF before creating an account and validates the one-time response', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(json({ csrf_token: 'a'.repeat(64) }))
    .mockResolvedValueOnce(
      json({ user, initial_password: 'random-initial-password' }, 201),
    );
  const client = createApiClient('https://api.example/backend/', fetcher);
  const payload = {
    expected_policy_version: 'rbac-v1:1',
    confirm: true as const,
    username: user.username,
    display_name: user.display_name,
    status: 'ACTIVE' as const,
    department_ids: [],
  };
  await expect(client.directory.createUser(payload)).resolves.toEqual({
    user,
    initial_password: 'random-initial-password',
  });
  expect(fetcher.mock.calls[0]?.[0]?.toString()).toContain(
    '/backend/api/v1/auth/admin/csrf',
  );
  const request = fetcher.mock.calls[1]?.[1];
  expect(fetcher.mock.calls[1]?.[0]?.toString()).toContain(
    '/backend/api/v1/admin/users',
  );
  expect(request?.method).toBe('POST');
  expect(request?.body).toBe(JSON.stringify(payload));
  expect(new Headers(request?.headers).get('X-CSRF-Token')).toBe(
    'a'.repeat(64),
  );
});
