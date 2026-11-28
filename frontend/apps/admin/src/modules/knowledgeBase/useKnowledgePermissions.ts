import { useQuery } from '@tanstack/react-query';
import { App as AntdApp } from 'antd';
import { useEffect, useRef, useState } from 'react';

import { businessClient } from '@admin/api/businessClient';
import { useSessionActions, useSessionState } from '@admin/app/session';
import {
  HttpError,
  type DepartmentNode,
  type GrantView,
} from '@enterprise-rag/api-client';

import type { GrantFormValues } from './knowledgeBaseForms';

type DeniedStatus = 401 | 403;
type Application = GrantView['application'];

function deniedStatus(error: unknown): DeniedStatus | undefined {
  return error instanceof HttpError &&
    (error.status === 401 || error.status === 403)
    ? error.status
    : undefined;
}

/** 知识库 ACL 的加载、守卫与授权/撤权编排；仍由服务端执行最终判定。 */
export function useKnowledgePermissions(
  knowledgeBaseId: string,
  userSearch: string,
) {
  const session = useSessionState();
  const sessionActions = useSessionActions();
  const policyVersion =
    session.status === 'authenticated'
      ? session.authorization.policyVersion
      : undefined;
  const permissionCodes =
    session.status === 'authenticated'
      ? session.authorization.permissionCodes
      : [];
  const canManageAcl = permissionCodes.includes('acl.manage');

  const [revision, setRevision] = useState(0);
  const [denied, setDenied] = useState<DeniedStatus>();
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const active = useRef(false);
  const mutation = useRef<AbortController | null>(null);
  const { message } = AntdApp.useApp();

  const { data, isError, error } = useQuery({
    queryKey: [
      'kb',
      'grants',
      knowledgeBaseId,
      policyVersion,
      revision,
      userSearch,
    ],
    queryFn: ({ signal }) =>
      Promise.all([
        businessClient.knowledgeAccess.grants(knowledgeBaseId, signal),
        businessClient.roles.list(signal),
        businessClient.directory.users(
          {
            page: 1,
            page_size: 100,
            ...(userSearch ? { search: userSearch } : {}),
          },
          signal,
        ),
        businessClient.directory.departments(signal),
      ]),
    placeholderData: (previous) => previous,
  });

  const grants = data?.[0] ?? [];
  const roles = data?.[1] ?? [];
  const users =
    data?.[2]?.items.filter((user) => user.status === 'ACTIVE') ?? [];
  const departments = data?.[3]?.items ?? [];
  const loadState = data ? 'ready' : isError ? 'error' : 'loading';
  const accessDenied = denied ?? (isError ? deniedStatus(error) : undefined);

  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      mutation.current?.abort();
    };
  }, []);

  const rolesById = new Map(roles.map((item) => [item.role.id, item.role]));
  const assignableRoles = roles.filter(
    ({ role }) => role.code !== 'SUPER_ADMIN',
  );
  const assignableUsers = users;
  const allDepartments = flattenDepartments(departments);
  const assignableDepartments = allDepartments.filter(
    (department) => department.status === 'ACTIVE',
  );

  function refresh() {
    setRevision((value) => value + 1);
  }

  async function submitGrant(
    values: GrantFormValues,
    currentGrants: readonly GrantView[] = [],
  ): Promise<boolean> {
    if (pending.current || !canManageAcl || !policyVersion) return false;
    pending.current = true;
    const controller = new AbortController();
    mutation.current = controller;
    setBusy(true);
    try {
      const upsert = (application: Application) => ({
        application,
        principal_type: values.principalType,
        principal_id: values.principalId,
        permission:
          application === 'chat'
            ? ('READ' as const)
            : values.adminPermission === 'NONE'
              ? ('READ' as const)
              : values.adminPermission,
      });
      const upsertApplications: Application[] = [];
      if (values.adminPermission !== 'NONE') upsertApplications.push('admin');
      if (values.chatEnabled) upsertApplications.push('chat');
      const desiredApplications = new Set(upsertApplications);
      const revokeIds = currentGrants
        .filter((item) => !desiredApplications.has(item.application))
        .map((item) => item.grant.id);
      await businessClient.knowledgeAccess.batch(
        knowledgeBaseId,
        {
          expected_policy_version: policyVersion,
          confirm: true,
          upsert: upsertApplications.map(upsert),
          revoke_ids: revokeIds,
        },
        controller.signal,
      );
      if (!active.current) return false;
      await sessionActions.revalidate?.();
      refresh();
      message.success('知识库授权已添加');
      return true;
    } catch (error) {
      if (!active.current) return false;
      const deniedResult = deniedStatus(error);
      if (deniedResult) setDenied(deniedResult);
      if (error instanceof HttpError && error.status === 409) refresh();
      return false;
    } finally {
      pending.current = false;
      mutation.current = null;
      if (active.current) setBusy(false);
    }
  }

  async function revokeGrant(grant: GrantView['grant']) {
    if (pending.current || !canManageAcl || !policyVersion) return;
    pending.current = true;
    const controller = new AbortController();
    mutation.current = controller;
    setBusy(true);
    try {
      await businessClient.knowledgeAccess.batch(
        knowledgeBaseId,
        {
          expected_policy_version: policyVersion,
          confirm: true,
          upsert: [],
          revoke_ids: [grant.id],
        },
        controller.signal,
      );
      if (!active.current) return;
      await sessionActions.revalidate?.();
      refresh();
      message.success('已撤销知识库授权');
    } catch (error) {
      if (!active.current) return;
      const deniedResult = deniedStatus(error);
      if (deniedResult) setDenied(deniedResult);
      if (error instanceof HttpError && error.status === 409) refresh();
    } finally {
      pending.current = false;
      mutation.current = null;
      if (active.current) setBusy(false);
    }
  }

  return {
    grants,
    roles,
    users,
    loadState,
    accessDenied,
    busy,
    canManageAcl,
    assignableRoles,
    assignableUsers,
    assignableDepartments,
    departments: allDepartments,
    rolesById,
    refresh,
    submitGrant,
    revokeGrant,
  };
}

function flattenDepartments(
  nodes: readonly DepartmentNode[],
): DepartmentNode[] {
  return nodes.flatMap((node) => [node, ...flattenDepartments(node.children)]);
}
