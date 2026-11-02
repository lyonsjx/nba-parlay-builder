"""Read the newest collected observation per contract category before payload IO.

Never selects an older successful board instead of a newer withdrawal/error.
All archived scans remain unchanged. No provider calls or schema migrations.
"""
def research_boards(db,day,book,game_id=None):
 # Start with the small run journal. SQLite otherwise chooses a scan of every
 # historical market row, touching the large payload table on every live poll.
 # CROSS JOIN fixes that loop order; the existing primary key starts with run_id
 # and game_id, so a selected matchup needs no new index or migration.
 scope=' AND s.game_id=?' if game_id is not None else ''
 params=(day,book,game_id) if game_id is not None else (day,book)
 return db.execute('''WITH ranked AS (
   SELECT s.rowid AS scan_row,ROW_NUMBER() OVER (
     PARTITION BY s.game_id,s.metric ORDER BY s.checked_at DESC,s.rowid DESC) AS newest
   FROM research_runs r CROSS JOIN research_scans s ON s.run_id=r.id
   WHERE r.slate=? AND s.book=?'''+scope+'''
 ) SELECT s.payload FROM ranked k JOIN research_scans s ON s.rowid=k.scan_row
 WHERE k.newest=1 ORDER BY s.game_id,s.metric LIMIT 512''',params).fetchall()
