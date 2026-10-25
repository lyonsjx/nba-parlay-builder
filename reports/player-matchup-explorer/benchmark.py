"""Black-Box resource fixture. No feeds, models, authoritative data or DB writes."""
from pathlib import Path
import tempfile,sys,shutil,json,time,tracemalloc
R=Path(__file__).resolve().parents[2];sys.path[:0]=[str(R),str(R/'tests')]
from test_player_explorer import fixture,row,PlayerExplorer,PLAYERS,GAME,NOW
with tempfile.TemporaryDirectory() as d:
 r=Path(d);fixture(r);shutil.copy2(R/'web/player-explorer-context-v1.json',r/'web/player-explorer-context-v1.json');s=PlayerExplorer(r,PLAYERS,lambda *a:[row()],clock=lambda:NOW)
 tracemalloc.start();start=time.perf_counter();v=s.get(['101','102'],GAME['id'],'fanduel');first=time.perf_counter()-start;start=time.perf_counter()
 for _ in range(50):s.get(['101','102'],GAME['id'],'fanduel')
 elapsed=time.perf_counter()-start;_,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
 result=dict(machine='Black-Box',synthetic=True,profiles=2,contextRows=4920,firstSeconds=first,warmMeanSeconds=elapsed/50,peakPythonBytes=peak,responseBytes=len(json.dumps(v).encode()),externalRequests=0,modelsFitted=0,databaseWrites=0)
 (Path(__file__).parent/'benchmarks.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
