import { apiClient } from "./client";
import type { BackgroundJobRead, PaginatedResponse } from "../types/api";

export interface ListJobsParams {
  page?: number;
  page_size?: number;
  status?: string;
  conversation_id?: string;
}

export async function listJobs(
  params: ListJobsParams = {}
): Promise<PaginatedResponse<BackgroundJobRead>> {
  const { data } = await apiClient.get<PaginatedResponse<BackgroundJobRead>>("/jobs", {
    params,
  });
  return data;
}

export async function retryJob(
  jobId: string
): Promise<{ job: BackgroundJobRead; message: string }> {
  const { data } = await apiClient.post<{ job: BackgroundJobRead; message: string }>(
    `/jobs/${jobId}/retry`
  );
  return data;
}
