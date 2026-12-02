-- migrate:up
CREATE UNIQUE INDEX users_username_unique ON Users(username);
CREATE INDEX events_team_date ON Events(team_id, date);
CREATE INDEX announcements_team_date_id ON Announcements(team_id, date DESC, id DESC);
CREATE INDEX games_team ON Games(team_id);
CREATE INDEX files_team_filename ON Files(team_id, filename);

-- migrate:down
DROP INDEX files_team_filename;
DROP INDEX games_team;
DROP INDEX announcements_team_date_id;
DROP INDEX events_team_date;
DROP INDEX users_username_unique;
