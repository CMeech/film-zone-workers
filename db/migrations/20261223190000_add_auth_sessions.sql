-- migrate:up
CREATE TABLE AuthSessions (
    token TEXT PRIMARY KEY NOT NULL,
    user_id INTEGER NOT NULL REFERENCES Users(id) ON DELETE CASCADE,
    profile TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE INDEX auth_sessions_user ON AuthSessions(user_id);
CREATE INDEX auth_sessions_expiry ON AuthSessions(expires_at);

-- Run revocation inside the original write, including administrative SQL.
CREATE TRIGGER revoke_account_sessions AFTER UPDATE OF password_hash ON Users
BEGIN
    DELETE FROM AuthSessions WHERE user_id = NEW.id;
END;

CREATE TRIGGER revoke_role_sessions AFTER UPDATE OF role ON Users
WHEN OLD.role IS NOT NEW.role
BEGIN
    DELETE FROM AuthSessions WHERE user_id = NEW.id;
END;

CREATE TRIGGER revoke_sessions_on_team_insert AFTER INSERT ON UserTeams
BEGIN
    DELETE FROM AuthSessions WHERE user_id = NEW.user_id;
END;

CREATE TRIGGER revoke_sessions_on_team_delete AFTER DELETE ON UserTeams
BEGIN
    DELETE FROM AuthSessions WHERE user_id = OLD.user_id;
END;

CREATE TRIGGER revoke_sessions_on_team_update AFTER UPDATE ON UserTeams
WHEN OLD.user_id IS NOT NEW.user_id OR OLD.team_id IS NOT NEW.team_id
BEGIN
    DELETE FROM AuthSessions WHERE user_id IN (OLD.user_id, NEW.user_id);
END;

-- migrate:down
DROP TRIGGER revoke_sessions_on_team_update;
DROP TRIGGER revoke_sessions_on_team_delete;
DROP TRIGGER revoke_sessions_on_team_insert;
DROP TRIGGER revoke_role_sessions;
DROP TRIGGER revoke_account_sessions;
DROP TABLE AuthSessions;
