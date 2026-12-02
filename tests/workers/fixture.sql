CREATE TABLE IF NOT EXISTS spike_team (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);
INSERT OR IGNORE INTO spike_team VALUES (1, 'Spike Team One'), (2, 'Spike Team Two');
CREATE TABLE IF NOT EXISTS spike_batch (
    token TEXT PRIMARY KEY
);
