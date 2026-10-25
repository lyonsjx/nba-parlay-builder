"""Replay the existing individual experiment and restore its web report byte-for-byte."""
import json
from pathlib import Path
import subprocess
import sys
from backtest import ROOT


def verify():
    original=json.loads((ROOT/'reports/backtest-2025-26/results.json').read_text())
    destination=ROOT/'reports/joint-probability-2025-26/individual-regression'
    web=ROOT/'web/backtest.html';before=web.read_bytes()
    try:
        subprocess.run([sys.executable,str(ROOT/'backtest.py'),'--output',str(destination)],check=True)
    finally:web.write_bytes(before)
    replay=json.loads((destination/'results.json').read_text())
    keys=('codeHashes','settings','selectedModel','development','holdout','comparisons')
    for key in keys:
        if replay[key]!=original[key]:raise AssertionError('Individual backtest regression: '+key)
    result={'unchanged':True,'exactMatches':list(keys),'holdoutBrier':replay['holdout']['overall']['blend_20']['brier'],'productionWebReportRestored':web.read_bytes()==before}
    (destination/'verification.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
    return result


if __name__=='__main__':verify()
