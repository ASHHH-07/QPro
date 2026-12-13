CREATE TABLE IF NOT EXISTS counters (
    id INTEGER PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY,
    number INTEGER NOT NULL UNIQUE CHECK (number > 0),
    token_hash BLOB NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'called', 'closed')),
    issued_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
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

INSERT INTO counters (id) VALUES (1), (2) ON CONFLICT (id) DO NOTHING;
