#!/bin/bash
set -euo pipefail
cd /home/lyonsjx/apps/courtside
export PATH="$HOME/.local/lib/node-v26.0.0-linux-x64/bin:$PATH"
export LD_LIBRARY_PATH="$HOME/.local/lib/courtside-build-deps/usr/lib/x86_64-linux-gnu/openblas-pthread"
export OPENBLAS_NUM_THREADS=1
set -a
source "$HOME/.config/courtside/runtime.env"
set +a
for attempt in $(seq 1 100); do
 if .venv/bin/python -c 'import numpy; assert numpy.__version__=="2.5.4";numpy.linalg.solve(numpy.eye(2),numpy.ones(2))' >/dev/null 2>&1; then break; fi
 sleep 10
done
.venv/bin/python -c 'import numpy,pandas,nba_api,matplotlib; print("Native runtime imports passed",numpy.__version__,pandas.__version__)'
.venv/bin/python -m unittest discover -s tests > reports/hoxbox-migration/python-tests.txt 2>&1
.venv/bin/python reports/hoxbox-migration/lightweight_repro.py > reports/hoxbox-migration/reproducibility.txt 2>&1
.venv/bin/python - <<'PY'
from pathlib import Path
import verify_automated_research as v
v.OUT=Path('reports/hoxbox-migration/isolated-dry-run');v.OUT.mkdir(exist_ok=True)
r=v.dry_run();print('Isolated research dry run:',r['status'],r['forecasts'],'synthetic forecasts;',r['realArchiveWrites'],'production writes')
import server
assert server.RESEARCH is not None and server.SHADOW is not None,(server.RESEARCH_ERROR,server.SHADOW_ERROR)
s=server.RESEARCH.verify({'nodePath':'/home/lyonsjx/.local/lib/node-v26.0.0-linux-x64/bin/node'},False)
assert not s['enabled'];assert not server.SHADOW.pilot.errors
print('Staged scheduler configured and disabled; frozen models loaded.')
PY
systemctl --user start courtside.service
sleep 2
systemctl --user is-active courtside.service
tail -n 5 reports/hoxbox-migration/python-tests.txt
printf 'LINUX_CHECKS_PASSED\n'
