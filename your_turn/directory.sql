CREATE TABLE IF NOT EXISTS clinics (
    key TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE
);
INSERT OR IGNORE INTO clinics VALUES ('', 'Main clinic');

CREATE TABLE IF NOT EXISTS staff_accounts (
    username TEXT PRIMARY KEY NOT NULL,
    clinic TEXT NOT NULL REFERENCES clinics(key),
    password_hash TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    version INTEGER NOT NULL DEFAULT 1,
    CHECK (username != 'owner'),
    CHECK (password_hash IS NOT NULL OR username = 'staff')
);
-- NULL keeps the original staff credential until the owner changes it.
INSERT OR IGNORE INTO staff_accounts (username, clinic) VALUES ('staff', '');
