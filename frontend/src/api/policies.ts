import { apiClient } from "./client";
import type {
  PaginatedResponse,
  PolicyCreateRequest,
  PolicyRead,
  PolicyUpdateRequest,
  PolicyVersionRead,
} from "../types/api";

export interface ListPoliciesParams {
  page?: number;
  page_size?: number;
  category?: string;
  is_active?: boolean;
  search?: string;
}

export async function listPolicies(
  params: ListPoliciesParams = {}
): Promise<PaginatedResponse<PolicyRead>> {
  const { data } = await apiClient.get<PaginatedResponse<PolicyRead>>("/policies", {
    params,
  });
  return data;
}

export async function createPolicy(payload: PolicyCreateRequest): Promise<PolicyRead> {
  const { data } = await apiClient.post<PolicyRead>("/policies", payload);
  return data;
}

export async function updatePolicy(
  id: string,
  payload: PolicyUpdateRequest
): Promise<PolicyRead> {
  const { data } = await apiClient.put<PolicyRead>(`/policies/${id}`, payload);
  return data;
}

export async function getPolicyVersions(
  id: string
): Promise<{ policy_id: string; items: PolicyVersionRead[] }> {
  const { data } = await apiClient.get<{
    policy_id: string;
    items: PolicyVersionRead[];
  }>(`/policies/${id}/versions`);
  return data;
}
