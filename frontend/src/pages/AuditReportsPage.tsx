import React, { useCallback, useEffect, useState } from "react";
import { Download } from "lucide-react";
import { exportAnalyticsReport, getAnalyticsOverview } from "../api/analytics";
import { listAuditEvents } from "../api/audit";
import { listFindings } from "../api/findings";
import { extractErrorMessage } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { SeverityBadge, StatusBadge } from "../components/Badges";
import { DataTable, type TableColumn } from "../components/DataTable";
import { EmptyState, ErrorAlert, LoadingState } from "../components/States";
import type {
  AnalyticsOverviewResponse,
  AuditEventRead,
  FindingRead,
} from "../types/api";

export const AuditReportsPage: React.FC = () => {
  const { user } = useAuth();
  const canExport = user?.role === "admin" || user?.role === "auditor";

  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [category, setCategory] = useState("");
  const [severity, setSeverity] = useState("");
  const [verificationStatus, setVerificationStatus] = useState("");

  const [overview, setOverview] = useState<AnalyticsOverviewResponse | null>(null);
  const [findings, setFindings] = useState<FindingRead[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEventRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState<"csv" | "json" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadReportData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, fRes] = await Promise.all([
        getAnalyticsOverview({
          date_from: dateFrom || undefined,
          date_to: dateTo || undefined,
          category: category || undefined,
          severity: severity || undefined,
          verification_status: verificationStatus || undefined,
        }),
        listFindings({
          page: 1,
          page_size: 20,
          severity: severity || undefined,
          status: verificationStatus || undefined,
        }),
      ]);
      setOverview(ov);
      setFindings(fRes.items);

      if (canExport) {
        const auditRes = await listAuditEvents({ page: 1, page_size: 15 });
        setAuditEvents(auditRes.items);
      }
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to load compliance report."));
    } finally {
      setLoading(false);
    }
  }, [dateFrom, dateTo, category, severity, verificationStatus, canExport]);

  useEffect(() => {
    void loadReportData();
  }, [loadReportData]);

  const handleExport = async (format: "csv" | "json") => {
    setExporting(format);
    setError(null);
    try {
      const { blob, filename } = await exportAnalyticsReport(format, {
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        category: category || undefined,
        severity: severity || undefined,
        verification_status: verificationStatus || undefined,
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(extractErrorMessage(err, `Failed to export ${format.toUpperCase()} report.`));
    } finally {
      setExporting(null);
    }
  };

  const findingColumns: TableColumn<FindingRead>[] = [
    {
      key: "policy",
      header: "Policy",
      render: (row) => (
        <span className="font-semibold text-slate-900">
          {row.policy_name ?? row.rule_id}
        </span>
      ),
    },
    {
      key: "severity",
      header: "Severity",
      render: (row) => <SeverityBadge severity={row.severity} />,
    },
    {
      key: "status",
      header: "Status",
      render: (row) => <StatusBadge status={row.status} />,
    },
    {
      key: "created",
      header: "Recorded At",
      render: (row) => (
        <span className="text-xs text-slate-500">
          {new Date(row.created_at).toLocaleString()}
        </span>
      ),
    },
  ];

  const auditColumns: TableColumn<AuditEventRead>[] = [
    {
      key: "seq",
      header: "Seq",
      render: (row) => <span className="font-mono text-xs">#{row.sequence_number}</span>,
    },
    {
      key: "event_type",
      header: "Event Type",
      render: (row) => (
        <span className="font-semibold text-slate-900">{row.event_type}</span>
      ),
    },
    {
      key: "actor",
      header: "Actor",
      render: (row) => (
        <span className="text-xs text-slate-600">{row.actor_email ?? "System"}</span>
      ),
    },
    {
      key: "hash",
      header: "Chain Hash",
      render: (row) => (
        <span className="font-mono text-[11px] text-slate-400">
          {row.event_hash.slice(0, 18)}…
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Audit Reports
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Filter verified compliance findings and download CSV or JSON regulatory evidence packages.
          </p>
        </div>

        {canExport && (
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              disabled={exporting !== null}
              onClick={() => void handleExport("csv")}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
            >
              <Download className="h-4 w-4" aria-hidden="true" />
              <span>{exporting === "csv" ? "Exporting..." : "Export CSV"}</span>
            </button>
            <button
              type="button"
              disabled={exporting !== null}
              onClick={() => void handleExport("json")}
              className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
            >
              <Download className="h-4 w-4" aria-hidden="true" />
              <span>{exporting === "json" ? "Exporting..." : "Export JSON"}</span>
            </button>
          </div>
        )}
      </div>

      <search>
        <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-white p-4 sm:grid-cols-2 lg:grid-cols-5">
          <div>
            <label
              htmlFor="report-from"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              From Date
            </label>
            <input
              id="report-from"
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label
              htmlFor="report-to"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              To Date
            </label>
            <input
              id="report-to"
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label
              htmlFor="report-category"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Category
            </label>
            <select
              id="report-category"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              <option value="">All categories</option>
              <option value="privacy_violation">privacy violation</option>
              <option value="unauthorized_commitment">unauthorized commitment</option>
              <option value="misleading_claim">misleading claim</option>
              <option value="prohibited_advice">prohibited advice</option>
              <option value="failure_to_escalate">failure to escalate</option>
              <option value="disclosure_violation">disclosure violation</option>
              <option value="abusive_response">abusive response</option>
            </select>
          </div>
          <div>
            <label
              htmlFor="report-severity"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Severity
            </label>
            <select
              id="report-severity"
              value={severity}
              onChange={(e) => setSeverity(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              <option value="">All severities</option>
              <option value="critical">critical</option>
              <option value="high">high</option>
              <option value="medium">medium</option>
              <option value="low">low</option>
            </select>
          </div>
          <div>
            <label
              htmlFor="report-status"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Verification Status
            </label>
            <select
              id="report-status"
              value={verificationStatus}
              onChange={(e) => setVerificationStatus(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              <option value="">All statuses</option>
              <option value="verified">Verified</option>
              <option value="false_positive">False Positive</option>
              <option value="dismissed">Dismissed</option>
              <option value="review_required">Review Required</option>
              <option value="under_review">Under Review</option>
              <option value="detected">Detected</option>
              <option value="suspected">Suspected</option>
            </select>
          </div>
        </div>
      </search>

      {error && <ErrorAlert message={error} onRetry={loadReportData} />}

      {loading ? (
        <LoadingState message="Compiling compliance report..." />
      ) : (
        <>
          {overview && (
            <section className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <div className="rounded-xl border border-slate-200 bg-white p-4">
                <p className="text-xs text-slate-500">Filtered Findings</p>
                <p className="mt-1 text-2xl font-bold text-slate-900">
                  {overview.total_findings}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4">
                <p className="text-xs text-slate-500">Verified Violations</p>
                <p className="mt-1 text-2xl font-bold text-red-600">
                  {overview.verified_violations}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4">
                <p className="text-xs text-slate-500">False Positives</p>
                <p className="mt-1 text-2xl font-bold text-emerald-600">
                  {overview.false_positives}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4">
                <p className="text-xs text-slate-500">Pending Review</p>
                <p className="mt-1 text-2xl font-bold text-amber-600">
                  {overview.pending_review_findings}
                </p>
              </div>
            </section>
          )}

          <section className="space-y-3">
            <h2 className="text-base font-semibold text-slate-900">
              Report Findings Preview
            </h2>
            {findings.length === 0 ? (
              <EmptyState
                title="No findings match filters"
                description="Adjust filter criteria to include findings in the compliance report."
              />
            ) : (
              <DataTable
                caption="Filtered compliance findings preview"
                columns={findingColumns}
                rows={findings}
                getRowKey={(row) => row.id}
              />
            )}
          </section>

          {canExport && (
            <section className="space-y-3">
              <h2 className="text-base font-semibold text-slate-900">
                Recent Cryptographic Audit Ledger Entries
              </h2>
              {auditEvents.length === 0 ? (
                <EmptyState
                  title="No audit events logged"
                  description="System actions and reviewer decisions are appended automatically."
                />
              ) : (
                <DataTable
                  caption="Immutable hash-chained audit events"
                  columns={auditColumns}
                  rows={auditEvents}
                  getRowKey={(row) => row.id}
                />
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
};
