-- Only identities, organization metadata and administrative events belong here.
CREATE TABLE IF NOT EXISTS organizations (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    plan TEXT NOT NULL DEFAULT 'Trial' CHECK (plan IN ('Trial','Standard','Plus')),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1)),
    display_version INTEGER NOT NULL DEFAULT 1,
    created_at INTEGER NOT NULL DEFAULT (unixepoch())
);
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY,
    org TEXT NOT NULL REFERENCES organizations(id),
    username TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('super','admin','staff')),
    password TEXT,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0,1)),
    invite BLOB UNIQUE,
    expires INTEGER,
    UNIQUE (org, username),
    CHECK ((role = 'super') = (org = 'platform'))
);
CREATE TABLE IF NOT EXISTS sessions (
    digest BLOB PRIMARY KEY,
    account INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    expires INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS account_sessions ON sessions(account);
CREATE TABLE IF NOT EXISTS failures (
    key BLOB PRIMARY KEY,
    attempts INTEGER NOT NULL,
    expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    org TEXT NOT NULL REFERENCES organizations(id),
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    created_at INTEGER NOT NULL DEFAULT (unixepoch())
);
CREATE INDEX IF NOT EXISTS recent_events ON events(org,id);
