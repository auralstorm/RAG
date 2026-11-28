/** 供应商抽屉表单草稿值，与后台 DTO 分离。 */
export interface ProviderFormValues {
  readonly name: string;
  readonly provider_type: string;
  readonly base_url: string;
  readonly timeout_seconds: number;
  readonly remarks?: string;
  readonly credential?: string | undefined;
  readonly proxy_url?: string | undefined;
  readonly clear_proxy?: boolean;
  readonly confirm: boolean;
}
