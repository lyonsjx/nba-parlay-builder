"""Read-only opportunity-field recovery from already archived official NBA logs.

No network calls. No change to the production cache, normalized game rows or
posterior. Require exact player/game/date/team/count/minute agreement before
borrowing FGA/FTA/TOV from the existing historical archive.
"""
import gzip
import hashlib
import json
from pathlib import Path
import threading
from betlog import instant
from shadow_models import CORE


class HistoricalAuxiliary:
    def __init__(self,directory):self.directory=Path(directory);self.lock=threading.Lock();self.cache={}
    def augment(self,data,player_id,now):
        if not data or data.get('seasonType')!='Regular Season':return data
        season=data.get('season');path=self.directory/f'nba_{season}_Regular_Season.json.gz'
        with self.lock:
            if season not in self.cache:
                try:
                    payload=json.loads(gzip.decompress(path.read_bytes()))
                    if payload['season']!=season or payload['seasonType']!='Regular Season':return data
                    self.cache[season]=({'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'fetchedAt':payload['fetchedAt'],'source':payload['source']},
                        {(str(r['PLAYER_ID']),str(r['GAME_ID'])):r for r in payload['rows']})
                except (OSError,ValueError,KeyError):self.cache[season]=None
            saved=self.cache[season]
        if not saved:return data
        info,lookup=saved
        if instant(info['fetchedAt'])>now:return data
        aux=dict(data.get('auxiliary',{}));matched=0
        for g in data['games']:
            if g['id'] in aux:continue
            raw=lookup.get((str(player_id),g['id']))
            if not raw or raw['GAME_DATE'][:10]!=g['date'] or raw['TEAM_ABBREVIATION']!=g['team']:continue
            if any(raw.get(k)!=g.get(k) for k in (*CORE,'TOV','MIN')):continue
            vals=[raw.get(k) for k in ('FGA','FTA','TOV')]
            if any(isinstance(v,bool) or not isinstance(v,(int,float)) or v<0 for v in vals):continue
            aux[g['id']]={k:raw[k] for k in ('FGA','FTA','TOV')};matched+=1
        return {**data,'auxiliary':aux,'auxiliarySource':info} if matched else data
