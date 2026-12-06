import { apiClient } from "./client";
import type { FindingRead, PaginatedResponse } from "../types/api";

export interface ListFindingsParams {
  page?: number;
  page_size?: number;
  conversation_id?: string;
  policy_id?: string;
  severity?: string;
  status?: string;
  rule_id?: string;
  detection_method?: string;
}

export async function listFindings(
  params: ListFindingsParams = {}
): Promise<PaginatedResponse<FindingRead>> {
  const { data } = await apiClient.get<PaginatedResponse<FindingRead>>("/findings", {
    params,
  });
  return data;
}

export async function getFinding(id: string): Promise<FindingRead> {
  const { data } = await apiClient.get<FindingRead>(`/findings/${id}`);
  return data;
}
