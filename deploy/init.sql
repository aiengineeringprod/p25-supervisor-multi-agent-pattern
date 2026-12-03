-- Schema for P25. The API runs these statements at startup too (IF NOT EXISTS), so this file is idempotent.

CREATE TABLE IF NOT EXISTS runs_v1 (
      id uuid PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      caller_id varchar(80) NOT NULL,
      role varchar(16) NOT NULL CHECK (role IN ('reader','operator','steward')),
      purpose varchar(200) NOT NULL,
      scenario varchar(64) NOT NULL,
      task_hash char(64) NOT NULL,
      task_preview varchar(120) NOT NULL,
      status varchar(16) NOT NULL CHECK (status IN ('queued','running','completed','failed')),
      termination_reason varchar(32),
      error_code varchar(64),
      error_message varchar(300),
      answer varchar(1000),
      citations jsonb NOT NULL DEFAULT '[]',
      route_path jsonb NOT NULL DEFAULT '[]',
      evidence jsonb NOT NULL DEFAULT '[]',
      limits jsonb NOT NULL,
      usage jsonb NOT NULL DEFAULT '{}',
      estimated_cost_usd double precision NOT NULL DEFAULT 0,
      idempotency_key varchar(128),
      fingerprint char(64),
      correlation_id varchar(64) NOT NULL,
      trace_id char(32) NOT NULL,
      cancel_requested boolean NOT NULL DEFAULT false,
      created_at timestamptz NOT NULL,
      started_at timestamptz,
      finished_at timestamptz,
      updated_at timestamptz NOT NULL,
      CONSTRAINT uq_run_idempotency UNIQUE (tenant_id, idempotency_key)
    );

CREATE INDEX IF NOT EXISTS runs_tenant_created_idx ON runs_v1 (tenant_id, created_at DESC);

CREATE TABLE IF NOT EXISTS run_events_v1 (
      id bigserial PRIMARY KEY,
      run_id uuid NOT NULL REFERENCES runs_v1(id) ON DELETE CASCADE,
      seq integer NOT NULL,
      span_id char(16) NOT NULL,
      kind varchar(16) NOT NULL,
      actor varchar(80) NOT NULL,
      subject varchar(120) NOT NULL,
      outcome varchar(16) NOT NULL,
      summary varchar(240) NOT NULL,
      detail jsonb NOT NULL DEFAULT '{}',
      offset_ms integer NOT NULL DEFAULT 0 CHECK (offset_ms >= 0),
      duration_ms integer NOT NULL DEFAULT 0 CHECK (duration_ms >= 0),
      created_at timestamptz NOT NULL,
      UNIQUE (run_id, seq)
    );

CREATE TABLE IF NOT EXISTS side_effects_v1 (
      tenant_id varchar(80) NOT NULL,
      idempotency_key varchar(128) NOT NULL,
      worker varchar(40) NOT NULL,
      result jsonb NOT NULL,
      created_at timestamptz NOT NULL,
      PRIMARY KEY (tenant_id, idempotency_key, worker)
    );
