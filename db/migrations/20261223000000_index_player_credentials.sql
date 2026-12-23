-- migrate:up
CREATE UNIQUE INDEX users_player_password_hash_unique ON Users(password_hash)
WHERE username IS NULL AND role = 'player';

-- migrate:down
DROP INDEX users_player_password_hash_unique;
