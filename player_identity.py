"""Ingestion-only verified identities; historical points.py remains frozen."""
from points import canonical_name

IDENTITY_VERSION='roster-exact-verified-alias-v2'
# NBA ID verified against the NBA player catalog and cached official roster.
# https://www.nba.com/player/1642259/alex-sarr
VERIFIED_NAME_ALIASES={'alexandresarr':'1642259','alexsarr':'1642259'}

def identity_cache_current(board):
    """Invalidate affected legacy intake without rewriting archived predictions."""
    if 'identityVersion' in board:return board['identityVersion']==IDENTITY_VERSION
    if board.get('unmatched',0):return False
    # Old trusted research boards retain the pre-filter unmatched count. Old UI
    # boards can also contain the unresolved source row itself.
    for row in board.get('rows',[]):
        expected=VERIFIED_NAME_ALIASES.get(canonical_name(row.get('sportsbookName') or row.get('name','')))
        if expected and str(row.get('playerId') or '')!=expected:return False
    return True

def match_players(rows, teams):
    names={};by_id={}
    for side in teams:
        for member in side['players']:
            item=(member,side['team'])
            names.setdefault(canonical_name(member['name']),[]).append(item)
            by_id.setdefault(str(member['id']),[]).append(item)
    result=[]
    for row in rows:
        original=row.get('sportsbookName') or row['name']
        matches=names.get(canonical_name(original),[])
        method='exact-roster-name'
        if not matches and canonical_name(original) in VERIFIED_NAME_ALIASES:
            matches=by_id.get(VERIFIED_NAME_ALIASES[canonical_name(original)],[]);method='verified-nba-id-alias'
        if row.get('feedTeam'):
            matches=[match for match in matches if match[1]['abbreviation']==row['feedTeam']]
        match=matches[0] if len(matches)==1 else None
        source_team=row.get('feedTeam') or ''
        team=match[1]['abbreviation'] if match else source_team
        result.append({**row,'sportsbookName':original,'playerId':str(match[0]['id']) if match else None,'name':match[0]['name'] if match else original,'team':team,'teamId':match[1]['id'] if match else None,'identityVersion':IDENTITY_VERSION,'identityStatus':'verified' if match else 'ambiguous' if len(matches)>1 else 'unverified','identityMethod':method if match else None,'identityReason':None if match else 'Model estimate unavailable — identity not verified.'})
    return result

