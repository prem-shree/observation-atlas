CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE sources (
  id                   text PRIMARY KEY CHECK (id ~ '^[a-z0-9_]{2,48}$'),
  name                 text NOT NULL,
  organization         text NOT NULL,
  adapter              text NOT NULL,
  category             text NOT NULL,
  homepage             text,
  api_endpoint         text NOT NULL,
  docs_url             text,
  auth                 text NOT NULL DEFAULT 'none',
  required_env         text[] NOT NULL DEFAULT '{}',
  license_name         text NOT NULL,
  license_url          text,
  license_tier         text NOT NULL CHECK (license_tier IN ('public_domain','open_attribution','open_share_alike','restricted','demo')),
  terms_url            text,
  attribution_text     text NOT NULL,
  attribution_url      text,
  rate_limit           text,
  update_frequency     text,
  coverage             text,
  coverage_bbox        double precision[],
  data_format          text,
  redistribution       boolean NOT NULL DEFAULT false,
  media_policy         text NOT NULL DEFAULT 'none' CHECK (media_policy IN ('none','link_only','proxy','direct')),
  allowed_hosts        text[] NOT NULL DEFAULT '{}',
  interval_sec         integer NOT NULL CHECK (interval_sec > 0),
  min_interval_sec     integer NOT NULL CHECK (min_interval_sec > 0),
  daily_budget         integer,
  enabled              boolean NOT NULL DEFAULT true,
  managed              boolean NOT NULL DEFAULT true,   -- true: defined by the code registry
  config               jsonb NOT NULL DEFAULT '{}',
  notes                text,
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now(),
  CHECK (interval_sec >= min_interval_sec)
);

CREATE TABLE source_health (
  source_id            text PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE,
  state                text NOT NULL DEFAULT 'pending'
                       CHECK (state IN ('pending','healthy','degraded','quarantined','awaiting_credentials')),
  consecutive_failures integer NOT NULL DEFAULT 0,
  last_attempt_at      timestamptz,
  last_success_at      timestamptz,
  next_run_at          timestamptz NOT NULL DEFAULT now(),
  quarantined_at       timestamptz,
  last_error           text,
  latency_ms           double precision,
  runs_total           bigint NOT NULL DEFAULT 0,
  failures_total       bigint NOT NULL DEFAULT 0,
  last_records         integer NOT NULL DEFAULT 0
);

CREATE TABLE ingestion_runs (
  id           bigserial PRIMARY KEY,
  source_id    text NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  started_at   timestamptz NOT NULL,
  finished_at  timestamptz NOT NULL,
  status       text NOT NULL CHECK (status IN ('ok','unchanged','error')),
  fetched      integer NOT NULL DEFAULT 0,
  upserted     integer NOT NULL DEFAULT 0,
  rejected     integer NOT NULL DEFAULT 0,
  duplicates   integer NOT NULL DEFAULT 0,
  latency_ms   integer NOT NULL DEFAULT 0,
  bytes        bigint NOT NULL DEFAULT 0,
  error        text
);
CREATE INDEX ingestion_runs_source_idx ON ingestion_runs (source_id, started_at DESC);
CREATE INDEX ingestion_runs_started_idx ON ingestion_runs (started_at);

