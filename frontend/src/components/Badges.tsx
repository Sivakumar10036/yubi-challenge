import React from "react";

const badgeBase =
  "inline-flex items-center rounded-md px-2 py-0.5 text-xs font-semibold capitalize border";

export const SeverityBadge: React.FC<{ severity: string }> = ({ severity }) => {
  const normalized = severity.toLowerCase();
  const styles: Record<string, string> = {
    critical: "bg-red-50 text-red-700 border-red-200",
    high: "bg-orange-50 text-orange-700 border-orange-200",
    medium: "bg-amber-50 text-amber-800 border-amber-200",
    low: "bg-slate-100 text-slate-700 border-slate-200",
  };
  return (
    <span className={`${badgeBase} ${styles[normalized] ?? "bg-slate-100 text-slate-700 border-slate-200"}`}>
      {normalized}
    </span>
  );
};

export const StatusBadge: React.FC<{ status: string }> = ({ status }) => {
  const normalized = status.toLowerCase();
  const label = normalized.replace(/_/g, " ");
  const styles: Record<string, string> = {
    verified: "bg-red-50 text-red-700 border-red-200",
    detected: "bg-blue-50 text-blue-700 border-blue-200",
    suspected: "bg-amber-50 text-amber-800 border-amber-200",
    review_required: "bg-indigo-50 text-indigo-700 border-indigo-200",
    under_review: "bg-amber-50 text-amber-800 border-amber-200",
    false_positive: "bg-emerald-50 text-emerald-700 border-emerald-200",
    dismissed: "bg-slate-100 text-slate-600 border-slate-200",
    analyzed: "bg-emerald-50 text-emerald-700 border-emerald-200",
    completed: "bg-emerald-50 text-emerald-700 border-emerald-200",
    analyzing: "bg-blue-50 text-blue-700 border-blue-200",
    running: "bg-blue-50 text-blue-700 border-blue-200",
    pending: "bg-amber-50 text-amber-800 border-amber-200",
    queued: "bg-amber-50 text-amber-800 border-amber-200",
    failed: "bg-red-50 text-red-700 border-red-200",
    active: "bg-emerald-50 text-emerald-700 border-emerald-200",
    inactive: "bg-slate-100 text-slate-600 border-slate-200",
  };
  return (
    <span className={`${badgeBase} ${styles[normalized] ?? "bg-slate-100 text-slate-700 border-slate-200"}`}>
      {label}
    </span>
  );
};

export const MethodBadge: React.FC<{ method: string }> = ({ method }) => {
  const normalized = method.toLowerCase();
  const styles: Record<string, string> = {
    deterministic: "bg-indigo-50 text-indigo-700 border-indigo-200",
    ai_semantic: "bg-purple-50 text-purple-700 border-purple-200",
    hybrid: "bg-teal-50 text-teal-700 border-teal-200",
  };
  return (
    <span className={`${badgeBase} ${styles[normalized] ?? "bg-slate-100 text-slate-700 border-slate-200"}`}>
      {normalized}
    </span>
  );
};
