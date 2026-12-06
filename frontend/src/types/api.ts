export type UserRole = "admin" | "auditor" | "reviewer";

export type SpeakerRole = "customer" | "agent" | "system";

export type ConversationStatus =
  | "pending"
  | "analyzing"
  | "analyzed"
  | "failed";

export type Severity = "low" | "medium" | "high" | "critical";

export type FindingStatus =
  | "detected"
  | "suspected"
  | "review_required"
  | "under_review"
  | "verified"
  | "false_positive"
  | "dismissed";

export type DetectionMethod = "deterministic" | "AI_SEMANTIC" | "hybrid";

export type PolicyCategory =
  | "privacy_violation"
  | "unauthorized_commitment"
  | "misleading_claim"
  | "prohibited_advice"
  | "failure_to_escalate"
  | "disclosure_violation"
  | "abusive_response";

export interface UserRead {
  id: string;
  full_name: string;
  email: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserRead;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ConversationTurnInput {
  turn_number: number;
  speaker: SpeakerRole;
  text: string;
  timestamp?: string | null;
}

export interface ConversationIngestRequest {
  external_conversation_id: string;
  source_system?: string;
  received_at?: string | null;
  metadata?: Record<string, unknown>;
  turns: ConversationTurnInput[];
}

export interface ConversationSummaryRead {
  id: string;
  external_conversation_id: string;
  source_system: string;
  fingerprint: string;
  status: string;
  analysis_scheduled: boolean;
  turn_count: number;
  received_at: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationTurnRead {
  id: string;
  turn_number: number;
  speaker: SpeakerRole;
  text: string;
  timestamp: string | null;
  created_at: string;
}

export interface ConversationDetailRead extends ConversationSummaryRead {
  metadata: Record<string, unknown>;
  turns: ConversationTurnRead[];
}

export interface ConversationIngestResponse {
  conversation: ConversationSummaryRead;
  idempotent_replay: boolean;
  analysis_scheduled: boolean;
  job_id: string | null;
  message: string;
}

export interface EvidenceReferenceRead {
  id: string;
  finding_id: string;
  conversation_id: string;
  conversation_turn_id: string;
  turn_number: number;
  evidence_text: string;
  evidence_type: string;
  created_at: string;
}

export interface FindingRead {
  id: string;
  conversation_id: string;
  analysis_run_id: string;
  policy_id: string;
  policy_version_id: string;
  policy_code: string | null;
  policy_name: string | null;
  policy_category: string | null;
  policy_version_number: number | null;
  rule_id: string;
  severity: Severity;
  status: FindingStatus;
  reason: string;
  detection_method: DetectionMethod;
  confidence: number | null;
  uncertainty_reason: string | null;
  recommended_review_action: string | null;
  prompt_version: string | null;
  model_name: string | null;
  reconciled_with_deterministic: boolean;
  assigned_reviewer_id: string | null;
  assigned_at: string | null;
  review_started_at: string | null;
  review_completed_at: string | null;
  version_lock: number;
  created_at: string;
  evidence_references: EvidenceReferenceRead[];
}

export interface EvaluationSummaryResponse {
  analysis_run_id: string;
  conversation_id: string;
  external_conversation_id: string;
  status: string;
  engine_version: string;
  run_fingerprint: string;
  idempotent_replay: boolean;
  rules_evaluated_count: number;
  findings_count: number;
  deterministic_latency_ms: number | null;
  policy_snapshot: Record<string, unknown>[];
  started_at: string;
  completed_at: string | null;
  findings: FindingRead[];
}

export interface AnalysisRunSummaryResponse {
  analysis_run_id: string;
  conversation_id: string;
  external_conversation_id: string;
  status: string;
  analysis_method: string;
  ai_status: string;
  engine_version: string;
  model_name: string | null;
  prompt_version: string | null;
  run_fingerprint: string;
  idempotent_replay: boolean;
  rules_evaluated_count: number;
  findings_count: number;
  deterministic_findings_count: number;
  ai_findings_count: number;
  deterministic_latency_ms: number | null;
  ai_latency_ms: number | null;
  ai_summary: string | null;
  ai_error_details: string | null;
  ai_decision_reason: string | null;
  policy_snapshot: Record<string, unknown>[];
  started_at: string;
  completed_at: string | null;
  deterministic_findings: FindingRead[];
  ai_findings: FindingRead[];
}

export interface PolicyVersionRead {
  id: string;
  policy_id: string;
  version_number: number;
  rule_id: string;
  rule_configuration: Record<string, unknown>;
  created_at: string;
  created_by: string | null;
}

export interface PolicyRead {
  id: string;
  code: string;
  name: string;
  description: string;
  category: string;
  default_severity: Severity;
  is_active: boolean;
  current_version_id: string | null;
  current_version: PolicyVersionRead | null;
  created_at: string;
  updated_at: string;
}

export interface PolicyCreateRequest {
  code: string;
  name: string;
  description: string;
  category: string;
  default_severity: Severity;
  rule_id: string;
  rule_configuration: Record<string, unknown>;
  is_active: boolean;
}

export interface PolicyUpdateRequest {
  name?: string;
  description?: string;
  category?: string;
  default_severity?: Severity;
  rule_id?: string;
  rule_configuration?: Record<string, unknown>;
  is_active?: boolean;
}

export interface ReviewQueueItemRead {
  finding_id: string;
  conversation_id: string;
  external_conversation_id: string;
  policy_id: string;
  policy_code: string | null;
  policy_name: string | null;
  policy_category: string | null;
  policy_version_number: number | null;
  rule_id: string;
  severity: Severity;
  status: FindingStatus;
  detection_method: DetectionMethod;
  confidence: number | null;
  reason: string;
  recommended_review_action: string | null;
  assigned_reviewer_id: string | null;
  assigned_reviewer_name: string | null;
  assigned_at: string | null;
  review_started_at: string | null;
  review_completed_at: string | null;
  version_lock: number;
  created_at: string;
  evidence_count: number;
}

export interface ReviewActionRead {
  id: string;
  finding_id: string;
  reviewer_id: string | null;
  reviewer_name: string | null;
  reviewer_email: string | null;
  action: string;
  previous_status: string;
  new_status: string;
  comment: string | null;
  created_at: string;
}

export interface ReviewContextRead {
  finding_id: string;
  conversation_id: string;
  external_conversation_id: string;
  status: FindingStatus;
  severity: Severity;
  rule_id: string;
  detection_method: DetectionMethod;
  automated_explanation: string;
  confidence: number | null;
  uncertainty_reason: string | null;
  recommended_review_action: string | null;
  prompt_version: string | null;
  model_name: string | null;
  assigned_reviewer_id: string | null;
  assigned_reviewer_name: string | null;
  assigned_at: string | null;
  review_started_at: string | null;
  review_completed_at: string | null;
  version_lock: number;
  created_at: string;
  policy: {
    policy_id: string;
    policy_code: string;
    policy_name: string;
    category: string;
    policy_version_id: string;
    version_number: number;
    severity: string;
    description: string;
    rule_id: string;
    rule_configuration: Record<string, unknown>;
  };
  evidence_references: EvidenceReferenceRead[];
  conversation_turns: Array<{
    id: string;
    turn_number: number;
    speaker: SpeakerRole;
    text: string;
    timestamp: string | null;
    is_evidence: boolean;
  }>;
  review_actions: ReviewActionRead[];
}

export interface AuditEventRead {
  id: string;
  sequence_number: number;
  event_type: string;
  entity_type: string;
  entity_id: string;
  actor_id: string | null;
  actor_email: string | null;
  actor_role: string | null;
  event_payload: Record<string, unknown>;
  previous_hash: string;
  event_hash: string;
  created_at: string;
}

export interface AuditValidationResponse {
  is_valid: boolean;
  total_events_checked: number;
  first_sequence: number | null;
  last_sequence: number | null;
  broken_sequence_number: number | null;
  failure_reason: string | null;
}

export interface BackgroundJobRead {
  id: string;
  conversation_id: string;
  celery_task_id: string | null;
  job_type: string;
  status: "queued" | "running" | "completed" | "failed" | string;
  attempts: number;
  max_attempts: number;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface KeyCountItem {
  key: string;
  count: number;
}

export interface ThroughputPoint {
  date: string;
  conversations_count: number;
  findings_count: number;
}

export interface AnalyticsOverviewResponse {
  total_conversations: number;
  conversations_pending_analysis: number;
  conversations_completed: number;
  conversations_failed: number;
  total_findings: number;
  verified_violations: number;
  false_positives: number;
  dismissed_findings: number;
  pending_review_findings: number;
  violations_by_category: KeyCountItem[];
  violations_by_severity: KeyCountItem[];
  detection_method_distribution: KeyCountItem[];
  throughput_over_time: ThroughputPoint[];
}

export interface LatencyStats {
  p50_ms: number | null;
  p95_ms: number | null;
  p99_ms: number | null;
  avg_ms: number | null;
  sample_count: number;
}

export interface WorkerStatusSummary {
  status: string;
  active_workers: number;
  concurrency_configured: number;
}

export interface PerformanceAnalyticsResponse {
  deterministic_latency: LatencyStats;
  ai_latency: LatencyStats;
  queue_backlog: number;
  running_jobs: number;
  failed_jobs: number;
  completed_jobs: number;
  total_jobs: number;
  failure_rate: number;
  worker_status: WorkerStatusSummary;
}

export interface ApiErrorShape {
  code: string;
  message: string;
  details: unknown;
  request_id: string | null;
}
