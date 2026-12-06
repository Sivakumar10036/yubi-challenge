import { apiClient } from "./client";
import type {
  AnalysisRunSummaryResponse,
  ConversationDetailRead,
  ConversationIngestRequest,
  ConversationIngestResponse,
  ConversationSummaryRead,
  EvaluationSummaryResponse,
  PaginatedResponse,
} from "../types/api";

export interface ListConversationsParams {
  page?: number;
  page_size?: number;
  search?: string;
  status?: string;
  sort_by?: "received_at" | "created_at";
  sort_order?: "asc" | "desc";
}

export async function listConversations(
  params: ListConversationsParams = {}
): Promise<PaginatedResponse<ConversationSummaryRead>> {
  const { data } = await apiClient.get<PaginatedResponse<ConversationSummaryRead>>(
    "/conversations",
    { params }
  );
  return data;
}

export async function getConversation(id: string): Promise<ConversationDetailRead> {
  const { data } = await apiClient.get<ConversationDetailRead>(`/conversations/${id}`);
  return data;
}

export async function ingestConversation(
  payload: ConversationIngestRequest,
  idempotencyKey?: string
): Promise<ConversationIngestResponse> {
  const headers = idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined;
  const { data } = await apiClient.post<ConversationIngestResponse>(
    "/conversations",
    payload,
    { headers }
  );
  return data;
}

export async function evaluateConversation(
  id: string,
  policyIds?: string[]
): Promise<EvaluationSummaryResponse> {
  const { data } = await apiClient.post<EvaluationSummaryResponse>(
    `/conversations/${id}/evaluate`,
    policyIds && policyIds.length > 0 ? { policy_ids: policyIds } : {}
  );
  return data;
}

export async function analyzeConversation(
  id: string,
  options?: { policy_ids?: string[]; enable_ai?: boolean }
): Promise<AnalysisRunSummaryResponse> {
  const { data } = await apiClient.post<AnalysisRunSummaryResponse>(
    `/conversations/${id}/analyze`,
    options ?? {}
  );
  return data;
}
