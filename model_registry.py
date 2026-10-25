"""Append-only model metadata. Registration never changes inference or activation."""
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime,timezone
import hashlib,json,sqlite3

STATUSES={'production','frozen-shadow','research-candidate','retired'}
def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def encode(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)
@contextmanager
def connection(path):
    db=sqlite3.connect(path,timeout=5);db.row_factory=sqlite3.Row
    try:
        with db:yield db
    finally:db.close()
def load(path):
    try:return json.loads(Path(path).read_text())
    except (OSError,ValueError):return {}
def get(value,*keys):
    for k in keys:
        if not isinstance(value,dict):return None
        value=value.get(k)
    return value

class ModelRegistry:
    def __init__(self,path,root=None):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.root=Path(root or Path(__file__).parent)
        with connection(self.path) as db:db.execute('CREATE TABLE IF NOT EXISTS model_registry(version_key TEXT PRIMARY KEY,model_id TEXT NOT NULL,version TEXT NOT NULL,registered_at TEXT NOT NULL,payload TEXT NOT NULL,UNIQUE(model_id,version))')
    def register(self,metadata):
        if metadata.get('status') not in STATUSES or not metadata.get('modelId') or not metadata.get('version'):raise ValueError('Explicit model identifier, version and allowed status required')
        value=encode(metadata);key=hashlib.sha256(value.encode()).hexdigest()
        with connection(self.path) as db:
            old=db.execute('SELECT payload FROM model_registry WHERE model_id=? AND version=?',(metadata['modelId'],metadata['version'])).fetchone()
            if old:
                if old[0]!=value:raise ValueError('A registered version is immutable; register a new explicit version')
                return key
            db.execute('INSERT INTO model_registry VALUES(?,?,?,?,?)',(key,metadata['modelId'],metadata['version'],datetime.now(timezone.utc).isoformat(),value))
        return key
    def seed(self):
        definitions=load(self.root/'docs/model-health-models.json')
        if not definitions.get('models'):raise ValueError('Model registry definitions missing or invalid')
        for row in definitions['models']:self.register(row)
    def records(self):
        with connection(self.path) as db:rows=db.execute('SELECT * FROM model_registry ORDER BY model_id,registered_at').fetchall()
        result=[]
        for r in rows:
            d=json.loads(r['payload']);errors=[]
            for name,want in d.get('integrityFiles',{}).items():
                path=self.root/name
                if not path.is_file():errors.append('Missing: '+name)
                elif digest(path)!=want:errors.append('Hash mismatch: '+name)
            result.append({**d,'versionKey':r['version_key'],'registeredAt':r['registered_at'],'integrity':{'ok':not errors,'errors':errors}})
        return result
