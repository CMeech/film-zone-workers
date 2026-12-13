def team_queries(team_id):
    return {
        "events": (
            "events",
            """
            SELECT id, name, details, date, location, duration, team_id, event_type
            FROM events WHERE team_id = ? AND date >= ? AND date < ? ORDER BY date
            """,
            (team_id, "2026-12-01", "2026-12-02"),
        ),
        "announcement_count": (
            "Announcements a",
            "SELECT COUNT(*) FROM Announcements a WHERE a.team_id = ?",
            (team_id,),
        ),
        "announcement_page": (
            "Announcements a",
            """
            SELECT a.id, a.author, u.display_name, a.message, a.date, a.team_id, a.title
            FROM Announcements a JOIN Users u ON a.author = u.username
            WHERE a.team_id = ? ORDER BY a.date DESC, a.id DESC LIMIT ? OFFSET ?
            """,
            (team_id, 5, 5),
        ),
        "games": (
            "Games g",
            """
            SELECT g.id, NULL as game_data, g.opponent_name, g.final_score,
                   g.event_id, g.team_id, g.is_home, g.video_url, e.date
            FROM Games g LEFT JOIN Events e ON e.id = g.event_id AND e.team_id = g.team_id
            WHERE g.team_id = ? ORDER BY (e.date IS NULL) ASC, e.date DESC, g.id DESC
            """,
            (team_id,),
        ),
        "files": (
            "Files",
            "SELECT id, filename, file_path, team_id FROM Files WHERE team_id = ? ORDER BY filename",
            (team_id,),
        ),
    }


def measure_team_queries(db, run_sync, team_id):
    def measure(sql, params):
        result = run_sync(db.prepare(sql).bind(*params).all())
        plan = run_sync(db.prepare("EXPLAIN QUERY PLAN " + sql).bind(*params).all())
        return {
            "rows_read": result.meta.rows_read,
            "plan": [step.detail for step in plan.results],
        }

    observations = {}
    for name, (table, sql, params) in team_queries(team_id).items():
        baseline = sql.replace(f"FROM {table}", f"FROM {table} NOT INDEXED", 1)
        observations[name] = {
            "scan": measure(baseline, params),
            "indexed": measure(sql, params),
        }
    return observations


def measure_file_insert_writes(db, run_sync, team_id, token):
    statements = []
    for table in ("spike_files_no_index", "Files"):
        statements.extend([
            db.prepare(f"INSERT INTO {table} (filename, file_path, team_id) VALUES (?, ?, ?)")
            .bind(token, token, team_id),
            db.prepare(f"DELETE FROM {table} WHERE team_id = ? AND file_path = ?")
            .bind(team_id, token),
        ])
    results = run_sync(db.batch(statements))
    return {
        "scan": results[0].meta.rows_written,
        "indexed": results[2].meta.rows_written,
        "indexed_cleanup": results[3].meta.rows_written,
    }


def measure_file_delete(db, run_sync, team_id, token):
    insert = db.prepare("INSERT INTO Files (filename, file_path, team_id) VALUES (?, ?, ?) RETURNING id")
    row = run_sync(insert.bind(token, token, team_id).first())
    statement = "DELETE FROM Files WHERE id = ? AND team_id = ? AND file_path = ?"
    params = (row.id, team_id, token)
    plan = run_sync(db.prepare("EXPLAIN QUERY PLAN " + statement).bind(*params).all())
    result = run_sync(db.prepare(statement).bind(*params).run())
    return {"rows_read": result.meta.rows_read, "rows_written": result.meta.rows_written,
            "plan": [step.detail for step in plan.results]}
