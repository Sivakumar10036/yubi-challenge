import React, { useCallback, useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { RefreshCw, RotateCw, ShieldCheck } from "lucide-react";
import { getPerformanceAnalytics } from "../api/analytics";
import { validateAuditChain } from "../api/audit";
import { listJobs, retryJob } from "../api/jobs";
import { extractErrorMessage } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { StatusBadge } from "../components/Badges";
import { DataTable, type TableColumn } from "../components/DataTable";
import { EmptyState, ErrorAlert, LoadingState } from "../components/States";
import type {
  AuditValidationResponse,
  BackgroundJobRead,
  PerformanceAnalyticsResponse,
} from "../types/api";

export const PerformanceMonitoringPage: React.FC = () => {
  const { user } = useAuth();
  const canManageOps = user?.role === "admin" || user?.role === "auditor";

  const [perf, setPerf] = useState<PerformanceAnalyticsResponse | null>(null);
  const [jobs, setJobs] = useState<BackgroundJobRead[]>([]);
  const [chainValidation, setChainValidation] =
    useState<AuditValidationResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [validatingChain, setValidatingChain] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const perfRes = await getPerformanceAnalytics();
      setPerf(perfRes);
      if (canManageOps) {
        const jobsRes = await listJobs({ page: 1, page_size: 20 });
        setJobs(jobsRes.items);
      }
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to load performance telemetry."));
    } finally {
      setLoading(false);
    }
  }, [canManageOps]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleRetryJob = async (jobId: string) => {
    setRetryingId(jobId);
    setError(null);
    try {
      await retryJob(jobId);
      await loadData();
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to retry background job."));
    } finally {
      setRetryingId(null);
    }
  };

  const handleValidateChain = async () => {
    setValidatingChain(true);
    setError(null);
    try {
      const result = await validateAuditChain();
      setChainValidation(result);
    } catch (err) {
      setError(extractErrorMessage(err, "Audit hash chain validation failed."));
    } finally {
      setValidatingChain(false);
    }
  };

  if (loading) return <LoadingState message="Loading latency & job telemetry..." />;
  if (error && !perf) return <ErrorAlert message={error} onRetry={loadData} />;
  if (!perf) {
    return (
      <EmptyState
        title="No performance telemetry available"
        description="Run evaluations or background jobs to populate latency percentiles."
      />
    );
  }

  const latencyChartData = [
    {
      percentile: "P50",
      deterministic: perf.deterministic_latency.p50_ms ?? 0,
      ai: perf.ai_latency.p50_ms ?? 0,
    },
    {
      percentile: "P95",
      deterministic: perf.deterministic_latency.p95_ms ?? 0,
      ai: perf.ai_latency.p95_ms ?? 0,
    },
    {
      percentile: "P99",
      deterministic: perf.deterministic_latency.p99_ms ?? 0,
      ai: perf.ai_latency.p99_ms ?? 0,
    },
    {
      percentile: "Avg",
      deterministic: perf.deterministic_latency.avg_ms ?? 0,
      ai: perf.ai_latency.avg_ms ?? 0,
    },
  ];

  const jobColumns: TableColumn<BackgroundJobRead>[] = [
    {
      key: "type",
      header: "Job Type",
      render: (row) => (
        <div>
          <p className="font-semibold text-slate-900">{row.job_type}</p>
          <p className="font-mono text-[11px] text-slate-400">
            {row.celery_task_id ?? row.id}
          </p>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (row) => <StatusBadge status={row.status} />,
    },
    {
      key: "attempts",
      header: "Attempts",
      render: (row) => (
        <span>
          {row.attempts} / {row.max_attempts}
        </span>
      ),
    },
    {
      key: "updated",
      header: "Updated",
      render: (row) => (
        <span className="text-xs text-slate-500">
          {new Date(row.updated_at).toLocaleString()}
        </span>
      ),
    },
    {
      key: "actions",
      header: "Recovery",
      render: (row) =>
        row.status === "failed" ? (
          <button
            type="button"
            disabled={retryingId === row.id}
            onClick={() => void handleRetryJob(row.id)}
            className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <RotateCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{retryingId === row.id ? "Retrying..." : "Retry"}</span>
          </button>
        ) : (
          <span className="text-xs text-slate-400">—</span>
        ),
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Performance Monitoring
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Engine latency percentiles, Celery worker status, background queue jobs, and cryptographic audit integrity.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {canManageOps && (
            <button
              type="button"
              disabled={validatingChain}
              onClick={() => void handleValidateChain()}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
            >
              <ShieldCheck className="h-4 w-4 text-blue-600" aria-hidden="true" />
              <span>
                {validatingChain ? "Validating Chain..." : "Validate Audit Chain"}
              </span>
            </button>
          )}
          <button
            type="button"
            onClick={loadData}
            className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-3.5 py-2 text-sm font-semibold text-white hover:bg-slate-800"
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {error && <ErrorAlert message={error} onRetry={loadData} />}

      {chainValidation && (
        <div
          role="status"
          aria-live="polite"
          className={`rounded-xl border px-4 py-3 text-sm ${
            chainValidation.is_valid
              ? "border-emerald-200 bg-emerald-50 text-emerald-900"
              : "border-red-200 bg-red-50 text-red-900"
          }`}
        >
          <strong>
            Audit Hash Chain {chainValidation.is_valid ? "Verified" : "Broken"}:
          </strong>{" "}
          Checked {chainValidation.total_events_checked} event(s)
          {chainValidation.first_sequence !== null &&
            ` (seq ${chainValidation.first_sequence}–${chainValidation.last_sequence})`}
          {chainValidation.failure_reason ? ` · ${chainValidation.failure_reason}` : "."}
        </div>
      )}

      {/* Telemetry Summary Cards */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Worker Status
          </p>
          <p className="mt-2 text-2xl font-bold capitalize text-slate-900">
            {perf.worker_status.status}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {perf.worker_status.active_workers} active · concurrency{" "}
            {perf.worker_status.concurrency_configured}
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Queue Backlog
          </p>
          <p className="mt-2 text-2xl font-bold text-slate-900">
            {perf.queue_backlog} queued
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {perf.running_jobs} running · {perf.completed_jobs} completed
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Deterministic P95
          </p>
          <p className="mt-2 text-2xl font-bold text-slate-900">
            {perf.deterministic_latency.p95_ms !== null
              ? `${perf.deterministic_latency.p95_ms.toFixed(1)} ms`
              : "—"}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {perf.deterministic_latency.sample_count} sample(s)
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Job Failure Rate
          </p>
          <p className="mt-2 text-2xl font-bold text-slate-900">
            {(perf.failure_rate * 100).toFixed(1)}%
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {perf.failed_jobs} failed of {perf.total_jobs} total jobs
          </p>
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="text-base font-semibold text-slate-900">
          Analysis Engine Latency Percentiles (ms)
        </h2>
        <div className="mt-4 h-72 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={latencyChartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="percentile" tick={{ fontSize: 12, fill: "#64748b" }} />
              <YAxis tick={{ fontSize: 12, fill: "#64748b" }} />
              <Tooltip />
              <Legend />
              <Bar dataKey="deterministic" name="Deterministic (ms)" fill="#2563eb" radius={[6, 6, 0, 0]} />
              <Bar dataKey="ai" name="AI Semantic (ms)" fill="#7c3aed" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>

      <section className="space-y-3">
        <h2 className="text-base font-semibold text-slate-900">
          Background Analysis Jobs
        </h2>
        {!canManageOps ? (
          <div className="rounded-xl border border-slate-200 bg-white px-4 py-3 text-xs text-slate-600">
            Job inspection and audit validation require Administrator or Auditor privileges.
          </div>
        ) : jobs.length === 0 ? (
          <EmptyState
            title="No background jobs recorded"
            description="Async Celery tasks created on conversation ingestion appear here."
          />
        ) : (
          <DataTable
            caption="Background Celery evaluation jobs"
            columns={jobColumns}
            rows={jobs}
            getRowKey={(row) => row.id}
          />
        )}
      </section>
    </div>
  );
};