CREATE TABLE observations (
  id                   text PRIMARY KEY CHECK (id ~ '^[a-z0-9_]+:[A-Za-z0-9._-]{1,120}$'),
  source_id            text NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  source_type          text NOT NULL CHECK (source_type IN ('stream','snapshot','track','static_location')),
  category             text NOT NULL CHECK (category IN
                       ('traffic_camera','webcam','aviation','maritime','weather','satellite','infrastructure')),
  subcategory          text NOT NULL,
  name                 text NOT NULL,
  latitude             double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
  longitude            double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
  geom                 geometry(Point, 4326) GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)) STORED,
  -- Web-mercator unit square, precomputed so clustering is plain arithmetic.
  mx                   double precision GENERATED ALWAYS AS ((longitude + 180.0) / 360.0) STORED,
  my                   double precision GENERATED ALWAYS AS
                       (0.5 - ln(tan(pi()/4 + radians(greatest(-85.0511, least(85.0511, latitude)))/2)) / (2*pi())) STORED,
  heading              double precision CHECK (heading >= 0 AND heading < 360),
  altitude             double precision,
  observed_at          timestamptz,
  last_seen            timestamptz NOT NULL,
  refresh_interval_sec integer,
  attribution_url      text,
  license_tier         text NOT NULL,
  availability_status  text NOT NULL DEFAULT 'available'
                       CHECK (availability_status IN ('available','offline','unavailable','expired','removed','demo')),
  codes                text[] NOT NULL DEFAULT '{}',
  value_label          text,
  metadata             jsonb NOT NULL DEFAULT '{}',
  track_at             timestamptz,
  track_lat            double precision,
  track_lon            double precision,
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now()
) WITH (fillfactor = 80);
CREATE INDEX observations_geom_idx     ON observations USING gist (geom);
CREATE INDEX observations_category_idx ON observations (category, subcategory);
CREATE INDEX observations_source_idx   ON observations (source_id, last_seen);
CREATE INDEX observations_last_seen_idx ON observations (last_seen);
CREATE INDEX observations_observed_idx ON observations (observed_at);
CREATE INDEX observations_name_trgm    ON observations USING gin (name gin_trgm_ops);
CREATE INDEX observations_codes_idx    ON observations USING gin (codes);

-- Positions and readings recorded by this deployment. Nothing is back-filled or interpolated.
CREATE TABLE track_points (
  observation_id text NOT NULL REFERENCES observations(id) ON DELETE CASCADE,
  observed_at    timestamptz NOT NULL,
  latitude       double precision NOT NULL,
  longitude      double precision NOT NULL,
  altitude       double precision,
  heading        double precision,
  speed          double precision,
  data           jsonb,
  PRIMARY KEY (observation_id, observed_at)
);
CREATE INDEX track_points_time_idx ON track_points USING brin (observed_at) WITH (pages_per_range = 32);

CREATE TABLE orbital_elements (
  observation_id text PRIMARY KEY REFERENCES observations(id) ON DELETE CASCADE,
  norad_id       integer NOT NULL,
  epoch          timestamptz NOT NULL,
  omm            jsonb NOT NULL
);

CREATE TABLE places (
  id         bigint PRIMARY KEY,
  kind       text NOT NULL CHECK (kind IN ('city','country')),
  name       text NOT NULL,
  ascii_name text NOT NULL,
  country    text,
  latitude   double precision NOT NULL,
  longitude  double precision NOT NULL,
  population bigint NOT NULL DEFAULT 0,
  bbox       double precision[]
);
CREATE INDEX places_name_trgm ON places USING gin (ascii_name gin_trgm_ops);
CREATE INDEX places_prefix_idx ON places (lower(ascii_name) text_pattern_ops);

-- Governance
CREATE TABLE source_reviews (
  id          bigserial PRIMARY KEY,
  source_id   text NOT NULL,
  name        text NOT NULL,
  decision    text NOT NULL CHECK (decision IN ('approved','approved_metadata_only','approved_credentials_required','rejected','removed')),
  basis       text NOT NULL,
  terms_url   text,
  reviewer    text NOT NULL,
  reviewed_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (source_id, decision, basis)
);
CREATE TABLE blocklist (
  id         bigserial PRIMARY KEY,
  kind       text NOT NULL CHECK (kind IN ('observation','source','host','client')),
  value      text NOT NULL,
  reason     text NOT NULL,
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (kind, value)
);
CREATE TABLE takedown_requests (
  id             bigserial PRIMARY KEY,
  observation_id text,
  source_id      text,
  contact        text NOT NULL,
  reason         text NOT NULL,
  status         text NOT NULL DEFAULT 'open' CHECK (status IN ('open','accepted','declined')),
  resolution     text,
  created_at     timestamptz NOT NULL DEFAULT now(),
  resolved_at    timestamptz
);
CREATE TABLE audit_log (
  id      bigserial PRIMARY KEY,
  at      timestamptz NOT NULL DEFAULT now(),
  actor   text NOT NULL,
  action  text NOT NULL,
  target  text,
  details jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX audit_log_at_idx ON audit_log (at DESC);
-- The audit trail is append-only, including for the application role.
CREATE FUNCTION audit_log_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'audit_log is append-only'; END $$;
CREATE TRIGGER audit_log_no_change BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_log_immutable();
