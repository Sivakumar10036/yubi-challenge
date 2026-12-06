import { apiClient } from "./client";
import type {
  AnalyticsOverviewResponse,
  PerformanceAnalyticsResponse,
} from "../types/api";

export interface AnalyticsFilterParams {
  date_from?: string;
  date_to?: string;
  category?: string;
  severity?: string;
  verification_status?: string;
}

export async function getAnalyticsOverview(
  params: AnalyticsFilterParams = {}
): Promise<AnalyticsOverviewResponse> {
  const { data } = await apiClient.get<AnalyticsOverviewResponse>(
    "/analytics/overview",
    { params }
  );
  return data;
}

export async function getPerformanceAnalytics(): Promise<PerformanceAnalyticsResponse> {
  const { data } = await apiClient.get<PerformanceAnalyticsResponse>(
    "/analytics/performance"
  );
  return data;
}

export async function exportAnalyticsReport(
  format: "csv" | "json",
  params: AnalyticsFilterParams = {}
): Promise<{ blob: Blob; filename: string }> {
  const response = await apiClient.get<Blob>("/analytics/export", {
    params: { format, ...params },
    responseType: "blob",
  });
  const disposition = response.headers["content-disposition"] as string | undefined;
  let filename = `voxguard-compliance-report.${format}`;
  if (disposition) {
    const match = disposition.match(/filename="?([^"]+)"?/i);
    if (match?.[1]) {
      filename = match[1];
    }
  }
  return { blob: response.data, filename };
}
