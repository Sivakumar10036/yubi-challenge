import React, { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { CheckCircle2, Play, RotateCcw, ShieldX, UserCheck, XCircle } from "lucide-react";
import {
  assignReviewer,
  getReviewContext,
  listReviews,
  releaseReview,
  reopenReview,
  startReview,
  submitReviewDecision,
} from "../api/reviews";
import { extractErrorMessage } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { MethodBadge, SeverityBadge, StatusBadge } from "../components/Badges";
import { ModalDialog } from "../components/ModalDialog";
import { EmptyState, ErrorAlert, LoadingState } from "../components/States";
import type { ReviewContextRead, ReviewQueueItemRead } from "../types/api";

export const HumanReviewQueuePage: React.FC = () => {
  const { user } = useAuth();
  const [searchParams] = useSearchParams();
  const initialFindingId = searchParams.get("finding");

  const isAdmin = user?.role === "admin";
  const canDecide = user?.role === "admin" || user?.role === "reviewer";

  const [queue, setQueue] = useState<ReviewQueueItemRead[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [assignedToMe, setAssignedToMe] = useState(false);
  const [loadingQueue, setLoadingQueue] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionBanner, setActionBanner] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(initialFindingId);
  const [context, setContext] = useState<ReviewContextRead | null>(null);
  const [loadingContext, setLoadingContext] = useState(false);

  const [comment, setComment] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // Assign modal (Admin)
  const [assignOpen, setAssignOpen] = useState(false);
  const [assignReviewerId, setAssignReviewerId] = useState(user?.id ?? "");
  const [assignComment, setAssignComment] = useState("");

  const loadQueue = useCallback(async () => {
    setLoadingQueue(true);
    setError(null);
    try {
      const res = await listReviews({
        page: 1,
        page_size: 30,
        status: statusFilter || undefined,
        assigned_to_me: assignedToMe || undefined,
        sort_by: "priority",
        sort_order: "desc",
      });
      setQueue(res.items);
      if (!selectedId && res.items.length > 0) {
        setSelectedId(res.items[0].finding_id);
      }
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to load human review queue."));
    } finally {
      setLoadingQueue(false);
    }
  }, [statusFilter, assignedToMe, selectedId]);

  const loadContext = useCallback(async (findingId: string) => {
    setLoadingContext(true);
    try {
      const ctx = await getReviewContext(findingId);
      setContext(ctx);
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to load finding inspection context."));
    } finally {
      setLoadingContext(false);
    }
  }, []);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  useEffect(() => {
    if (selectedId) {
      void loadContext(selectedId);
    } else {
      setContext(null);
    }
  }, [selectedId, loadContext]);

  const refreshSelected = async (message: string) => {
    setActionBanner(message);
    setComment("");
    await loadQueue();
    if (selectedId) {
      await loadContext(selectedId);
    }
  };

  const handleStartReview = async () => {
    if (!context) return;
    setSubmitting(true);
    setError(null);
    try {
      await startReview(context.finding_id, context.version_lock);
      await refreshSelected("Finding claimed and moved to In Review.");
    } catch (err) {
      setError(extractErrorMessage(err, "Could not start review."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleRelease = async () => {
    if (!context) return;
    setSubmitting(true);
    setError(null);
    try {
      await releaseReview(context.finding_id, comment.trim() || undefined);
      await refreshSelected("Finding released back to the unassigned queue.");
    } catch (err) {
      setError(extractErrorMessage(err, "Could not release finding."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleDecision = async (
    action: "VERIFY" | "MARK_FALSE_POSITIVE" | "DISMISS"
  ) => {
    if (!context) return;
    if (comment.trim().length < 5) {
      setError("Please enter a review rationale comment (minimum 5 characters).");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await submitReviewDecision(context.finding_id, {
        action,
        comment: comment.trim(),
        expected_version_lock: context.version_lock,
      });
      await refreshSelected(`Decision "${action}" recorded and appended to audit chain.`);
    } catch (err) {
      setError(extractErrorMessage(err, "Could not submit review decision."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleReopen = async () => {
    if (!context) return;
    if (comment.trim().length < 5) {
      setError("Provide a reopen reason in the comment box (minimum 5 characters).");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await reopenReview(context.finding_id, {
        reason: comment.trim(),
        expected_version_lock: context.version_lock,
      });
      await refreshSelected("Finding reopened for re-verification.");
    } catch (err) {
      setError(extractErrorMessage(err, "Could not reopen finding."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleAssignSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!context || !assignReviewerId.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      await assignReviewer(
        context.finding_id,
        assignReviewerId.trim(),
        assignComment.trim() || undefined
      );
      setAssignOpen(false);
      await refreshSelected("Reviewer assigned.");
    } catch (err) {
      setError(extractErrorMessage(err, "Could not assign reviewer."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          Human Review Queue
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Verify AI and deterministic findings against transcript evidence with optimistic concurrency locking.
        </p>
      </div>

      <search>
        <div className="flex flex-wrap items-center gap-4 rounded-xl border border-slate-200 bg-white p-4">
          <div className="w-48">
            <label
              htmlFor="review-status-filter"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Queue Status
            </label>
            <select
              id="review-status-filter"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              <option value="">All active &amp; resolved</option>
              <option value="detected">Detected</option>
              <option value="suspected">Suspected</option>
              <option value="review_required">Review Required</option>
              <option value="under_review">Under Review</option>
              <option value="verified">Verified</option>
              <option value="false_positive">False Positive</option>
              <option value="dismissed">Dismissed</option>
            </select>
          </div>

          <label className="mt-5 inline-flex items-center gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={assignedToMe}
              onChange={(e) => setAssignedToMe(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-blue-600"
            />
            <span>Assigned to me</span>
          </label>
        </div>
      </search>

      {error && <ErrorAlert message={error} onRetry={loadQueue} />}
      {actionBanner && (
        <div
          role="status"
          aria-live="polite"
          className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800"
        >
          {actionBanner}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Queue List */}
        <section className="lg:col-span-5 rounded-xl border border-slate-200 bg-white p-4 space-y-3 max-h-[75vh] overflow-y-auto">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
            Findings Queue ({queue.length})
          </h2>
          {loadingQueue ? (
            <LoadingState message="Loading queue..." />
          ) : queue.length === 0 ? (
            <EmptyState
              title="Queue is empty"
              description="No findings match the current queue filters."
            />
          ) : (
            <ul className="space-y-2.5">
              {queue.map((item) => {
                const selected = item.finding_id === selectedId;
                return (
                  <li key={item.finding_id}>
                    <button
                      type="button"
                      onClick={() => setSelectedId(item.finding_id)}
                      className={`w-full text-left rounded-xl border p-3.5 transition-colors ${
                        selected
                          ? "border-blue-600 bg-blue-50/50"
                          : "border-slate-200 hover:bg-slate-50"
                      }`}
                    >
                      <div className="flex flex-wrap items-center gap-1.5">
                        <SeverityBadge severity={item.severity} />
                        <StatusBadge status={item.status} />
                        <MethodBadge method={item.detection_method} />
                      </div>
                      <p className="mt-2 text-sm font-semibold text-slate-900">
                        {item.policy_name ?? item.rule_id}
                      </p>
                      <p className="mt-1 text-xs text-slate-600 line-clamp-2">
                        {item.reason}
                      </p>
                      <p className="mt-2 text-[11px] text-slate-500">
                        {item.external_conversation_id} ·{" "}
                        {item.assigned_reviewer_name
                          ? `Assigned to ${item.assigned_reviewer_name}`
                          : "Unassigned"}
                      </p>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        {/* Inspection & Decision Panel */}
        <section className="lg:col-span-7 rounded-xl border border-slate-200 bg-white p-5 space-y-5">
          {loadingContext ? (
            <LoadingState message="Loading evidence context..." />
          ) : !context ? (
            <EmptyState
              title="Select a finding to inspect"
              description="Choose any finding from the queue on the left to review its cited turns and submit a verification decision."
            />
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 pb-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <SeverityBadge severity={context.severity} />
                    <StatusBadge status={context.status} />
                    <MethodBadge method={context.detection_method} />
                  </div>
                  <h2 className="mt-2 text-lg font-bold text-slate-900">
                    {context.policy.policy_name} ({context.policy.policy_code} v
                    {context.policy.version_number})
                  </h2>
                  <p className="mt-1 text-xs text-slate-500">
                    Call {context.external_conversation_id} · Lock v{context.version_lock} ·{" "}
                    {context.assigned_reviewer_name
                      ? `Reviewer: ${context.assigned_reviewer_name}`
                      : "Unassigned"}
                  </p>
                </div>

                {isAdmin && (
                  <button
                    type="button"
                    onClick={() => {
                      setAssignReviewerId(user?.id ?? "");
                      setAssignComment("");
                      setAssignOpen(true);
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Assign Reviewer</span>
                  </button>
                )}
              </div>

              <div className="rounded-xl bg-slate-50 p-4 text-sm text-slate-700 space-y-2">
                <p className="font-semibold text-slate-900">Automated Explanation</p>
                <p>{context.automated_explanation}</p>
                {context.recommended_review_action && (
                  <p className="text-xs text-slate-500">
                    Recommended action:{" "}
                    <span className="font-semibold">{context.recommended_review_action}</span>
                  </p>
                )}
              </div>

              <div className="space-y-2.5 max-h-64 overflow-y-auto pr-1">
                <h3 className="text-sm font-semibold text-slate-900">
                  Transcript Evidence
                </h3>
                {context.conversation_turns.map((t) => (
                  <div
                    key={t.id}
                    className={`rounded-lg border p-3 text-sm ${
                      t.is_evidence
                        ? "border-red-300 bg-red-50/70"
                        : "border-slate-200 bg-white"
                    }`}
                  >
                    <p className="text-xs font-semibold uppercase text-slate-500">
                      Turn {t.turn_number} · {t.speaker}{" "}
                      {t.is_evidence ? "· Cited Evidence" : ""}
                    </p>
                    <p className="mt-1 text-slate-800">{t.text}</p>
                  </div>
                ))}
              </div>

              {canDecide ? (
                <div className="border-t border-slate-200 pt-4 space-y-3">
                  <label
                    htmlFor="review-rationale"
                    className="block text-sm font-medium text-slate-700"
                  >
                    Verification Rationale / Reviewer Comment
                  </label>
                  <textarea
                    id="review-rationale"
                    rows={3}
                    value={comment}
                    onChange={(e) => setComment(e.target.value)}
                    placeholder="Explain verification evidence, policy applicability, or false positive justification..."
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-600 focus:outline-none"
                  />

                  <div className="flex flex-wrap items-center gap-2.5">
                    {(context.status === "detected" ||
                      context.status === "suspected" ||
                      context.status === "review_required" ||
                      !context.assigned_reviewer_id) && (
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => void handleStartReview()}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
                      >
                        <Play className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Claim &amp; Start Review</span>
                      </button>
                    )}

                    {(context.status === "detected" ||
                      context.status === "suspected" ||
                      context.status === "review_required" ||
                      context.status === "under_review") && (
                      <>
                        <button
                          type="button"
                          disabled={submitting}
                          onClick={() => void handleDecision("VERIFY")}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-red-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-red-700 disabled:opacity-60"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Verify Violation</span>
                        </button>
                        <button
                          type="button"
                          disabled={submitting}
                          onClick={() => void handleDecision("MARK_FALSE_POSITIVE")}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
                        >
                          <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>False Positive</span>
                        </button>
                        <button
                          type="button"
                          disabled={submitting}
                          onClick={() => void handleDecision("DISMISS")}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                        >
                          <ShieldX className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Dismiss</span>
                        </button>
                        {context.assigned_reviewer_id && (
                          <button
                            type="button"
                            disabled={submitting}
                            onClick={() => void handleRelease()}
                            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50"
                          >
                            Release Claim
                          </button>
                        )}
                      </>
                    )}

                    {(context.status === "verified" ||
                      context.status === "false_positive" ||
                      context.status === "dismissed") && (
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => void handleReopen()}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3.5 py-2 text-xs font-semibold text-amber-800 hover:bg-amber-100 disabled:opacity-60"
                      >
                        <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Reopen for Review</span>
                      </button>
                    )}
                  </div>
                </div>
              ) : (
                <p className="rounded-lg bg-slate-100 px-3 py-2 text-xs text-slate-600">
                  Auditor role is read-only in the Human Review Queue. Sign in as a Reviewer or Administrator to submit decisions.
                </p>
              )}
            </>
          )}
        </section>
      </div>

      <ModalDialog
        open={assignOpen}
        onClose={() => setAssignOpen(false)}
        title="Assign Reviewer"
        description="Assign this finding to a specific Reviewer user UUID (defaults to your current Admin ID)."
      >
        <form onSubmit={handleAssignSubmit} className="space-y-4">
          <div>
            <label
              htmlFor="assign-reviewer-id"
              className="block text-sm font-medium text-slate-700"
            >
              Reviewer User ID (UUID)
            </label>
            <input
              id="assign-reviewer-id"
              type="text"
              required
              value={assignReviewerId}
              onChange={(e) => setAssignReviewerId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
            />
          </div>
          <div>
            <label
              htmlFor="assign-note"
              className="block text-sm font-medium text-slate-700"
            >
              Assignment Note (Optional)
            </label>
            <input
              id="assign-note"
              type="text"
              value={assignComment}
              onChange={(e) => setAssignComment(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={() => setAssignOpen(false)}
              className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white"
            >
              Assign
            </button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
};
