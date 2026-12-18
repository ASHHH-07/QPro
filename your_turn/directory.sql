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

CREATE TABLE IF NOT EXISTS plans(
 name TEXT PRIMARY KEY, seats INTEGER NOT NULL, branches INTEGER NOT NULL,
 price INTEGER NOT NULL DEFAULT 0, days INTEGER NOT NULL DEFAULT 30);
INSERT OR IGNORE INTO plans(name,seats,branches) VALUES ('Trial',5,1),('Standard',20,5),('Plus',100,25);
CREATE TABLE IF NOT EXISTS registrations(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, code TEXT UNIQUE NOT NULL, contact TEXT NOT NULL,
 created INTEGER NOT NULL DEFAULT (unixepoch()));
CREATE TABLE IF NOT EXISTS invoices(
 id TEXT PRIMARY KEY, org TEXT NOT NULL REFERENCES organizations(id), plan TEXT NOT NULL,
 amount INTEGER NOT NULL, days INTEGER NOT NULL, created INTEGER NOT NULL DEFAULT (unixepoch()),
 checkout TEXT UNIQUE, paid INTEGER, reference TEXT UNIQUE, attempt INTEGER NOT NULL DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS one_unpaid ON invoices(org) WHERE paid IS NULL;
CREATE TABLE IF NOT EXISTS support(
 id INTEGER PRIMARY KEY, org TEXT NOT NULL REFERENCES organizations(id), message TEXT NOT NULL,
 reply TEXT, created INTEGER NOT NULL DEFAULT (unixepoch()));

CREATE TABLE IF NOT EXISTS worker_status(id INTEGER PRIMARY KEY, maintenance INTEGER);

-- Only imported clinics have old printed ticket paths.
CREATE TABLE IF NOT EXISTS legacy_clinics(
    clinic TEXT PRIMARY KEY NOT NULL,
    org TEXT UNIQUE NOT NULL REFERENCES organizations(id)
);
