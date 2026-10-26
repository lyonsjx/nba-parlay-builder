"""Fail closed on private runtime paths and high-confidence credential formats.

Reports only paths, rule names and line numbers; secret values are never emitted.
Full-history Gitleaks is the separate CI gate, with exact reviewed historical
false positives rather than broad source-file exclusions.
"""
from pathlib import Path
import argparse,json,re,subprocess,sys
ROOT=Path(__file__).resolve().parents[1]
RULES={
 'fanlinewire-key':rb'fw_[a-fA-F0-9]{48,64}',
 'github-token':rb'(?:gh[pousr]_[A-Za-z0-9]{36,255}|github_pat_[A-Za-z0-9_]{70,255})',
 'private-ssh-key':rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
 'slack-token':rb'xox[baprs]-[A-Za-z0-9-]{20,}',
}
def inspect(rel,raw):
 p=Path(rel);name=p.name.lower();parts=set(p.parts);issues=[]
 safe_template=name.endswith('.example')
 if parts.intersection({'data','backups','logs','private','secrets','credentials','.venv','node_modules','.cache','.deploy-state'}):issues.append('private-or-runtime-directory')
 if not safe_template and (name=='.env' or name.startswith('.env.') or name.endswith(('.env','.pem','.key','.p12','.pfx'))):issues.append('private-configuration')
 if re.search(r'\.(?:sqlite\d*|db)(?:-.+)?$',name) or name.endswith(('-wal','-shm','.log','.dump','.sql','.bak','.zip','.tar','.tar.gz','.jsonl','.jsonl.gz')):issues.append('runtime-data-or-export')
 if name in ('cookies.json','sessions.json','credentials.json','bets.json','wagers.json','transactions.json'):issues.append('private-account-data')
 if raw.startswith(b'SQLite format 3\0'):issues.append('sqlite-content')
 if len(raw)>5*1024*1024:issues.append('large-generated-artifact')
 for rule,pattern in RULES.items():
  m=re.search(pattern,raw)
  if m:issues.append(rule+' at line '+str(raw[:m.start()].count(b'\n')+1))
 return [{'file':rel,'rule':rule} for rule in issues]
def check():
 files=subprocess.check_output(['git','ls-files','-z'],cwd=ROOT).decode().rstrip('\0').split('\0');issues=[]
 for rel in files:issues.extend(inspect(rel,(ROOT/rel).read_bytes()))
 print(json.dumps({'trackedFiles':len(files),'findings':issues,'passed':not issues},indent=2));return int(bool(issues))
if __name__=='__main__':sys.exit(check())
