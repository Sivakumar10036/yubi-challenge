import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Bot, Play, ShieldCheck } from "lucide-react";
import {
  analyzeConversation,
  evaluateConversation,
  getConversation,
} from "../api/conversations";
import { listFindings } from "../api/findings";
import { extractErrorMessage } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { MethodBadge, SeverityBadge, StatusBadge } from "../components/Badges";
import { EmptyState, ErrorAlert, LoadingState } from "../components/States";
import type { ConversationDetailRead, FindingRead } from "../types/api";

export const ConversationDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const { user } = useAuth();
  const canEvaluate = user?.role === "admin" || user?.role === "auditor";

  const [conversation, setConversation] = useState<ConversationDetailRead | null>(null);
  const [findings, setFindings] = useState<FindingRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [runningMode, setRunningMode] = useState<"deterministic" | "hybrid" | null>(null);

  const loadDetail = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    try {
      const [conv, findingPage] = await Promise.all([
        getConversation(id),
        listFindings({ conversation_id: id, page: 1, page_size: 50 }),
      ]);
      setConversation(conv);
      setFindings(findingPage.items);
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to load conversation details."));
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail]);

  const evidenceTurnNumbers = useMemo(() => {
    const nums = new Set<number>();
    for (const f of findings) {
      for (const ev of f.evidence_references) {
        nums.add(ev.turn_number);
      }
    }
    return nums;
  }, [findings]);

  const handleEvaluateDeterministic = async () => {
    if (!id) return;
    setRunningMode("deterministic");
    setActionMsg(null);
    setError(null);
    try {
      const res = await evaluateConversation(id);
      setActionMsg(
        `Deterministic evaluation completed (${res.findings_count} finding${
          res.findings_count === 1 ? "" : "s"
        }${res.idempotent_replay ? ", idempotent replay" : ""}).`
      );
      await loadDetail();
    } catch (err) {
      setError(extractErrorMessage(err, "Deterministic evaluation failed."));
    } finally {
      setRunningMode(null);
    }
  };

  const handleAnalyzeHybrid = async () => {
    if (!id) return;
    setRunningMode("hybrid");
    setActionMsg(null);
    setError(null);
    try {
      const res = await analyzeConversation(id, { enable_ai: true });
      setActionMsg(
        `Hybrid analysis completed (${res.findings_count} total findings, AI status: ${res.ai_status}).`
      );
      await loadDetail();
    } catch (err) {
      setError(extractErrorMessage(err, "Hybrid analysis failed."));
    } finally {
      setRunningMode(null);
    }
  };

  if (loading) return <LoadingState message="Loading conversation transcript..." />;
  if (error && !conversation) return <ErrorAlert message={error} onRetry={loadDetail} />;
  if (!conversation) {
    return (
      <EmptyState
        title="Conversation not found"
        description="The requested conversation could not be located."
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link
            to="/conversations"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-600 hover:text-slate-900"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Back to Conversations</span>
          </Link>
          <div className="mt-2 flex flex-wrap items-center gap-3">
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">
              {conversation.external_conversation_id}
            </h1>
            <StatusBadge status={conversation.status} />
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Source: {conversation.source_system} · {conversation.turn_count} turns ·
            Received {new Date(conversation.received_at).toLocaleString()}
          </p>
        </div>

        {canEvaluate && (
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              disabled={runningMode !== null}
              onClick={handleEvaluateDeterministic}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
            >
              <Play className="h-4 w-4" aria-hidden="true" />
              <span>
                {runningMode === "deterministic"
                  ? "Running Rules..."
                  : "Run Deterministic Rules"}
              </span>
            </button>
            <button
              type="button"
              disabled={runningMode !== null}
              onClick={handleAnalyzeHybrid}
              className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
            >
              <Bot className="h-4 w-4" aria-hidden="true" />
              <span>
                {runningMode === "hybrid"
                  ? "Running Hybrid AI..."
                  : "Run Hybrid AI Analysis"}
              </span>
            </button>
          </div>
        )}
      </div>

      {error && <ErrorAlert message={error} />}
      {actionMsg && (
        <div
          role="status"
          aria-live="polite"
          className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800"
        >
          {actionMsg}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Transcript Turns */}
        <section className="lg:col-span-2 rounded-xl border border-slate-200 bg-white p-5 space-y-4">
          <h2 className="text-base font-semibold text-slate-900">
            Conversation Transcript
          </h2>
          <ol className="space-y-3">
            {conversation.turns.map((turn) => {
              const flagged = evidenceTurnNumbers.has(turn.turn_number);
              return (
                <li
                  key={turn.id}
                  className={`rounded-xl border p-4 ${
                    flagged
                      ? "border-red-300 bg-red-50/70"
                      : turn.speaker === "agent"
                      ? "border-slate-200 bg-slate-50"
                      : "border-slate-200 bg-white"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold uppercase tracking-wide text-slate-700">
                        Turn {turn.turn_number} · {turn.speaker}
                      </span>
                      {flagged && (
                        <span className="rounded bg-red-100 px-2 py-0.5 text-[11px] font-semibold text-red-700">
                          Evidence Cited
                        </span>
                      )}
                    </div>
                    {turn.timestamp && (
                      <span className="text-slate-400">
                        {new Date(turn.timestamp).toLocaleTimeString()}
                      </span>
                    )}
                  </div>
                  <p className="mt-2 text-sm leading-relaxed text-slate-800">
                    {turn.text}
                  </p>
                </li>
              );
            })}
          </ol>
        </section>

        {/* Associated Findings */}
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">
              Detected Findings ({findings.length})
            </h2>
            <ShieldCheck className="h-4 w-4 text-slate-400" aria-hidden="true" />
          </div>
          {findings.length === 0 ? (
            <EmptyState
              title="No findings detected"
              description="No policy violations have been recorded for this conversation."
            />
          ) : (
            <ul className="space-y-3">
              {findings.map((finding) => (
                <li
                  key={finding.id}
                  className="rounded-xl border border-slate-200 p-3.5 hover:border-blue-300 transition-colors"
                >
                  <div className="flex flex-wrap items-center gap-1.5">
                    <SeverityBadge severity={finding.severity} />
                    <StatusBadge status={finding.status} />
                    <MethodBadge method={finding.detection_method} />
                  </div>
                  <p className="mt-2 text-sm font-semibold text-slate-900">
                    {finding.policy_name ?? finding.rule_id}
                  </p>
                  <p className="mt-1 text-xs text-slate-600 line-clamp-3">
                    {finding.reason}
                  </p>
                  <div className="mt-3 flex items-center justify-between text-xs">
                    <span className="text-slate-400">
                      {finding.evidence_references.length} evidence ref(s)
                    </span>
                    <Link
                      to={`/findings/${finding.id}`}
                      className="font-semibold text-blue-600 hover:underline"
                    >
                      Inspect Finding
                    </Link>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
};
