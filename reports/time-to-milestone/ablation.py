"""Fixed post-inspection ablation. No tuning on evaluation or activation."""
import os
os.environ.setdefault('OPENBLAS_NUM_THREADS','1');os.environ.setdefault('VECLIB_MAXIMUM_THREADS','1')
import sys,json,gzip,hashlib,argparse
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).parent))
from model import train,predict,metrics,paired

def arrays(rows,remove=False):
 X=np.array([r['X'] for r in rows]);p=np.array([r['p'] for r in rows]);y=np.array([r['y'] for r in rows],float);t=np.array([r['t'] for r in rows]);dates=np.array([r['date'] for r in rows])
 if remove:X[:,[1,2,3,4,5,10]]=0
 return X,p,y,t,dates
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--run',type=Path,required=True);a.add_argument('--out',type=Path,required=True);arg=a.parse_args()
 if arg.out.exists():raise SystemExit('Preserve the existing ablation version.')
 arg.out.mkdir(parents=True);original=json.loads((arg.run/'results.json').read_text());result={}
 for metric,old in original['results'].items():
  if old['status']!='research-evaluated':continue
  rows=[json.loads(l) for l in gzip.open(arg.run/'data'/(metric+'.jsonl.gz'),'rt')];groups={k:[r for r in rows if r['phase']==k] for k in ['training','evaluation','secondary']};models=[]
  for remove in [False,True]:
   X,p,y,t,d=arrays(groups['training'],remove);models.append(train(X,p,y,t,0))
  out={}
  for phase in ['evaluation','secondary']:
   X,p,y,t,d=arrays(groups[phase]);with_timing=predict(models[0],X,p)[0];X0,*_=arrays(groups[phase],True);without=predict(models[1],X0,p)[0];out[phase]={'withTimingFeatures':metrics(y,with_timing),'minutesAndCalibrationOnly':metrics(y,without),'timingFeatureDifference':paired(y,without,with_timing,d)}
  result[metric]=out
 (arg.out/'results.json').write_text(json.dumps({'version':'ttm-fixed-ablation-v1','exploratoryPostInspection':True,'lambda':0,'removedColumns':['logPastTimingAppearances','pastHitRate','pastHalftimeRate','pastMedianCompletionOver48','pastLateShare','noPastTiming'],'results':result,'sourceRunHash':hashlib.sha256((arg.run/'results.json').read_bytes()).hexdigest(),'noActivation':True},indent=2))
 print(json.dumps({m:{p:v['timingFeatureDifference']['candidateMinusBaselineBrier'] for p,v in r.items()} for m,r in result.items()}))
