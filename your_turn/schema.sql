-- Reject a misplaced backup even if the file has the expected name.
CREATE TABLE IF NOT EXISTS queue_identity (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    organization TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS counters (
    id INTEGER PRIMARY KEY,
    -- A retired counter keeps its ID for call history and releases its number.
    slot INTEGER UNIQUE CHECK (slot > 0),
    name TEXT,
    category TEXT NOT NULL DEFAULT 'Normal'
);

CREATE TABLE IF NOT EXISTS ticket_numbering (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    series INTEGER NOT NULL CHECK (series >= 0),
    next_number INTEGER NOT NULL CHECK (next_number >= 0)
);

CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY,
    series INTEGER NOT NULL DEFAULT 0,
    number INTEGER NOT NULL CHECK (number >= 0),
    category TEXT NOT NULL DEFAULT 'Normal',
    token_hash BLOB NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'called', 'closed')),
    issued_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    UNIQUE (series, number)
);

CREATE INDEX IF NOT EXISTS waiting_order ON tickets (id) WHERE status = 'waiting';

CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY,
    ticket_id INTEGER NOT NULL UNIQUE REFERENCES tickets(id),
    counter_id INTEGER NOT NULL REFERENCES counters(id),
    called_at INTEGER NOT NULL,
    closed_at INTEGER
);

CREATE UNIQUE INDEX IF NOT EXISTS one_active_call_per_counter
    ON calls(counter_id) WHERE closed_at IS NULL;

CREATE TABLE IF NOT EXISTS push_subscriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
    endpoint TEXT NOT NULL,
    p256dh TEXT NOT NULL,
    auth TEXT NOT NULL,
    language TEXT NOT NULL CHECK (language IN (
        'en','hi','ml','ta','kn','te','mr','bn','fr','de','es','pt','it','ar'
    )),
    expires_at INTEGER NOT NULL,
    UNIQUE (ticket_id, endpoint)
);

CREATE INDEX IF NOT EXISTS push_expiry ON push_subscriptions (expires_at);

CREATE TABLE IF NOT EXISTS pending_alerts (
    call_id INTEGER NOT NULL REFERENCES calls(id) ON DELETE CASCADE,
    subscription_id INTEGER NOT NULL REFERENCES push_subscriptions(id) ON DELETE CASCADE,
    PRIMARY KEY (call_id, subscription_id)
);

CREATE TABLE IF NOT EXISTS preferences (
 id INTEGER PRIMARY KEY CHECK(id=1), title TEXT NOT NULL DEFAULT '', logo TEXT DEFAULT '',
 prefix TEXT DEFAULT '', announcement TEXT DEFAULT '', zone TEXT DEFAULT 'Asia/Kolkata',
 opens TEXT DEFAULT '', closes TEXT DEFAULT '', holidays TEXT DEFAULT '',
 self_service INTEGER DEFAULT 0, automatic INTEGER DEFAULT 0, last_day TEXT DEFAULT '',
 retention INTEGER DEFAULT 0, theme TEXT DEFAULT 'jade'
);
INSERT OR IGNORE INTO preferences(id) VALUES(1);

CREATE TABLE IF NOT EXISTS service (
 ticket INTEGER PRIMARY KEY REFERENCES tickets(id) ON DELETE CASCADE,
 priority INTEGER NOT NULL DEFAULT 0, issuer TEXT, operator TEXT, desk TEXT,
 outcome TEXT, rating INTEGER, repeats INTEGER NOT NULL DEFAULT 0);

CREATE TABLE IF NOT EXISTS activity (
 id INTEGER PRIMARY KEY, at INTEGER DEFAULT (unixepoch()), actor TEXT NOT NULL, action TEXT NOT NULL,
 item TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ticket_dates ON tickets(issued_at);

CREATE TABLE IF NOT EXISTS join_requests(
 digest BLOB PRIMARY KEY, issued_at INTEGER NOT NULL DEFAULT (unixepoch()));
CREATE TABLE IF NOT EXISTS issued_ids(
 id INTEGER PRIMARY KEY CHECK(id=1), last_id INTEGER NOT NULL);
INSERT OR IGNORE INTO issued_ids SELECT 1,coalesce(max(id),0) FROM tickets;

-- Revisions protect the operator's confirmation across simultaneous desks.
CREATE TABLE IF NOT EXISTS queue_state (
    id INTEGER PRIMARY KEY CHECK (id=1),
    revision INTEGER NOT NULL DEFAULT 0
);
INSERT OR IGNORE INTO queue_state (id) VALUES (1);
CREATE TRIGGER IF NOT EXISTS issued_revision AFTER INSERT ON tickets
BEGIN UPDATE queue_state SET revision=revision+1; END;
CREATE TRIGGER IF NOT EXISTS status_revision AFTER UPDATE OF status ON tickets
BEGIN UPDATE queue_state SET revision=revision+1; END;
CREATE TRIGGER IF NOT EXISTS series_revision AFTER UPDATE OF series ON ticket_numbering
BEGIN UPDATE queue_state SET revision=revision+1; END;
CREATE TRIGGER IF NOT EXISTS recall_revision AFTER UPDATE OF repeats ON service
BEGIN UPDATE queue_state SET revision=revision+1; END;
CREATE TRIGGER IF NOT EXISTS counter_revision AFTER UPDATE ON counters
BEGIN UPDATE queue_state SET revision=revision+1; END;
CREATE TRIGGER IF NOT EXISTS new_counter_revision AFTER INSERT ON counters
BEGIN UPDATE queue_state SET revision=revision+1; END;
