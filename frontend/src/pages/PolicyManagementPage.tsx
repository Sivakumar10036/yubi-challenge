import React, { useCallback, useEffect, useState } from "react";
import { History, Pencil, Plus, Power } from "lucide-react";
import {
  createPolicy,
  getPolicyVersions,
  listPolicies,
  updatePolicy,
} from "../api/policies";
import { extractErrorMessage } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { SeverityBadge, StatusBadge } from "../components/Badges";
import { DataTable, type TableColumn } from "../components/DataTable";
import { ModalDialog } from "../components/ModalDialog";
import { EmptyState, ErrorAlert, LoadingState } from "../components/States";
import type { PolicyRead, PolicyVersionRead, Severity } from "../types/api";

const RULE_IDS = [
  "privacy_sensitive_disclosure",
  "unauthorized_commitment",
  "unsupported_claim",
  "prohibited_advice",
  "failure_to_escalate",
  "required_disclosure",
  "abusive_agent_response",
];

const CATEGORIES = [
  "privacy_violation",
  "unauthorized_commitment",
  "misleading_claim",
  "prohibited_advice",
  "failure_to_escalate",
  "disclosure_violation",
  "abusive_response",
];

export const PolicyManagementPage: React.FC = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";

  const [policies, setPolicies] = useState<PolicyRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  // Form modal (create or edit)
  const [formOpen, setFormOpen] = useState(false);
  const [editingPolicy, setEditingPolicy] = useState<PolicyRead | null>(null);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState("privacy_violation");
  const [severity, setSeverity] = useState<Severity>("high");
  const [ruleId, setRuleId] = useState(RULE_IDS[0]);
  const [ruleConfigText, setRuleConfigText] = useState('{\n  "speaker": "agent"\n}');
  const [isActive, setIsActive] = useState(true);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Version history modal
  const [versionsOpen, setVersionsOpen] = useState(false);
  const [versionTarget, setVersionTarget] = useState<PolicyRead | null>(null);
  const [versions, setVersions] = useState<PolicyVersionRead[]>([]);
  const [loadingVersions, setLoadingVersions] = useState(false);

  const loadPolicies = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listPolicies({ page: 1, page_size: 50 });
      setPolicies(res.items);
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to load compliance policies."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPolicies();
  }, [loadPolicies]);

  const openCreateModal = () => {
    setEditingPolicy(null);
    setCode("");
    setName("");
    setDescription("");
    setCategory("privacy_violation");
    setSeverity("high");
    setRuleId(RULE_IDS[0]);
    setRuleConfigText('{\n  "speaker": "agent",\n  "keywords": ["ssn", "otp"]\n}');
    setIsActive(true);
    setFormError(null);
    setFormOpen(true);
  };

  const openEditModal = (policy: PolicyRead) => {
    setEditingPolicy(policy);
    setCode(policy.code);
    setName(policy.name);
    setDescription(policy.description);
    setCategory(policy.category);
    setSeverity(policy.default_severity);
    setRuleId(policy.current_version?.rule_id ?? RULE_IDS[0]);
    setRuleConfigText(
      JSON.stringify(policy.current_version?.rule_configuration ?? {}, null, 2)
    );
    setIsActive(policy.is_active);
    setFormError(null);
    setFormOpen(true);
  };

  const openVersionModal = async (policy: PolicyRead) => {
    setVersionTarget(policy);
    setVersions([]);
    setVersionsOpen(true);
    setLoadingVersions(true);
    try {
      const res = await getPolicyVersions(policy.id);
      setVersions(res.items);
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to fetch policy version history."));
    } finally {
      setLoadingVersions(false);
    }
  };

  const handleToggleActive = async (policy: PolicyRead) => {
    setError(null);
    setStatusMessage(null);
    try {
      await updatePolicy(policy.id, { is_active: !policy.is_active });
      setStatusMessage(
        `Policy "${policy.name}" ${!policy.is_active ? "enabled" : "disabled"}.`
      );
      await loadPolicies();
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to update policy state."));
    }
  };

  const handleSavePolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    let parsedConfig: Record<string, unknown>;
    try {
      parsedConfig = JSON.parse(ruleConfigText) as Record<string, unknown>;
    } catch {
      setFormError("Rule Configuration must be valid JSON.");
      return;
    }

    if (!name.trim() || !description.trim()) {
      setFormError("Policy name and description are required.");
      return;
    }

    setSaving(true);
    try {
      if (editingPolicy) {
        await updatePolicy(editingPolicy.id, {
          name: name.trim(),
          description: description.trim(),
          category,
          default_severity: severity,
          rule_id: ruleId,
          rule_configuration: parsedConfig,
          is_active: isActive,
        });
        setStatusMessage(`Updated policy "${name.trim()}" (new version recorded).`);
      } else {
        if (!code.trim()) {
          setFormError("Policy code is required.");
          setSaving(false);
          return;
        }
        await createPolicy({
          code: code.trim().toUpperCase(),
          name: name.trim(),
          description: description.trim(),
          category,
          default_severity: severity,
          rule_id: ruleId,
          rule_configuration: parsedConfig,
          is_active: isActive,
        });
        setStatusMessage(`Created policy "${name.trim()}".`);
      }
      setFormOpen(false);
      await loadPolicies();
    } catch (err) {
      setFormError(extractErrorMessage(err, "Failed to save policy."));
    } finally {
      setSaving(false);
    }
  };

  const columns: TableColumn<PolicyRead>[] = [
    {
      key: "name",
      header: "Policy",
      render: (row) => (
        <div>
          <p className="font-semibold text-slate-900">{row.name}</p>
          <p className="text-xs text-slate-500">{row.code}</p>
        </div>
      ),
    },
    {
      key: "category",
      header: "Category",
      render: (row) => <span className="capitalize text-slate-700">{row.category}</span>,
    },
    {
      key: "severity",
      header: "Severity",
      render: (row) => <SeverityBadge severity={row.default_severity} />,
    },
    {
      key: "version",
      header: "Active Rule Version",
      render: (row) => (
        <div className="text-xs">
          <span className="font-semibold text-slate-900">
            v{row.current_version?.version_number ?? 1}
          </span>
          <p className="text-slate-500">{row.current_version?.rule_id ?? "—"}</p>
        </div>
      ),
    },
    {
      key: "active",
      header: "State",
      render: (row) => <StatusBadge status={row.is_active ? "active" : "inactive"} />,
    },
    {
      key: "actions",
      header: "Actions",
      render: (row) => (
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void openVersionModal(row)}
            className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            <History className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Versions</span>
          </button>
          {isAdmin && (
            <>
              <button
                type="button"
                onClick={() => openEditModal(row)}
                className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
              >
                <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Edit</span>
              </button>
              <button
                type="button"
                onClick={() => void handleToggleActive(row)}
                className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
              >
                <Power className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{row.is_active ? "Disable" : "Enable"}</span>
              </button>
            </>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Policy Management
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Configure deterministic invariants, severity thresholds, and immutable versions.
          </p>
        </div>
        {isAdmin && (
          <button
            type="button"
            onClick={openCreateModal}
            className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>Create Policy</span>
          </button>
        )}
      </div>

      {!isAdmin && (
        <div className="rounded-xl border border-slate-200 bg-white px-4 py-3 text-xs text-slate-600">
          Read-only view: Only Administrators can create, edit, or toggle compliance policies.
        </div>
      )}

      {statusMessage && (
        <div
          role="status"
          aria-live="polite"
          className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800"
        >
          {statusMessage}
        </div>
      )}

      {error && <ErrorAlert message={error} onRetry={loadPolicies} />}

      {loading ? (
        <LoadingState message="Loading compliance policies..." />
      ) : policies.length === 0 ? (
        <EmptyState
          title="No compliance policies defined"
          description="Create your first deterministic rule policy to start auditing calls."
        />
      ) : (
        <DataTable
          caption="Versioned compliance policies"
          columns={columns}
          rows={policies}
          getRowKey={(row) => row.id}
        />
      )}

      <ModalDialog
        open={formOpen}
        onClose={() => setFormOpen(false)}
        title={editingPolicy ? `Edit ${editingPolicy.code}` : "Create Compliance Policy"}
        description="Saving edits creates a new immutable policy version without mutating past audit snapshots."
      >
        <form onSubmit={handleSavePolicy} className="space-y-4">
          {formError && <ErrorAlert message={formError} />}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="policy-code"
                className="block text-sm font-medium text-slate-700"
              >
                Policy Code
              </label>
              <input
                id="policy-code"
                type="text"
                required
                disabled={Boolean(editingPolicy)}
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder="PRIVACY_PII_01"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
              />
            </div>
            <div>
              <label
                htmlFor="policy-name"
                className="block text-sm font-medium text-slate-700"
              >
                Policy Name
              </label>
              <input
                id="policy-name"
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="No Sensitive PII Disclosure"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div>
            <label
              htmlFor="policy-desc"
              className="block text-sm font-medium text-slate-700"
            >
              Description
            </label>
            <textarea
              id="policy-desc"
              rows={2}
              required
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <label
                htmlFor="policy-category"
                className="block text-sm font-medium text-slate-700"
              >
                Category
              </label>
              <select
                id="policy-category"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label
                htmlFor="policy-severity"
                className="block text-sm font-medium text-slate-700"
              >
                Severity
              </label>
              <select
                id="policy-severity"
                value={severity}
                onChange={(e) => setSeverity(e.target.value as Severity)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="low">low</option>
                <option value="medium">medium</option>
                <option value="high">high</option>
                <option value="critical">critical</option>
              </select>
            </div>
            <div>
              <label
                htmlFor="policy-rule"
                className="block text-sm font-medium text-slate-700"
              >
                Evaluator Rule ID
              </label>
              <select
                id="policy-rule"
                value={ruleId}
                onChange={(e) => setRuleId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                {RULE_IDS.map((rid) => (
                  <option key={rid} value={rid}>
                    {rid}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label
              htmlFor="policy-config"
              className="block text-sm font-medium text-slate-700"
            >
              Rule Configuration (JSON)
            </label>
            <textarea
              id="policy-config"
              rows={5}
              value={ruleConfigText}
              onChange={(e) => setRuleConfigText(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 font-mono text-xs px-3 py-2"
            />
          </div>

          <label className="inline-flex items-center gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={isActive}
              onChange={(e) => setIsActive(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-blue-600"
            />
            <span>Active for new evaluations</span>
          </label>

          <div className="flex justify-end gap-3 border-t border-slate-200 pt-4">
            <button
              type="button"
              onClick={() => setFormOpen(false)}
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
            >
              {saving ? "Saving..." : "Save Policy"}
            </button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog
        open={versionsOpen}
        onClose={() => setVersionsOpen(false)}
        title={`Version History · ${versionTarget?.code ?? ""}`}
        description="Append-only policy version snapshots preserved for audit reproducibility."
      >
        {loadingVersions ? (
          <LoadingState message="Loading versions..." />
        ) : versions.length === 0 ? (
          <p className="text-sm text-slate-500">No recorded versions.</p>
        ) : (
          <ul className="space-y-3">
            {versions.map((ver) => (
              <li key={ver.id} className="rounded-xl border border-slate-200 p-4">
                <div className="flex items-center justify-between text-xs font-semibold text-slate-800">
                  <span>
                    Version {ver.version_number} · {ver.rule_id}
                  </span>
                  <span className="text-slate-400">
                    {new Date(ver.created_at).toLocaleString()}
                  </span>
                </div>
                <pre className="mt-2 rounded-lg bg-slate-900 p-3 text-xs text-slate-100 overflow-x-auto">
                  {JSON.stringify(ver.rule_configuration, null, 2)}
                </pre>
              </li>
            ))}
          </ul>
        )}
      </ModalDialog>
    </div>
  );
};
