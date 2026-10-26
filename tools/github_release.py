"""Manual GitHub verification gate around the existing guarded release helper."""
from pathlib import Path
import argparse,json,subprocess,sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from tools import courtside_release as release
REPOSITORY='lyonsjx/nba-parlay-builder'

def gh(*args):return json.loads(subprocess.check_output(['gh',*args],cwd=ROOT,text=True))
def verify(repo,commit,runs,remote):
 if repo.get('full_name')!=REPOSITORY or repo.get('private') is not True:raise RuntimeError('Expected private Courtside repository is required')
 if repo.get('has_pages'):raise RuntimeError('GitHub Pages must remain disabled')
 if remote not in ('https://github.com/'+REPOSITORY+'.git','git@github.com:'+REPOSITORY+'.git'):raise RuntimeError('Origin does not match the approved repository')
 successful=[r for r in runs if r.get('headSha')==commit and r.get('status')=='completed' and r.get('conclusion')=='success']
 if not successful:raise RuntimeError('No successful Courtside CI run exists for this exact commit')
 return {'repository':repo['html_url'],'private':True,'commit':commit,'ciRun':successful[0]['url'],'productionDeployment':'Manual guarded release only'}
def preflight():
 if release.git('status','--porcelain=v1','--untracked-files=all'):raise RuntimeError('Preserve and commit local work before preparing a release')
 commit=release.git('rev-parse','HEAD')
 if release.git('branch','--show-current')!='main':raise RuntimeError('Prepare production releases from verified main')
 remote=release.git('remote','get-url','origin')
 repo=gh('api','repos/'+REPOSITORY)
 runs=gh('run','list','--repo',REPOSITORY,'--commit',commit,'--workflow','ci.yml','--limit','20','--json','headSha,status,conclusion,url')
 remote_main=gh('api','repos/'+REPOSITORY+'/git/ref/heads/main')
 if remote_main['object']['sha']!=commit:raise RuntimeError('Local main differs from GitHub main')
 return verify(repo,commit,runs,remote)
def main():
 p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True);sub.add_parser('preflight');a=sub.add_parser('prepare');a.add_argument('--files',nargs='+',required=True);a.add_argument('--backup-manifest');a=p.parse_args()
 checked=preflight()
 if a.command=='prepare':checked['release']=release.prepare(a.files,a.backup_manifest)
 print(json.dumps(checked,indent=2))
if __name__=='__main__':main()
