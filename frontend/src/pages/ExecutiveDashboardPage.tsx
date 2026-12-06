import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  MessageSquareText,
  RefreshCw,
} from "lucide-react";
import { getAnalyticsOverview, getPerformanceAnalytics } from "../api/analytics";
import { extractErrorMessage } from "../api/client";
import { EmptyState, ErrorAlert, LoadingState } from "../components/States";
import type {
  AnalyticsOverviewResponse,
  PerformanceAnalyticsResponse,
} from "../types/api";

const SEVERITY_COLORS: Record<string, string> = {
  critical: "#dc2626",
  high: "#ea580c",
  medium: "#d97706",
  low: "#64748b",
};

const METHOD_COLORS: Record<string, string> = {
  deterministic: "#2563eb",
  ai: "#7c3aed",
  hybrid: "#0d9488",
};

export const ExecutiveDashboardPage: React.FC = () => {
  const [overview, setOverview] = useState<AnalyticsOverviewResponse | null>(null);
  const [performance, setPerformance] = useState<PerformanceAnalyticsResponse | null>(
    null
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, perf] = await Promise.all([
        getAnalyticsOverview(),
        getPerformanceAnalytics(),
      ]);
      setOverview(ov);
      setPerformance(perf);
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to load compliance overview."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  if (loading) {
    return <LoadingState message="Loading live compliance metrics..." />;
  }

  if (error) {
    return <ErrorAlert message={error} onRetry={loadData} />;
  }

  if (!overview || !performance) {
    return (
      <EmptyState
        title="No analytics available"
        description="Ingest conversations to inspect live compliance metrics."
      />
    );
  }

  const kpis = [
    {
      label: "Total Conversations",
      value: overview.total_conversations.toLocaleString(),
      sub: `${overview.conversations_completed} analyzed · ${overview.conversations_pending_analysis} pending`,
      icon: MessageSquareText,
      tone: "text-blue-600 bg-blue-50",
    },
    {
      label: "Total Findings",
      value: overview.total_findings.toLocaleString(),
      sub: `${overview.false_positives} false positives · ${overview.dismissed_findings} dismissed`,
      icon: AlertTriangle,
      tone: "text-amber-600 bg-amber-50",
    },
    {
      label: "Verified Violations",
      value: overview.verified_violations.toLocaleString(),
      sub: "Human-confirmed compliance breaches",
      icon: CheckCircle2,
      tone: "text-red-600 bg-red-50",
    },
    {
      label: "Pending Review",
      value: overview.pending_review_findings.toLocaleString(),
      sub: "Awaiting human reviewer disposition",
      icon: Clock,
      tone: "text-indigo-600 bg-indigo-50",
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Executive Dashboard
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Live safety telemetry, finding dispositions, and processing pipeline status.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <Link
            to="/reviews"
            className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Open Review Queue
          </Link>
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

      {/* KPI Strip */}
      <section aria-label="Key Compliance Metrics" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map((kpi) => {
          const Icon = kpi.icon;
          return (
            <div
              key={kpi.label}
              className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
            >
              <div className="flex items-center justify-between">
                <p className="text-sm font-medium text-slate-600">{kpi.label}</p>
                <div className={`rounded-lg p-2 ${kpi.tone}`}>
                  <Icon className="h-4 w-4" aria-hidden="true" />
                </div>
              </div>
              <p className="mt-3 text-3xl font-bold tracking-tight text-slate-900">
                {kpi.value}
              </p>
              <p className="mt-1 text-xs text-slate-500">{kpi.sub}</p>
            </div>
          );
        })}
      </section>

      {/* Throughput Trend & Severity Breakdown */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <section className="lg:col-span-2 rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="text-base font-semibold text-slate-900">
            Conversation &amp; Finding Throughput
          </h2>
          <p className="mt-0.5 text-xs text-slate-500">
            Daily ingested conversations vs detected policy findings.
          </p>
          <div className="mt-4 h-72 w-full">
            {overview.throughput_over_time.length === 0 ? (
              <EmptyState
                title="No throughput history yet"
                description="Conversations analyzed by the platform will appear on this timeline."
              />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={overview.throughput_over_time}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" tick={{ fontSize: 12, fill: "#64748b" }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: "#64748b" }} />
                  <Tooltip />
                  <Legend />
                  <Line
                    type="monotone"
                    dataKey="conversations_count"
                    name="Conversations"
                    stroke="#2563eb"
                    strokeWidth={2}
                    dot={{ r: 3 }}
                  />
                  <Line
                    type="monotone"
                    dataKey="findings_count"
                    name="Findings"
                    stroke="#dc2626"
                    strokeWidth={2}
                    dot={{ r: 3 }}
                  />
                </LineChart>
              </ResponsiveContainer>
            )}
          </div>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="text-base font-semibold text-slate-900">
            Violations by Severity
          </h2>
          <p className="mt-0.5 text-xs text-slate-500">
            Severity mix across recorded findings.
          </p>
          <div className="mt-4 h-72 w-full">
            {overview.violations_by_severity.length === 0 ? (
              <EmptyState
                title="No severity data"
                description="Severity distribution appears once findings are recorded."
              />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={overview.violations_by_severity}
                    dataKey="count"
                    nameKey="key"
                    innerRadius={52}
                    outerRadius={84}
                    paddingAngle={3}
                  >
                    {overview.violations_by_severity.map((entry) => (
                      <Cell
                        key={entry.key}
                        fill={SEVERITY_COLORS[entry.key.toLowerCase()] ?? "#64748b"}
                      />
                    ))}
                  </Pie>
                  <Tooltip />
                  <Legend />
                </PieChart>
              </ResponsiveContainer>
            )}
          </div>
        </section>
      </div>

      {/* Category Breakdown, Detection Method & Pipeline Snapshot */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="text-base font-semibold text-slate-900">
            Findings by Policy Category
          </h2>
          <div className="mt-4 h-64 w-full">
            {overview.violations_by_category.length === 0 ? (
              <EmptyState
                title="No category findings"
                description="Category counts appear as policies trigger."
              />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={overview.violations_by_category}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="key" tick={{ fontSize: 12, fill: "#64748b" }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: "#64748b" }} />
                  <Tooltip />
                  <Bar dataKey="count" name="Findings" fill="#0f172a" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="text-base font-semibold text-slate-900">
            Detection Method Distribution
          </h2>
          <div className="mt-4 h-64 w-full">
            {overview.detection_method_distribution.length === 0 ? (
              <EmptyState
                title="No detection breakdown"
                description="Deterministic vs AI detection counts will display here."
              />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={overview.detection_method_distribution}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="key" tick={{ fontSize: 12, fill: "#64748b" }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: "#64748b" }} />
                  <Tooltip />
                  <Bar dataKey="count" name="Findings" radius={[6, 6, 0, 0]}>
                    {overview.detection_method_distribution.map((entry) => (
                      <Cell
                        key={entry.key}
                        fill={METHOD_COLORS[entry.key.toLowerCase()] ?? "#334155"}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">
                Pipeline Health Snapshot
              </h2>
              <Activity className="h-4 w-4 text-blue-600" aria-hidden="true" />
            </div>
            <dl className="mt-4 space-y-3 text-sm">
              <div className="flex items-center justify-between border-b border-slate-100 pb-2">
                <dt className="text-slate-600">Worker Pool</dt>
                <dd className="font-semibold capitalize text-slate-900">
                  {performance.worker_status.status} ({performance.worker_status.active_workers} active)
                </dd>
              </div>
              <div className="flex items-center justify-between border-b border-slate-100 pb-2">
                <dt className="text-slate-600">Deterministic P95 Latency</dt>
                <dd className="font-semibold text-slate-900">
                  {performance.deterministic_latency.p95_ms !== null
                    ? `${performance.deterministic_latency.p95_ms.toFixed(1)} ms`
                    : "No samples"}
                </dd>
              </div>
              <div className="flex items-center justify-between border-b border-slate-100 pb-2">
                <dt className="text-slate-600">AI Semantic P95 Latency</dt>
                <dd className="font-semibold text-slate-900">
                  {performance.ai_latency.p95_ms !== null
                    ? `${performance.ai_latency.p95_ms.toFixed(1)} ms`
                    : "No samples"}
                </dd>
              </div>
              <div className="flex items-center justify-between border-b border-slate-100 pb-2">
                <dt className="text-slate-600">Queue Backlog</dt>
                <dd className="font-semibold text-slate-900">
                  {performance.queue_backlog} queued · {performance.running_jobs} running
                </dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-slate-600">Job Failure Rate</dt>
                <dd className="font-semibold text-slate-900">
                  {(performance.failure_rate * 100).toFixed(1)}%
                </dd>
              </div>
            </dl>
          </div>
          <Link
            to="/performance"
            className="mt-4 inline-flex justify-center rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
          >
            Inspect Latency &amp; Jobs
          </Link>
        </section>
      </div>
    </div>
  );
};
