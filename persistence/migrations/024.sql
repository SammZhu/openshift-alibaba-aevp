CREATE TABLE cloud_environments (
  slug text PRIMARY KEY, revision bigint NOT NULL, state jsonb NOT NULL
);
CREATE TABLE cloud_events (
  slug text REFERENCES cloud_environments, revision bigint NOT NULL,
  happened timestamptz NOT NULL DEFAULT now(), actor text NOT NULL,
  operation text NOT NULL, PRIMARY KEY(slug, revision)
);
