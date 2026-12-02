CREATE TABLE IF NOT EXISTS spike_team (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);
INSERT OR IGNORE INTO spike_team VALUES (1, 'Spike Team One'), (2, 'Spike Team Two');
CREATE TABLE IF NOT EXISTS spike_batch (
    token TEXT PRIMARY KEY
);
INSERT OR IGNORE INTO Teams (id, year, name)
VALUES (1, 2026, 'Spike Team One'), (2, 2026, 'Spike Team Two'), (3, 2026, 'Empty Team');
INSERT OR IGNORE INTO Users (id, username, display_name, password_hash, role)
VALUES (1, 'spike-coach', 'Spike Coach', 'fixture-only', 'coach');
INSERT OR IGNORE INTO Teams (id, year, name) VALUES (100, 2026, 'Unrelated Team');
WITH RECURSIVE series(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM series WHERE n < 512)
INSERT OR IGNORE INTO Events (id, name, date, location, team_id)
SELECT -n, 'Fixture', '2026-12-01 00:00:00', 'Gym', CASE WHEN n <= 12 THEN 1 ELSE 100 END
FROM series;
INSERT OR IGNORE INTO Games (id, opponent_name, event_id, team_id)
SELECT id, 'Fixture', id, team_id FROM Events WHERE id < 0;
INSERT OR IGNORE INTO Announcements (id, author, message, date, team_id)
SELECT id, 'spike-coach', 'Fixture', '2026-12-01', team_id FROM Events WHERE id < 0;
INSERT OR IGNORE INTO Files (id, filename, file_path, team_id)
SELECT id, 'Fixture.pdf', 'fixture.pdf', team_id FROM Events WHERE id < 0;
INSERT OR IGNORE INTO Games (id, opponent_name, event_id, team_id)
VALUES (-513, 'Legacy team-link fixture', -512, 1);
CREATE TABLE IF NOT EXISTS spike_files_no_index (
    id INTEGER PRIMARY KEY,
    filename TEXT NOT NULL,
    file_path TEXT NOT NULL,
    team_id INTEGER NOT NULL REFERENCES Teams(id)
);
