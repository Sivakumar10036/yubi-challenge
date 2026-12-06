import React, { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { listFindings } from "../api/findings";
import { extractErrorMessage } from "../api/client";
import { MethodBadge, SeverityBadge, StatusBadge } from "../components/Badges";
import { DataTable, type TableColumn } from "../components/DataTable";
import { EmptyState, ErrorAlert, LoadingState } from "../components/States";
import type { FindingRead } from "../types/api";

export const FindingExplorerPage: React.FC = () => {
  const navigate = useNavigate();

  const [items, setItems] = useState<FindingRead[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [page, setPage] = useState(1);

  const [severity, setSeverity] = useState("");
  const [status, setStatus] = useState("");
  const [method, setMethod] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadFindings = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listFindings({
        page,
        page_size: 15,
        severity: severity || undefined,
        status: status || undefined,
        detection_method: method || undefined,
      });
      setItems(res.items);
      setTotal(res.total);
      setTotalPages(Math.max(1, res.total_pages));
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to load findings."));
    } finally {
      setLoading(false);
    }
  }, [page, severity, status, method]);

  useEffect(() => {
    void loadFindings();
  }, [loadFindings]);

  const columns: TableColumn<FindingRead>[] = [
    {
      key: "policy",
      header: "Policy / Rule",
      render: (row) => (
        <div>
          <Link
            to={`/findings/${row.id}`}
            onClick={(e) => e.stopPropagation()}
            className="font-semibold text-blue-600 hover:underline"
          >
            {row.policy_name ?? row.rule_id}
          </Link>
          <p className="text-xs text-slate-500">
            {row.policy_code ?? row.rule_id} · v{row.policy_version_number ?? 1}
          </p>
        </div>
      ),
    },
    {
      key: "severity",
      header: "Severity",
      render: (row) => <SeverityBadge severity={row.severity} />,
    },
    {
      key: "status",
      header: "Verification Status",
      render: (row) => <StatusBadge status={row.status} />,
    },
    {
      key: "method",
      header: "Method",
      render: (row) => <MethodBadge method={row.detection_method} />,
    },
    {
      key: "confidence",
      header: "Confidence",
      render: (row) => (
        <span className="text-slate-700">
          {row.confidence !== null ? `${Math.round(row.confidence * 100)}%` : "Deterministic"}
        </span>
      ),
    },
    {
      key: "evidence",
      header: "Evidence",
      render: (row) => (
        <span className="text-xs text-slate-600">
          {row.evidence_references.length > 0
            ? `Turn ${row.evidence_references[0].turn_number}: "${row.evidence_references[0].evidence_text.slice(0, 48)}..."`
            : "None attached"}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          Finding Explorer
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Filter detected policy violations across deterministic and semantic AI evaluations.
        </p>
      </div>

      <search>
        <div className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-white p-4">
          <div className="w-44">
            <label
              htmlFor="finding-severity"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Severity
            </label>
            <select
              id="finding-severity"
              value={severity}
              onChange={(e) => {
                setSeverity(e.target.value);
                setPage(1);
              }}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              <option value="">All severities</option>
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </div>

          <div className="w-48">
            <label
              htmlFor="finding-status"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Status
            </label>
            <select
              id="finding-status"
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setPage(1);
              }}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              <option value="">All statuses</option>
              <option value="detected">Detected</option>
              <option value="suspected">Suspected</option>
              <option value="review_required">Review Required</option>
              <option value="under_review">Under Review</option>
              <option value="verified">Verified</option>
              <option value="false_positive">False Positive</option>
              <option value="dismissed">Dismissed</option>
            </select>
          </div>

          <div className="w-44">
            <label
              htmlFor="finding-method"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Detection Method
            </label>
            <select
              id="finding-method"
              value={method}
              onChange={(e) => {
                setMethod(e.target.value);
                setPage(1);
              }}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              <option value="">All methods</option>
              <option value="deterministic">Deterministic</option>
              <option value="AI_SEMANTIC">AI Semantic</option>
              <option value="hybrid">Hybrid</option>
            </select>
          </div>
        </div>
      </search>

      {error && <ErrorAlert message={error} onRetry={loadFindings} />}

      {loading ? (
        <LoadingState message="Loading findings..." />
      ) : items.length === 0 ? (
        <EmptyState
          title="No findings match these filters"
          description="Clear filters or analyze conversations to generate compliance findings."
        />
      ) : (
        <>
          <DataTable
            caption="Detected compliance findings"
            columns={columns}
            rows={items}
            getRowKey={(row) => row.id}
            onRowClick={(row) => navigate(`/findings/${row.id}`)}
          />
          <div className="flex items-center justify-between text-sm text-slate-600">
            <p>
              Showing page {page} of {totalPages} ({total} findings)
            </p>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 disabled:opacity-50"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 disabled:opacity-50"
              >
                Next
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
