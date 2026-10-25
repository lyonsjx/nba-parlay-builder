"""Read the newest collected observation per contract category before payload IO.

Never selects an older successful board instead of a newer withdrawal/error.
All archived scans remain unchanged. No provider calls or schema migrations.
"""
def research_boards(db,day,book):
 return db.execute('''WITH ranked AS (
   SELECT s.rowid AS scan_row,ROW_NUMBER() OVER (
     PARTITION BY s.game_id,s.metric ORDER BY s.checked_at DESC,s.rowid DESC) AS newest
   FROM research_scans s JOIN research_runs r ON r.id=s.run_id
   WHERE r.slate=? AND s.book=?
 ) SELECT s.payload FROM ranked k JOIN research_scans s ON s.rowid=k.scan_row
 WHERE k.newest=1 ORDER BY s.game_id,s.metric LIMIT 512''',(day,book)).fetchall()
