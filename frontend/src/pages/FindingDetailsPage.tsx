import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, ClipboardCheck, Shield } from "lucide-react";
import { getFindingAuditEvents } from "../api/audit";
import { getReviewContext } from "../api/reviews";
import { extractErrorMessage } from "../api/client";
import { MethodBadge, SeverityBadge, StatusBadge } from "../components/Badges";
import { EmptyState, ErrorAlert, LoadingState } from "../components/States";
import type { AuditEventRead, ReviewContextRead } from "../types/api";

export const FindingDetailsPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();

  const [context, setContext] = useState<ReviewContextRead | null>(null);
  const [auditEvents, setAuditEvents] = useState<AuditEventRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadFinding = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    try {
      const [ctx, events] = await Promise.all([
        getReviewContext(id),
        getFindingAuditEvents(id),
      ]);
      setContext(ctx);
      setAuditEvents(events);
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to load finding details."));
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void loadFinding();
  }, [loadFinding]);

  if (loading) return <LoadingState message="Loading finding dossier..." />;
  if (error) return <ErrorAlert message={error} onRetry={loadFinding} />;
  if (!context) {
    return (
      <EmptyState
        title="Finding not found"
        description="The requested finding record could not be loaded."
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link
            to="/findings"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-600 hover:text-slate-900"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Back to Findings</span>
          </Link>
          <div className="mt-2 flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">
              {context.policy.policy_name}
            </h1>
            <SeverityBadge severity={context.severity} />
            <StatusBadge status={context.status} />
            <MethodBadge method={context.detection_method} />
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Conversation{" "}
            <Link
              to={`/conversations/${context.conversation_id}`}
              className="font-semibold text-blue-600 hover:underline"
            >
              {context.external_conversation_id}
            </Link>{" "}
            · Policy {context.policy.policy_code} (v{context.policy.version_number})
          </p>
        </div>

        <Link
          to={`/reviews?finding=${context.finding_id}`}
          className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700"
        >
          <ClipboardCheck className="h-4 w-4" aria-hidden="true" />
          <span>Review in Human Queue</span>
        </Link>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Transcript & Evidence Highlights */}
        <section className="lg:col-span-2 space-y-6">
          <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
            <h2 className="text-base font-semibold text-slate-900">
              Automated Explanation &amp; Confidence
            </h2>
            <p className="text-sm leading-relaxed text-slate-700">
              {context.automated_explanation}
            </p>
            <dl className="grid grid-cols-2 gap-4 border-t border-slate-100 pt-3 text-xs sm:grid-cols-4">
              <div>
                <dt className="text-slate-500">Rule ID</dt>
                <dd className="mt-0.5 font-semibold text-slate-900">{context.rule_id}</dd>
              </div>
              <div>
                <dt className="text-slate-500">Confidence</dt>
                <dd className="mt-0.5 font-semibold text-slate-900">
                  {context.confidence !== null
                    ? `${Math.round(context.confidence * 100)}%`
                    : "100% (Rule)"}
                </dd>
              </div>
              <div>
                <dt className="text-slate-500">Model</dt>
                <dd className="mt-0.5 font-semibold text-slate-900">
                  {context.model_name ?? "Deterministic Engine"}
                </dd>
              </div>
              <div>
                <dt className="text-slate-500">Version Lock</dt>
                <dd className="mt-0.5 font-semibold text-slate-900">
                  #{context.version_lock}
                </dd>
              </div>
            </dl>
            {context.uncertainty_reason && (
              <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">
                <strong>Uncertainty note:</strong> {context.uncertainty_reason}
              </p>
            )}
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
            <h2 className="text-base font-semibold text-slate-900">
              Conversation Context (Cited Turns Highlighted)
            </h2>
            <ol className="space-y-3">
              {context.conversation_turns.map((turn) => (
                <li
                  key={turn.id}
                  className={`rounded-xl border p-3.5 ${
                    turn.is_evidence
                      ? "border-red-300 bg-red-50/70"
                      : "border-slate-200 bg-slate-50/60"
                  }`}
                >
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold uppercase text-slate-700">
                      Turn {turn.turn_number} · {turn.speaker}
                    </span>
                    {turn.is_evidence && (
                      <span className="rounded bg-red-100 px-2 py-0.5 font-semibold text-red-700">
                        Cited Evidence
                      </span>
                    )}
                  </div>
                  <p className="mt-1.5 text-sm text-slate-800">{turn.text}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* Policy Snapshot, Review Actions & Audit Trail */}
        <aside className="space-y-6">
          <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
            <div className="flex items-center gap-2">
              <Shield className="h-4 w-4 text-blue-600" aria-hidden="true" />
              <h2 className="text-base font-semibold text-slate-900">
                Policy Snapshot (v{context.policy.version_number})
              </h2>
            </div>
            <p className="text-xs text-slate-600">{context.policy.description}</p>
            <div className="rounded-lg bg-slate-900 p-3 text-xs text-slate-100 overflow-x-auto">
              <pre>{JSON.stringify(context.policy.rule_configuration, null, 2)}</pre>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
            <h2 className="text-base font-semibold text-slate-900">
              Human Review Actions
            </h2>
            {context.review_actions.length === 0 ? (
              <p className="text-xs text-slate-500">No reviewer actions recorded yet.</p>
            ) : (
              <ul className="space-y-2.5 text-xs">
                {context.review_actions.map((act) => (
                  <li key={act.id} className="rounded-lg border border-slate-200 p-3">
                    <div className="flex items-center justify-between font-semibold text-slate-900">
                      <span>{act.action}</span>
                      <span className="text-slate-400">
                        {new Date(act.created_at).toLocaleString()}
                      </span>
                    </div>
                    <p className="mt-1 text-slate-600">
                      {act.previous_status} → {act.new_status} by{" "}
                      {act.reviewer_name ?? "System"}
                    </p>
                    {act.comment && (
                      <p className="mt-1 italic text-slate-500">"{act.comment}"</p>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
            <h2 className="text-base font-semibold text-slate-900">
              Immutable Audit Trail ({auditEvents.length})
            </h2>
            {auditEvents.length === 0 ? (
              <p className="text-xs text-slate-500">No audit events recorded.</p>
            ) : (
              <ul className="space-y-2.5 text-xs">
                {auditEvents.map((ev) => (
                  <li key={ev.id} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                    <div className="flex items-center justify-between font-semibold text-slate-800">
                      <span>
                        #{ev.sequence_number} · {ev.event_type}
                      </span>
                    </div>
                    <p className="mt-1 text-slate-500">
                      Actor: {ev.actor_email ?? "System"}
                    </p>
                    <p className="mt-1 truncate font-mono text-[11px] text-slate-400">
                      Hash: {ev.event_hash}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
};
