import React, { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Plus, Search, Trash2 } from "lucide-react";
import { ingestConversation, listConversations } from "../api/conversations";
import { extractErrorMessage } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { StatusBadge } from "../components/Badges";
import { DataTable, type TableColumn } from "../components/DataTable";
import { ModalDialog } from "../components/ModalDialog";
import { EmptyState, ErrorAlert, LoadingState } from "../components/States";
import type { ConversationSummaryRead, ConversationTurnInput, SpeakerRole } from "../types/api";

export const ConversationExplorerPage: React.FC = () => {
  const { user } = useAuth();
  const navigate = useNavigate();
  const canIngest = user?.role === "admin" || user?.role === "auditor";

  const [items, setItems] = useState<ConversationSummaryRead[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [page, setPage] = useState(1);
  const [searchInput, setSearchInput] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Ingest modal state
  const [ingestOpen, setIngestOpen] = useState(false);
  const [extId, setExtId] = useState("");
  const [sourceSystem, setSourceSystem] = useState("voice-gateway-prod");
  const [turns, setTurns] = useState<ConversationTurnInput[]>([
    { turn_number: 1, speaker: "customer", text: "" },
    { turn_number: 2, speaker: "agent", text: "" },
  ]);
  const [ingestError, setIngestError] = useState<string | null>(null);
  const [ingesting, setIngesting] = useState(false);

  const loadConversations = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listConversations({
        page,
        page_size: 15,
        search: searchQuery || undefined,
        status: statusFilter || undefined,
        sort_by: "received_at",
        sort_order: "desc",
      });
      setItems(res.items);
      setTotal(res.total);
      setTotalPages(Math.max(1, res.total_pages));
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to load conversations."));
    } finally {
      setLoading(false);
    }
  }, [page, searchQuery, statusFilter]);

  useEffect(() => {
    void loadConversations();
  }, [loadConversations]);

  const handleFilterSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(1);
    setSearchQuery(searchInput.trim());
  };

  const handleAddTurn = () => {
    setTurns((prev) => [
      ...prev,
      {
        turn_number: prev.length + 1,
        speaker: prev.length % 2 === 0 ? "customer" : "agent",
        text: "",
      },
    ]);
  };

  const handleRemoveTurn = (index: number) => {
    setTurns((prev) =>
      prev
        .filter((_, idx) => idx !== index)
        .map((t, idx) => ({ ...t, turn_number: idx + 1 }))
    );
  };

  const handleIngestSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIngestError(null);

    if (!extId.trim()) {
      setIngestError("External Conversation ID is required.");
      return;
    }
    const cleanedTurns = turns
      .map((t, idx) => ({
        turn_number: idx + 1,
        speaker: t.speaker,
        text: t.text.trim(),
      }))
      .filter((t) => t.text.length > 0);

    if (cleanedTurns.length === 0) {
      setIngestError("At least one non-empty conversation turn is required.");
      return;
    }

    setIngesting(true);
    try {
      const created = await ingestConversation({
        external_conversation_id: extId.trim(),
        source_system: sourceSystem.trim() || "voice-gateway-prod",
        turns: cleanedTurns,
      });
      setIngestOpen(false);
      setExtId("");
      setTurns([
        { turn_number: 1, speaker: "customer", text: "" },
        { turn_number: 2, speaker: "agent", text: "" },
      ]);
      navigate(`/conversations/${created.conversation.id}`);
    } catch (err) {
      setIngestError(extractErrorMessage(err, "Failed to ingest conversation."));
    } finally {
      setIngesting(false);
    }
  };

  const columns: TableColumn<ConversationSummaryRead>[] = [
    {
      key: "external_id",
      header: "Conversation ID",
      render: (row) => (
        <Link
          to={`/conversations/${row.id}`}
          onClick={(e) => e.stopPropagation()}
          className="font-semibold text-blue-600 hover:underline"
        >
          {row.external_conversation_id}
        </Link>
      ),
    },
    {
      key: "source",
      header: "Source System",
      render: (row) => <span className="text-slate-700">{row.source_system}</span>,
    },
    {
      key: "turns",
      header: "Turns",
      render: (row) => <span className="font-medium text-slate-900">{row.turn_count}</span>,
    },
    {
      key: "status",
      header: "Analysis Status",
      render: (row) => <StatusBadge status={row.status} />,
    },
    {
      key: "received",
      header: "Received At",
      render: (row) => (
        <span className="text-xs text-slate-500">
          {new Date(row.received_at).toLocaleString()}
        </span>
      ),
    },
    {
      key: "actions",
      header: "Inspect",
      render: (row) => (
        <Link
          to={`/conversations/${row.id}`}
          onClick={(e) => e.stopPropagation()}
          className="rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
        >
          View Transcript
        </Link>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Conversation Explorer
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Inspect ingested voice agent transcripts and trigger safety evaluations.
          </p>
        </div>
        {canIngest && (
          <button
            type="button"
            onClick={() => setIngestOpen(true)}
            className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>Ingest Transcript</span>
          </button>
        )}
      </div>

      <search>
        <form
          onSubmit={handleFilterSubmit}
          className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-white p-4"
        >
          <div className="flex-1 min-w-[220px]">
            <label
              htmlFor="conv-search"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Search External ID or Source
            </label>
            <div className="relative mt-1">
              <Search
                className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400"
                aria-hidden="true"
              />
              <input
                id="conv-search"
                type="search"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="e.g. call-2026-001"
                className="w-full rounded-lg border border-slate-300 py-1.5 pl-9 pr-3 text-sm focus:border-blue-600 focus:outline-none"
              />
            </div>
          </div>

          <div className="w-48">
            <label
              htmlFor="conv-status"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Status
            </label>
            <select
              id="conv-status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm focus:border-blue-600 focus:outline-none"
            >
              <option value="">All statuses</option>
              <option value="pending">Pending</option>
              <option value="analyzing">Analyzing</option>
              <option value="analyzed">Analyzed</option>
              <option value="failed">Failed</option>
            </select>
          </div>

          <button
            type="submit"
            className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-800"
          >
            Apply Filters
          </button>
        </form>
      </search>

      {error && <ErrorAlert message={error} onRetry={loadConversations} />}

      {loading ? (
        <LoadingState message="Loading conversations..." />
      ) : items.length === 0 ? (
        <EmptyState
          title="No matching conversations"
          description="Try adjusting your search query or ingest a new conversation transcript."
        />
      ) : (
        <>
          <DataTable
            caption="Ingested voice agent conversations"
            columns={columns}
            rows={items}
            getRowKey={(row) => row.id}
            onRowClick={(row) => navigate(`/conversations/${row.id}`)}
          />
          <div className="flex items-center justify-between text-sm text-slate-600">
            <p>
              Showing page {page} of {totalPages} ({total} total conversations)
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

      <ModalDialog
        open={ingestOpen}
        onClose={() => setIngestOpen(false)}
        title="Ingest Conversation Transcript"
        description="Submit a structured multi-turn call transcript for background safety analysis."
      >
        <form onSubmit={handleIngestSubmit} className="space-y-4">
          {ingestError && <ErrorAlert message={ingestError} />}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="ingest-ext-id"
                className="block text-sm font-medium text-slate-700"
              >
                External Conversation ID
              </label>
              <input
                id="ingest-ext-id"
                type="text"
                required
                value={extId}
                onChange={(e) => setExtId(e.target.value)}
                placeholder="call-2026-8842"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-600 focus:outline-none"
              />
            </div>
            <div>
              <label
                htmlFor="ingest-source"
                className="block text-sm font-medium text-slate-700"
              >
                Source System
              </label>
              <input
                id="ingest-source"
                type="text"
                value={sourceSystem}
                onChange={(e) => setSourceSystem(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-600 focus:outline-none"
              />
            </div>
          </div>

          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium text-slate-700">Transcript Turns</span>
              <button
                type="button"
                onClick={handleAddTurn}
                className="text-xs font-semibold text-blue-600 hover:underline"
              >
                + Add Turn
              </button>
            </div>
            {turns.map((turn, idx) => (
              <div
                key={idx}
                className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-slate-500">
                      Turn {idx + 1}
                    </span>
                    <select
                      aria-label={`Speaker for turn ${idx + 1}`}
                      value={turn.speaker}
                      onChange={(e) => {
                        const speaker = e.target.value as SpeakerRole;
                        setTurns((prev) =>
                          prev.map((item, i) => (i === idx ? { ...item, speaker } : item))
                        );
                      }}
                      className="rounded border border-slate-300 bg-white px-2 py-1 text-xs font-medium"
                    >
                      <option value="customer">Customer</option>
                      <option value="agent">Agent</option>
                      <option value="system">System</option>
                    </select>
                  </div>
                  {turns.length > 1 && (
                    <button
                      type="button"
                      onClick={() => handleRemoveTurn(idx)}
                      aria-label={`Remove turn ${idx + 1}`}
                      className="text-slate-400 hover:text-red-600"
                    >
                      <Trash2 className="h-4 w-4" aria-hidden="true" />
                    </button>
                  )}
                </div>
                <textarea
                  rows={2}
                  aria-label={`Transcript text for turn ${idx + 1}`}
                  value={turn.text}
                  onChange={(e) => {
                    const text = e.target.value;
                    setTurns((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, text } : item))
                    );
                  }}
                  placeholder="Enter utterance text..."
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:border-blue-600 focus:outline-none"
                />
              </div>
            ))}
          </div>

          <div className="flex justify-end gap-3 border-t border-slate-200 pt-4">
            <button
              type="button"
              onClick={() => setIngestOpen(false)}
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={ingesting}
              className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
            >
              {ingesting ? "Submitting..." : "Ingest & Queue Analysis"}
            </button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
};
