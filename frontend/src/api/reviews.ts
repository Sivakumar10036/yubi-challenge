import { apiClient } from "./client";
import type {
  PaginatedResponse,
  ReviewContextRead,
  ReviewQueueItemRead,
} from "../types/api";

export interface ListReviewsParams {
  page?: number;
  page_size?: number;
  status?: string;
  severity?: string;
  category?: string;
  detection_method?: string;
  assigned_to_me?: boolean;
  unassigned_only?: boolean;
  sort_by?: "priority" | "age";
  sort_order?: "asc" | "desc";
}

export async function listReviews(
  params: ListReviewsParams = {}
): Promise<PaginatedResponse<ReviewQueueItemRead>> {
  const { data } = await apiClient.get<PaginatedResponse<ReviewQueueItemRead>>(
    "/reviews",
    { params }
  );
  return data;
}

export async function getReviewContext(findingId: string): Promise<ReviewContextRead> {
  const { data } = await apiClient.get<ReviewContextRead>(`/reviews/${findingId}`);
  return data;
}

export async function assignReviewer(
  findingId: string,
  reviewerId: string,
  comment?: string
): Promise<void> {
  await apiClient.post(`/reviews/${findingId}/assign`, {
    reviewer_id: reviewerId,
    comment,
  });
}

export async function releaseReview(
  findingId: string,
  comment?: string
): Promise<void> {
  await apiClient.post(`/reviews/${findingId}/release`, { comment });
}

export async function startReview(
  findingId: string,
  expectedVersionLock?: number
): Promise<void> {
  await apiClient.post(`/reviews/${findingId}/start`, {
    expected_version_lock: expectedVersionLock,
  });
}

export async function submitReviewDecision(
  findingId: string,
  payload: {
    action: "VERIFY" | "MARK_FALSE_POSITIVE" | "DISMISS";
    comment: string;
    expected_version_lock?: number;
  }
): Promise<void> {
  await apiClient.post(`/reviews/${findingId}/decision`, payload);
}

export async function reopenReview(
  findingId: string,
  payload: { reason: string; expected_version_lock?: number }
): Promise<void> {
  await apiClient.post(`/reviews/${findingId}/reopen`, payload);
}
