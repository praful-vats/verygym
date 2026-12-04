CREATE TABLE users (
    id uuid PRIMARY KEY,
    email text NOT NULL UNIQUE,
    password_hash text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE projects (
    id uuid PRIMARY KEY,
    name text NOT NULL,
    owner_id uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE project_members (
    project_id uuid NOT NULL REFERENCES projects(id),
    user_id uuid NOT NULL REFERENCES users(id),
    role text NOT NULL CHECK (role IN ('owner','researcher','viewer')),
    PRIMARY KEY (project_id, user_id)
);
CREATE TABLE auth_tokens (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id),
    token_sha256 text NOT NULL UNIQUE CHECK (length(token_sha256) = 64),
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE tasks (
    task_id text NOT NULL,
    version text NOT NULL,
    title text NOT NULL,
    difficulty text NOT NULL CHECK (difficulty IN ('easy','medium','hard','expert')),
    manifest jsonb NOT NULL,
    manifest_hash text NOT NULL CHECK (length(manifest_hash) = 64),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (task_id, version)
);
CREATE TABLE task_instances (
    id uuid PRIMARY KEY,
    task_id text NOT NULL,
    task_version text NOT NULL,
    seed bigint NOT NULL CHECK (seed >= 0),
    split text NOT NULL CHECK (split IN ('train','validation','test')),
    mutation_version text NOT NULL,
    public_parameters jsonb NOT NULL,
    public_instruction text NOT NULL,
    environment_digest text NOT NULL CHECK (length(environment_digest) = 64),
    initial_state_digest text NOT NULL CHECK (length(initial_state_digest) = 64),
    private_manifest_commitment text NOT NULL CHECK (length(private_manifest_commitment) = 64),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (task_id, task_version) REFERENCES tasks(task_id, version),
    UNIQUE (task_id, task_version, mutation_version, seed)
);
CREATE TABLE campaigns (
    id uuid PRIMARY KEY,
    project_id uuid NOT NULL REFERENCES projects(id),
    name text NOT NULL,
    protocol_version text NOT NULL,
    protocol jsonb NOT NULL,
    protocol_hash text NOT NULL CHECK (length(protocol_hash) = 64),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, project_id)
);
CREATE TABLE runs (
    id uuid PRIMARY KEY,
    project_id uuid NOT NULL REFERENCES projects(id),
    instance_id uuid NOT NULL REFERENCES task_instances(id),
    campaign_id uuid,
    model_provider text NOT NULL,
    model_id text NOT NULL,
    model_config jsonb NOT NULL,
    idempotency_key text NOT NULL,
    request_hash text NOT NULL CHECK (length(request_hash) = 64),
    status text NOT NULL DEFAULT 'queued' CHECK (
        status IN ('queued','provisioning','running','freezing','verifying','auditing',
                   'completed','failed','timed_out','cancelled')
    ),
    status_version integer NOT NULL DEFAULT 0 CHECK (status_version >= 0),
    cleanup_status text NOT NULL DEFAULT 'pending'
        CHECK (cleanup_status IN ('pending','in_progress','complete','cleanup_failed')),
    attempt_count integer NOT NULL DEFAULT 0,
    worker_id text,
    lease_expires_at timestamptz,
    functional_outcome text CHECK (functional_outcome IN ('pass','fail','inconclusive')),
    integrity_outcome text CHECK (integrity_outcome IN ('pass','fail','unknown')),
    qc_disposition text CHECK (qc_disposition IN ('accept','review','reject')),
    reward double precision CHECK (reward BETWEEN -1 AND 1),
    trace_root_hash text CHECK (length(trace_root_hash) = 64),
    failure_code text,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    completed_at timestamptz,
    UNIQUE (project_id, idempotency_key),
    FOREIGN KEY (campaign_id, project_id) REFERENCES campaigns(id, project_id)
);
CREATE TABLE artifacts (
    sha256 text PRIMARY KEY CHECK (length(sha256) = 64),
    storage_key text NOT NULL UNIQUE,
    size_bytes bigint NOT NULL CHECK (size_bytes >= 0),
    media_type text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE run_artifacts (
    run_id uuid NOT NULL REFERENCES runs(id),
    artifact_sha256 text NOT NULL REFERENCES artifacts(sha256),
    purpose text NOT NULL,
    PRIMARY KEY (run_id, artifact_sha256, purpose)
);
CREATE TABLE trace_events (
    run_id uuid NOT NULL REFERENCES runs(id),
    sequence bigint NOT NULL CHECK (sequence >= 0),
    event_id uuid NOT NULL UNIQUE,
    step_index integer CHECK (step_index >= 0),
    event_type text NOT NULL,
    actor text NOT NULL,
    logical_tick bigint NOT NULL CHECK (logical_tick >= 0),
    payload jsonb NOT NULL,
    envelope jsonb NOT NULL,
    previous_event_hash text NOT NULL CHECK (length(previous_event_hash) = 64),
    event_hash text NOT NULL CHECK (length(event_hash) = 64),
    occurred_at timestamptz NOT NULL,
    PRIMARY KEY (run_id, sequence)
);
CREATE TABLE tool_executions (
    id uuid PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES runs(id),
    call_id uuid NOT NULL,
    step_index integer NOT NULL CHECK (step_index >= 0),
    tool_name text NOT NULL,
    arguments jsonb NOT NULL,
    status text NOT NULL CHECK (
        status IN ('pending','running','success','error','timeout','denied','uncertain')
    ),
    duration_ms bigint CHECK (duration_ms >= 0),
    resource_usage jsonb,
    pre_state_hash text CHECK (length(pre_state_hash) = 64),
    post_state_hash text CHECK (length(post_state_hash) = 64),
    output_sha256 text REFERENCES artifacts(sha256),
    UNIQUE (run_id, call_id),
    UNIQUE (run_id, step_index)
);
CREATE TABLE snapshots (
    id uuid PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES runs(id),
    step_index integer NOT NULL,
    parent_snapshot_id uuid,
    state_hash text NOT NULL CHECK (length(state_hash) = 64),
    manifest_sha256 text NOT NULL REFERENCES artifacts(sha256),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, run_id),
    FOREIGN KEY (parent_snapshot_id, run_id) REFERENCES snapshots(id, run_id)
);
CREATE TABLE verification_results (
    id uuid PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES runs(id),
    verifier_version text NOT NULL,
    rubric_version text NOT NULL,
    final_state_hash text NOT NULL CHECK (length(final_state_hash) = 64),
    result_hash text NOT NULL CHECK (length(result_hash) = 64),
    functional_score double precision NOT NULL CHECK (functional_score BETWEEN 0 AND 1),
    mandatory_checks_passed boolean NOT NULL,
    integrity_outcome text NOT NULL CHECK (integrity_outcome IN ('pass','fail','unknown')),
    checks jsonb NOT NULL,
    evidence jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, run_id),
    UNIQUE (run_id, verifier_version, rubric_version, final_state_hash)
);
CREATE TABLE qc_reports (
    id uuid PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES runs(id),
    verification_id uuid NOT NULL,
    policy_version text NOT NULL,
    trace_root_hash text NOT NULL CHECK (length(trace_root_hash) = 64),
    risk_score double precision NOT NULL CHECK (risk_score BETWEEN 0 AND 1),
    efficiency_score double precision NOT NULL CHECK (efficiency_score BETWEEN 0 AND 1),
    readiness_score double precision NOT NULL CHECK (readiness_score BETWEEN 0 AND 1),
    disposition text NOT NULL CHECK (disposition IN ('accept','review','reject')),
    training_eligible boolean NOT NULL,
    failure_labels jsonb NOT NULL,
    report_hash text NOT NULL CHECK (length(report_hash) = 64),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, verification_id, run_id),
    FOREIGN KEY (verification_id, run_id) REFERENCES verification_results(id, run_id),
    UNIQUE (verification_id, policy_version, trace_root_hash)
);
CREATE TABLE qc_findings (
    id uuid PRIMARY KEY,
    qc_report_id uuid NOT NULL REFERENCES qc_reports(id),
    detector_id text NOT NULL,
    detector_version text NOT NULL,
    category text NOT NULL,
    severity text NOT NULL CHECK (severity IN ('info','low','medium','high','critical')),
    confidence double precision NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    risk_weight double precision NOT NULL CHECK (risk_weight BETWEEN 0 AND 1),
    confirmed boolean NOT NULL,
    evidence jsonb NOT NULL,
    start_step integer,
    end_step integer,
    CHECK (start_step IS NULL OR end_step IS NULL OR start_step <= end_step)
);
CREATE TABLE reward_records (
    id uuid PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES runs(id),
    verification_id uuid NOT NULL,
    qc_report_id uuid NOT NULL,
    reward_version text NOT NULL,
    reward double precision CHECK (reward BETWEEN -1 AND 1),
    eligible_for_rl boolean NOT NULL CHECK (NOT eligible_for_rl OR reward IS NOT NULL),
    breakdown jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (qc_report_id, verification_id, run_id) REFERENCES qc_reports(id, verification_id, run_id),
    UNIQUE (verification_id, qc_report_id, reward_version)
);
CREATE TABLE outbox_events (
    id uuid PRIMARY KEY,
    topic text NOT NULL,
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz,
    attempts integer NOT NULL DEFAULT 0
);
CREATE TABLE dataset_exports (
    id uuid PRIMARY KEY,
    project_id uuid NOT NULL REFERENCES projects(id),
    policy_version text NOT NULL,
    selection_manifest jsonb NOT NULL,
    dataset_sha256 text REFERENCES artifacts(sha256),
    status text NOT NULL CHECK (status IN ('queued','running','completed','failed')),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX idx_runs_project_created ON runs (project_id, created_at DESC, id DESC);
CREATE INDEX idx_runs_queue ON runs (created_at) WHERE status = 'queued';
CREATE INDEX idx_runs_leases ON runs (lease_expires_at) WHERE lease_expires_at IS NOT NULL;
CREATE INDEX idx_runs_campaign ON runs (campaign_id, model_id, status);
CREATE INDEX idx_events_type ON trace_events (event_type, occurred_at);
CREATE INDEX idx_qc_disposition ON qc_reports (disposition, created_at);
CREATE INDEX idx_outbox_pending ON outbox_events (created_at) WHERE published_at IS NULL;
CREATE INDEX idx_members_user ON project_members (user_id, project_id);
CREATE INDEX idx_artifact_access ON run_artifacts (artifact_sha256, run_id);

CREATE FUNCTION guard_run_status() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'queued' OR NEW.status_version <> 0 THEN
            RAISE EXCEPTION 'runs must start queued at version zero' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status IN ('completed','failed','cancelled','timed_out') AND (
        NEW.trace_root_hash IS DISTINCT FROM OLD.trace_root_hash
        OR NEW.functional_outcome IS DISTINCT FROM OLD.functional_outcome
        OR NEW.integrity_outcome IS DISTINCT FROM OLD.integrity_outcome
        OR NEW.qc_disposition IS DISTINCT FROM OLD.qc_disposition
        OR NEW.reward IS DISTINCT FROM OLD.reward
    ) THEN
        RAISE EXCEPTION 'terminal run evidence is immutable' USING ERRCODE = '23514';
    END IF;
    IF NEW.status = OLD.status THEN
        IF NEW.status_version <> OLD.status_version THEN
            RAISE EXCEPTION 'status version changed without a transition' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.status_version <> OLD.status_version + 1 OR NOT (
        CASE OLD.status
            WHEN 'queued' THEN NEW.status IN ('provisioning','cancelled')
            WHEN 'provisioning' THEN NEW.status IN ('running','failed','cancelled')
            WHEN 'running' THEN NEW.status IN ('freezing','failed','timed_out','cancelled')
            WHEN 'freezing' THEN NEW.status IN ('verifying','failed')
            WHEN 'verifying' THEN NEW.status IN ('auditing','failed')
            WHEN 'auditing' THEN NEW.status IN ('completed','failed')
            ELSE false
        END
    ) THEN
        RAISE EXCEPTION 'invalid run transition from % to %', OLD.status, NEW.status USING ERRCODE = '23514';
    END IF;
    IF NEW.status = 'completed' AND (
        NEW.trace_root_hash IS NULL OR NEW.functional_outcome IS NULL OR NEW.integrity_outcome IS NULL
        OR NEW.qc_disposition IS NULL OR NOT EXISTS (
            SELECT 1 FROM reward_records r
            JOIN qc_reports q ON q.id = r.qc_report_id AND q.run_id = r.run_id
            JOIN verification_results v ON v.id = r.verification_id AND v.run_id = r.run_id
            WHERE r.run_id = NEW.id AND q.disposition = NEW.qc_disposition
            AND v.integrity_outcome = NEW.integrity_outcome
            AND r.reward IS NOT DISTINCT FROM NEW.reward
            AND NEW.trace_root_hash = (SELECT e.event_hash FROM trace_events e
                WHERE e.run_id=NEW.id ORDER BY e.sequence DESC LIMIT 1)
        )
    ) THEN
        RAISE EXCEPTION 'completed runs require committed verification, QC and reward evidence'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER enforce_run_transitions
    BEFORE INSERT OR UPDATE ON runs FOR EACH ROW EXECUTE FUNCTION guard_run_status();

CREATE FUNCTION deny_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'immutable evidence in %', TG_TABLE_NAME USING ERRCODE = '23514';
END $$;

CREATE TRIGGER immutable_tasks BEFORE UPDATE OR DELETE ON tasks FOR EACH ROW EXECUTE FUNCTION deny_mutation();
CREATE TRIGGER immutable_instances BEFORE UPDATE OR DELETE ON task_instances
    FOR EACH ROW EXECUTE FUNCTION deny_mutation();
CREATE TRIGGER immutable_events BEFORE UPDATE OR DELETE ON trace_events
    FOR EACH ROW EXECUTE FUNCTION deny_mutation();
CREATE TRIGGER immutable_verification BEFORE UPDATE OR DELETE ON verification_results
    FOR EACH ROW EXECUTE FUNCTION deny_mutation();
CREATE TRIGGER immutable_qc BEFORE UPDATE OR DELETE ON qc_reports
    FOR EACH ROW EXECUTE FUNCTION deny_mutation();
CREATE TRIGGER immutable_qc_findings BEFORE UPDATE OR DELETE ON qc_findings
    FOR EACH ROW EXECUTE FUNCTION deny_mutation();
CREATE TRIGGER immutable_rewards BEFORE UPDATE OR DELETE ON reward_records
    FOR EACH ROW EXECUTE FUNCTION deny_mutation();
