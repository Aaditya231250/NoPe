from __future__ import annotations

import sqlalchemy as sa

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

metadata = sa.MetaData(naming_convention=NAMING_CONVENTION)

candidate_facts = sa.Table(
    "candidate_facts",
    metadata,
    sa.Column("fact_id", sa.String, primary_key=True),
    sa.Column("category", sa.String, nullable=False),
    sa.Column("claim", sa.Text, nullable=False),
    sa.Column("source_refs", sa.JSON, nullable=False),
    sa.Column("verified", sa.Boolean, nullable=False),
    sa.Column("confidence", sa.Float, nullable=False),
    sa.Column("allowed_uses", sa.JSON, nullable=False),
    sa.Column("approved_phrasings", sa.JSON, nullable=False),
    sa.Column("prohibited_phrasings", sa.JSON, nullable=False),
    sa.Column("tags", sa.JSON, nullable=False),
    sa.Column("sensitivity", sa.String, nullable=False),
    sa.Column("fact_sha256", sa.String(64), nullable=False, unique=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
)

project_cards = sa.Table(
    "project_cards",
    metadata,
    sa.Column("project_id", sa.String, primary_key=True),
    sa.Column("name", sa.String, nullable=False),
    sa.Column("one_line_summary", sa.Text, nullable=False),
    sa.Column("problem", sa.Text, nullable=False),
    sa.Column("motivation", sa.Text, nullable=False),
    sa.Column("card_payload", sa.JSON, nullable=False),
    sa.Column("card_sha256", sa.String(64), nullable=False, unique=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
)

companies = sa.Table(
    "companies",
    metadata,
    sa.Column("company_id", sa.String, primary_key=True),
    sa.Column("canonical_name", sa.String, nullable=False),
    sa.Column("normalized_name", sa.String, nullable=False, index=True),
    sa.Column("canonical_domain", sa.String, nullable=True, index=True),
    sa.Column("metadata_json", sa.JSON, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
)

jobs = sa.Table(
    "jobs",
    metadata,
    sa.Column("job_id", sa.String, primary_key=True),
    sa.Column("company_id", sa.ForeignKey("companies.company_id"), nullable=False, index=True),
    sa.Column("fingerprint", sa.String(64), nullable=False, unique=True),
    sa.Column("opportunity_kind", sa.String, nullable=False),
    sa.Column("ats_kind", sa.String, nullable=False),
    sa.Column("source_external_id", sa.String, nullable=True),
    sa.Column("canonical_url", sa.Text, nullable=False),
    sa.Column("application_url", sa.Text, nullable=True),
    sa.Column("title", sa.String, nullable=False),
    sa.Column("role_family", sa.String, nullable=False),
    sa.Column("level", sa.String, nullable=True),
    sa.Column("employment_type", sa.String, nullable=True),
    sa.Column("canonical_payload", sa.JSON, nullable=False),
    sa.Column("parser_confidence", sa.Float, nullable=False),
    sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint(
        "parser_confidence >= 0 AND parser_confidence <= 1",
        name="parser_confidence_range",
    ),
    sa.UniqueConstraint("ats_kind", "source_external_id", name="uq_jobs_ats_external_id"),
)

job_snapshots = sa.Table(
    "job_snapshots",
    metadata,
    sa.Column("snapshot_id", sa.String, primary_key=True),
    sa.Column("job_id", sa.ForeignKey("jobs.job_id"), nullable=False, index=True),
    sa.Column("source_url", sa.Text, nullable=False),
    sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("http_metadata", sa.JSON, nullable=False),
    sa.Column("raw_artifact_path", sa.Text, nullable=True),
    sa.Column("content_sha256", sa.String(64), nullable=False),
    sa.Column("parsed_payload", sa.JSON, nullable=False),
    sa.UniqueConstraint("job_id", "content_sha256", name="uq_job_snapshots_job_hash"),
)

eligibility_decisions = sa.Table(
    "eligibility_decisions",
    metadata,
    sa.Column("decision_id", sa.String, primary_key=True),
    sa.Column("job_id", sa.ForeignKey("jobs.job_id"), nullable=False, index=True),
    sa.Column("outcome", sa.String, nullable=False),
    sa.Column("reasons", sa.JSON, nullable=False),
    sa.Column("policy_sha256", sa.String(64), nullable=False),
    sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False, index=True),
)

research_evidence = sa.Table(
    "research_evidence",
    metadata,
    sa.Column("evidence_id", sa.String, primary_key=True),
    sa.Column("company_id", sa.ForeignKey("companies.company_id"), nullable=False, index=True),
    sa.Column("job_id", sa.ForeignKey("jobs.job_id"), nullable=True, index=True),
    sa.Column("topic", sa.String, nullable=False, index=True),
    sa.Column("claim", sa.Text, nullable=False),
    sa.Column("source_url", sa.Text, nullable=False),
    sa.Column("source_sha256", sa.String(64), nullable=False),
    sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("support_text", sa.Text, nullable=False),
    sa.Column("confidence", sa.Float, nullable=False),
    sa.Column("artifact_path", sa.Text, nullable=True),
    sa.CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
)

fit_scores = sa.Table(
    "fit_scores",
    metadata,
    sa.Column("score_id", sa.String, primary_key=True),
    sa.Column("job_id", sa.ForeignKey("jobs.job_id"), nullable=False, index=True),
    sa.Column("components", sa.JSON, nullable=False),
    sa.Column("total", sa.Float, nullable=False),
    sa.Column("tier", sa.String, nullable=False),
    sa.Column("rationale", sa.JSON, nullable=False),
    sa.Column("candidate_fact_ids", sa.JSON, nullable=False),
    sa.Column("research_evidence_ids", sa.JSON, nullable=False),
    sa.Column("scorer_version", sa.String, nullable=False),
    sa.Column("scored_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("total >= 0 AND total <= 1", name="total_range"),
)

run_releases = sa.Table(
    "run_releases",
    metadata,
    sa.Column("release_id", sa.String, primary_key=True),
    sa.Column("version", sa.Integer, nullable=False, unique=True),
    sa.Column("state", sa.String, nullable=False),
    sa.Column("config_sha256", sa.String(64), nullable=False),
    sa.Column("dossier_sha256", sa.String(64), nullable=False),
    sa.Column("resume_sha256", sa.String(64), nullable=False),
    sa.Column("prompts_sha256", sa.String(64), nullable=False),
    sa.Column("code_contract_sha256", sa.String(64), nullable=False),
    sa.Column("release_sha256", sa.String(64), nullable=False, unique=True),
    sa.Column("artifact_paths", sa.JSON, nullable=False),
    sa.Column("frozen_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("pilot_started_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("pilot_approved_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
)

release_gate_measurements = sa.Table(
    "release_gate_measurements",
    metadata,
    sa.Column("measurement_id", sa.String, primary_key=True),
    sa.Column(
        "release_id", sa.ForeignKey("run_releases.release_id"), nullable=False, index=True
    ),
    sa.Column("gate", sa.String, nullable=False, index=True),
    sa.Column("sample_ids", sa.JSON, nullable=False),
    sa.Column("ats_sample_counts", sa.JSON, nullable=False),
    sa.Column("scenario_labels", sa.JSON, nullable=False),
    sa.Column("ratios", sa.JSON, nullable=False),
    sa.Column("scalar_metrics", sa.JSON, nullable=False),
    sa.Column("passed", sa.Boolean, nullable=False),
    sa.Column("reason_codes", sa.JSON, nullable=False),
    sa.Column("evaluator_version", sa.String, nullable=False),
    sa.Column("artifact_paths", sa.JSON, nullable=False),
    sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
    sa.UniqueConstraint(
        "release_id", "gate", "measurement_id", name="uq_release_gate_measurement"
    ),
)

runs = sa.Table(
    "runs",
    metadata,
    sa.Column("run_id", sa.String, primary_key=True),
    sa.Column("mode", sa.String, nullable=False),
    sa.Column("release_id", sa.ForeignKey("run_releases.release_id"), nullable=True),
    sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("result", sa.String, nullable=True),
    sa.Column("provider_config", sa.JSON, nullable=False),
    sa.Column("capabilities", sa.JSON, nullable=False),
    sa.Column("settings_sha256", sa.String(64), nullable=False),
    sa.Column("process_id", sa.Integer, nullable=False),
    sa.Column("counters", sa.JSON, nullable=False),
    sa.Column("diagnostic", sa.Text, nullable=True),
)

applications = sa.Table(
    "applications",
    metadata,
    sa.Column("application_id", sa.String, primary_key=True),
    sa.Column("job_id", sa.ForeignKey("jobs.job_id"), nullable=False, unique=True),
    sa.Column("release_id", sa.ForeignKey("run_releases.release_id"), nullable=False),
    sa.Column("current_state", sa.String, nullable=False),
    sa.Column("resume_sha256", sa.String(64), nullable=False),
    sa.Column("policy_sha256", sa.String(64), nullable=False),
    sa.Column("package_sha256", sa.String(64), nullable=True),
    sa.Column("form_signature", sa.String(64), nullable=True),
    sa.Column("package_artifact_path", sa.Text, nullable=True),
    sa.Column("package_expires_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("idempotency_key", sa.String(64), nullable=False, unique=True),
    sa.Column("skip_failure_reason", sa.String, nullable=True),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("last_transition_at", sa.DateTime(timezone=True), nullable=False),
)

application_questions = sa.Table(
    "application_questions",
    metadata,
    sa.Column("question_id", sa.String, primary_key=True),
    sa.Column(
        "application_id", sa.ForeignKey("applications.application_id"), nullable=False, index=True
    ),
    sa.Column("stable_key", sa.String, nullable=False),
    sa.Column("label", sa.Text, nullable=False),
    sa.Column("help_text", sa.Text, nullable=True),
    sa.Column("kind", sa.String, nullable=False),
    sa.Column("required", sa.Boolean, nullable=False),
    sa.Column("options", sa.JSON, nullable=False),
    sa.Column("semantic_key", sa.String, nullable=True),
    sa.Column("sensitive", sa.Boolean, nullable=False),
    sa.Column("form_signature", sa.String(64), nullable=False),
    sa.Column("selected_mapping", sa.JSON, nullable=True),
    sa.UniqueConstraint(
        "application_id", "form_signature", "stable_key", name="uq_questions_form_key"
    ),
)

application_responses = sa.Table(
    "application_responses",
    metadata,
    sa.Column("response_id", sa.String, primary_key=True),
    sa.Column(
        "application_id", sa.ForeignKey("applications.application_id"), nullable=False, index=True
    ),
    sa.Column(
        "question_id", sa.ForeignKey("application_questions.question_id"), nullable=False
    ),
    sa.Column("value", sa.JSON, nullable=False),
    sa.Column("source_kind", sa.String, nullable=False),
    sa.Column("sensitive", sa.Boolean, nullable=False),
    sa.Column("redaction_class", sa.String, nullable=False),
    sa.Column("candidate_fact_ids", sa.JSON, nullable=False),
    sa.Column("evidence_ids", sa.JSON, nullable=False),
    sa.Column("prompt_sha256", sa.String(64), nullable=True),
    sa.Column("model_call_id", sa.String, nullable=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
)

application_answers = sa.Table(
    "application_answers",
    metadata,
    sa.Column("answer_id", sa.String, primary_key=True),
    sa.Column(
        "response_id", sa.ForeignKey("application_responses.response_id"), nullable=False
    ),
    sa.Column(
        "application_id", sa.ForeignKey("applications.application_id"), nullable=False, index=True
    ),
    sa.Column(
        "question_id", sa.ForeignKey("application_questions.question_id"), nullable=False
    ),
    sa.Column("intent", sa.String, nullable=False),
    sa.Column("claims", sa.JSON, nullable=False),
    sa.Column("unsupported_claims", sa.JSON, nullable=False),
    sa.Column("sensitive_claims", sa.JSON, nullable=False),
    sa.Column("voice_score", sa.Float, nullable=False),
    sa.Column("relevance_score", sa.Float, nullable=False),
    sa.Column("truth_score", sa.Float, nullable=False),
    sa.Column("confidence", sa.Float, nullable=False),
    sa.Column("decision", sa.String, nullable=False),
    sa.Column("evaluator_version", sa.String, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
)

guardrail_evaluations = sa.Table(
    "guardrail_evaluations",
    metadata,
    sa.Column("evaluation_id", sa.String, primary_key=True),
    sa.Column(
        "application_id", sa.ForeignKey("applications.application_id"), nullable=False, index=True
    ),
    sa.Column("stage", sa.String, nullable=False),
    sa.Column("guardrail_id", sa.String, nullable=False, index=True),
    sa.Column("guardrail_class", sa.String, nullable=False),
    sa.Column("subject_kind", sa.String, nullable=False),
    sa.Column("subject_id", sa.String, nullable=False),
    sa.Column("passed", sa.Boolean, nullable=False),
    sa.Column("observed_value", sa.JSON, nullable=False),
    sa.Column("required_value", sa.JSON, nullable=False),
    sa.Column("reason_code", sa.String, nullable=False, index=True),
    sa.Column("detail", sa.Text, nullable=False),
    sa.Column("evidence_ids", sa.JSON, nullable=False),
    sa.Column("policy_sha256", sa.String(64), nullable=False),
    sa.Column("evaluator_version", sa.String, nullable=False),
    sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
)

browser_runs = sa.Table(
    "browser_runs",
    metadata,
    sa.Column("browser_run_id", sa.String, primary_key=True),
    sa.Column(
        "application_id", sa.ForeignKey("applications.application_id"), nullable=False, index=True
    ),
    sa.Column("mode", sa.String, nullable=False),
    sa.Column("ats_kind", sa.String, nullable=False),
    sa.Column("start_state", sa.String, nullable=False),
    sa.Column("end_state", sa.String, nullable=True),
    sa.Column("form_signature", sa.String(64), nullable=True),
    sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("result", sa.String, nullable=True),
    sa.Column("error_code", sa.String, nullable=True),
    sa.Column("error_detail", sa.Text, nullable=True),
    sa.Column("field_attempts", sa.JSON, nullable=False),
    sa.Column("artifact_paths", sa.JSON, nullable=False),
)

submission_attempts = sa.Table(
    "submission_attempts",
    metadata,
    sa.Column("attempt_id", sa.String, primary_key=True),
    sa.Column(
        "application_id", sa.ForeignKey("applications.application_id"), nullable=False, index=True
    ),
    sa.Column("idempotency_key", sa.String(64), nullable=False, unique=True),
    sa.Column("release_sha256", sa.String(64), nullable=False),
    sa.Column("resume_sha256", sa.String(64), nullable=False),
    sa.Column("form_signature", sa.String(64), nullable=False),
    sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("outcome", sa.String, nullable=True),
    sa.Column("side_effect_may_have_occurred", sa.Boolean, nullable=False),
    sa.Column("diagnostic", sa.Text, nullable=True),
)

submission_receipts = sa.Table(
    "submission_receipts",
    metadata,
    sa.Column("receipt_id", sa.String, primary_key=True),
    sa.Column(
        "application_id",
        sa.ForeignKey("applications.application_id"),
        nullable=False,
        unique=True,
    ),
    sa.Column(
        "attempt_id", sa.ForeignKey("submission_attempts.attempt_id"), nullable=False, unique=True
    ),
    sa.Column("confirmation_kind", sa.String, nullable=False),
    sa.Column("provider_submission_id", sa.String, nullable=True),
    sa.Column("response_fingerprint", sa.String(64), nullable=True),
    sa.Column("evidence_ids", sa.JSON, nullable=False),
    sa.Column("artifact_path", sa.Text, nullable=True),
    sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
)

model_calls = sa.Table(
    "model_calls",
    metadata,
    sa.Column("model_call_id", sa.String, primary_key=True),
    sa.Column("run_id", sa.ForeignKey("runs.run_id"), nullable=False, index=True),
    sa.Column("job_id", sa.ForeignKey("jobs.job_id"), nullable=True, index=True),
    sa.Column("application_id", sa.ForeignKey("applications.application_id"), nullable=True),
    sa.Column("provider", sa.String, nullable=False),
    sa.Column("deployment", sa.String, nullable=False),
    sa.Column("reason", sa.String, nullable=False),
    sa.Column("prompt_sha256", sa.String(64), nullable=False),
    sa.Column("request_sha256", sa.String(64), nullable=False),
    sa.Column("response_schema", sa.String, nullable=False),
    sa.Column("status", sa.String, nullable=False),
    sa.Column("input_tokens", sa.Integer, nullable=False),
    sa.Column("output_tokens", sa.Integer, nullable=False),
    sa.Column("estimated_cost_microusd", sa.Integer, nullable=False),
    sa.Column("cached", sa.Boolean, nullable=False),
    sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("diagnostic", sa.Text, nullable=True),
)

audit_events = sa.Table(
    "audit_events",
    metadata,
    sa.Column("event_id", sa.String, primary_key=True),
    sa.Column("run_id", sa.ForeignKey("runs.run_id"), nullable=False, index=True),
    sa.Column("application_id", sa.ForeignKey("applications.application_id"), nullable=True),
    sa.Column("job_id", sa.ForeignKey("jobs.job_id"), nullable=True),
    sa.Column("event_type", sa.String, nullable=False),
    sa.Column("severity", sa.String, nullable=False),
    sa.Column("actor", sa.String, nullable=False),
    sa.Column("prior_state", sa.String, nullable=True),
    sa.Column("new_state", sa.String, nullable=True),
    sa.Column("reason_code", sa.String, nullable=False),
    sa.Column("details", sa.JSON, nullable=False),
    sa.Column("evidence_ids", sa.JSON, nullable=False),
    sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, index=True),
)
