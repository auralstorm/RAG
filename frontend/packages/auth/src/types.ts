import type {
  ApiComponents,
  IamComponents,
} from '@enterprise-rag/api-contracts';

export type AuthSessionResponse =
  ApiComponents['schemas']['AuthSessionResponse'];
export type LoginCredentials = ApiComponents['schemas']['LoginCredentials'];
export type AuthConfiguration = ApiComponents['schemas']['AuthConfiguration'];
export type CapabilityView = ApiComponents['schemas']['CapabilityView'];
export type RoleView = ApiComponents['schemas']['RoleView'];
export type Role = IamComponents['schemas']['Role'];
