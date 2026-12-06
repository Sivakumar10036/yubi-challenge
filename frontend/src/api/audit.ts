import { apiClient } from "./client";
import type {
  AuditEventRead,
  AuditValidationResponse,
  PaginatedResponse,
} from "../types/api";

export interface ListAuditEventsParams {
  page?: number;
  page_size?: number;
  entity_type?: string;
  entity_id?: string;
  event_type?: string;
  actor_id?: string;
  created_from?: string;
  created_to?: string;
}

export async function listAuditEvents(
  params: ListAuditEventsParams = {}
): Promise<PaginatedResponse<AuditEventRead>> {
  const { data } = await apiClient.get<PaginatedResponse<AuditEventRead>>(
    "/audit/events",
    { params }
  );
  return data;
}

export async function getFindingAuditEvents(
  findingId: string
): Promise<AuditEventRead[]> {
  const { data } = await apiClient.get<AuditEventRead[]>(
    `/audit/findings/${findingId}`
  );
  return data;
}

export async function validateAuditChain(): Promise<AuditValidationResponse> {
  const { data } = await apiClient.get<AuditValidationResponse>("/audit/validate");
  return data;
}
