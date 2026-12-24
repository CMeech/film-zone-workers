INSERT INTO Teams (id, year, name) VALUES
  (101, 2026, 'Falcons Varsity'),
  (102, 2026, 'Falcons Junior Varsity');

INSERT INTO Users (id, username, display_name, password_hash, role) VALUES
  (1, 'browser-admin', 'Browser Admin', '<admin-pass>', 'admin'),
  (2, 'browser-coach', 'Browser Coach', '<coach-pass>', 'coach'),
  (3, NULL, 'Falcons Players', '<player-access>', 'player'),
  (4, 'away-coach', 'Away Coach', '<away-coach-pass>', 'coach'),
  (5, NULL, 'Away Players', '<away-player-access>', 'player');
INSERT INTO UserTeams VALUES (1, 101), (1, 102), (2, 101), (3, 101), (3, 102), (4, 102), (5, 102);

INSERT INTO Players (id, name, number, position, birth_year) VALUES
  (201, 'Alex Morgan', 3, 'Setter', 2009),
  (202, 'Jordan Lee', 7, 'Outside', 2008),
  (203, 'Sam Rivera', 12, 'Middle', 2009);
INSERT INTO Rosters (team_id, player_id) VALUES (101, 201), (101, 202), (101, 203);

INSERT INTO Announcements (id, author, message, date, team_id, title) VALUES
  (301, 'browser-coach', 'Bring both jerseys and a water bottle.', '2026-08-15', 101, 'Tournament reminder'),
  (302, 'browser-coach', 'Practice starts thirty minutes earlier.', '2026-08-14', 101, 'Schedule update'),
  (303, 'browser-admin', 'Junior Varsity only announcement.', '2026-08-15', 102, 'Junior Varsity notices');

INSERT INTO Events (id, name, details, date, location, duration, team_id, event_type) VALUES
  (401, 'Practice', 'Serve receive and transition', '2026-08-19 17:30:00', 'North Gym', 120, 101, 'Practice'),
  (402, 'Falcons vs Tigers', 'League match', '2026-08-22 19:00:00', 'Home Gym', 120, 101, 'Game');

INSERT INTO Games (id, opponent_name, is_home, final_score, event_id, team_id, video_url) VALUES
  (501, 'Tigers', 1, '3-1', 402, 101, NULL);

INSERT INTO Files (id, filename, file_path, team_id) VALUES
  (601, 'team-guide.pdf', 'team-101/00000000000000000000000000000601', 101),
  (602, 'missing.pdf', 'team-101/00000000000000000000000000000602', 101),
  (603, 'rotation.pptx', 'team-101/00000000000000000000000000000603', 101);
