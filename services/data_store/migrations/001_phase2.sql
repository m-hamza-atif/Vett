CREATE TABLE users (
    id uuid PRIMARY KEY,
    email text NOT NULL UNIQUE,
    password_hash text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE profiles (
    user_id uuid PRIMARY KEY REFERENCES users(id),
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    fields jsonb NOT NULL
);

CREATE TABLE ideas (
    user_id uuid NOT NULL REFERENCES users(id),
    id uuid NOT NULL,
    title text NOT NULL,
    next_version integer NOT NULL DEFAULT 1 CHECK (next_version >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, id)
);

CREATE TABLE runs (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id),
    mode text NOT NULL CHECK (mode IN ('discover', 'validate')),
    request jsonb NOT NULL,
    profile_version integer NOT NULL,
    status text NOT NULL CHECK (status IN ('queued','running','needs_answer','needs_approval','complete','failed')),
    result jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    next_check timestamptz NOT NULL DEFAULT now(),
    UNIQUE (user_id, id)
);
CREATE INDEX runs_active ON runs (next_check) WHERE status NOT IN ('complete','failed');

CREATE TABLE idea_versions (
    user_id uuid NOT NULL,
    idea_id uuid NOT NULL,
    version integer NOT NULL CHECK (version >= 1),
    run_id uuid NOT NULL,
    upstream_version integer NOT NULL CHECK (upstream_version >= 1),
    idea_text text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, idea_id, version),
    UNIQUE (run_id, idea_id, upstream_version),
    FOREIGN KEY (user_id, idea_id) REFERENCES ideas(user_id, id),
    FOREIGN KEY (user_id, run_id) REFERENCES runs(user_id, id)
);
CREATE INDEX idea_versions_run ON idea_versions (user_id, run_id, idea_id, version DESC);

CREATE TABLE verdicts (
    user_id uuid NOT NULL,
    idea_id uuid NOT NULL,
    version integer NOT NULL,
    label text NOT NULL,
    result jsonb NOT NULL,
    evidence jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, idea_id, version),
    FOREIGN KEY (user_id, idea_id, version) REFERENCES idea_versions(user_id, idea_id, version)
);
CREATE INDEX verdicts_observed ON verdicts (created_at, label);

CREATE TABLE dimension_scores (
    user_id uuid NOT NULL,
    idea_id uuid NOT NULL,
    version integer NOT NULL,
    dimension text NOT NULL,
    result jsonb NOT NULL,
    PRIMARY KEY (user_id, idea_id, version, dimension),
    FOREIGN KEY (user_id, idea_id, version) REFERENCES verdicts(user_id, idea_id, version)
);

CREATE TABLE approvals (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES runs(id),
    approved boolean NOT NULL,
    budget jsonb,
    delivered boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX approvals_run ON approvals (run_id, id);

CREATE TABLE conversations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES runs(id),
    kind text NOT NULL,
    content jsonb NOT NULL,
    delivered boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX conversations_run ON conversations (run_id, id);

CREATE TABLE run_events (
    run_id uuid NOT NULL REFERENCES runs(id),
    event_id bigint NOT NULL CHECK (event_id > 0),
    frame text NOT NULL,
    PRIMARY KEY (run_id, event_id)
);

CREATE TABLE traces_index (
    run_id uuid NOT NULL,
    step_id text NOT NULL,
    observed_at timestamptz NOT NULL,
    record jsonb NOT NULL,
    PRIMARY KEY (run_id, step_id)
);
CREATE INDEX traces_time ON traces_index (observed_at);
CREATE TABLE trace_exports (
    run_id uuid PRIMARY KEY,
    pending boolean NOT NULL DEFAULT true
);
CREATE INDEX trace_exports_pending ON trace_exports (run_id) WHERE pending;

CREATE TABLE drift_baselines (
    kind text PRIMARY KEY,
    observed_at timestamptz NOT NULL DEFAULT now(),
    provenance text NOT NULL,
    payload jsonb NOT NULL
);
