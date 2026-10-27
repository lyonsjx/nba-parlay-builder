"""Deterministic reservations inside the existing daily archive ceiling.

Unused reservations remain unused: an early book/window cannot borrow capacity
from a later one. Retries share the same reservation and canonical-ticket key.
"""
from betlog import instant
from shadow_models import digest

POLICY='book-window-anchor-size-reservations-v1'

def shares(total,keys):
    keys=sorted(set(keys))
    return {k:total//len(keys)+int(i<total%len(keys)) for i,k in enumerate(keys)} if keys else {}

def reservation(schedule,cfg,request,now):
    books=shares(cfg['dailyArchiveLimit'],cfg['books'])
    # Allocate remainder deterministically, favouring later windows on ties.
    windows=shares(books[request['book']],cfg['windowsMinutes'])
    minute=request.get('windowMinutes')
    if minute not in windows:
        remaining=min((instant(v)-now).total_seconds()/60 for v in request['anchorStarts'].values())
        minute=min((v for v in windows if v>=remaining),default=max(windows))
    games=[g for g in schedule['games'] if g.get('startsAt') and g.get('id')]
    allocation=shares(windows[minute],[g['id'] for g in games])
    anchors=sorted(set(request['anchorGames']) & set(allocation))
    limit=sum(allocation[g] for g in anchors)
    partition={'policy':POLICY,'book':request['book'],'windowMinutes':minute,'anchorGames':anchors}
    return {**partition,'key':digest(partition),'limit':limit,'bookWindowLimit':windows[minute],
            'ticketSizeLimits':{str(k):v for k,v in shares(limit,cfg['ticketSizes']).items()},
            'slateGames':sorted(allocation),'dailyLimit':cfg['dailyArchiveLimit']}

def usage(db,slate,budget,book):
    rows=db.execute("""SELECT identity,json_extract(payload,'$.collection.archiveBudget.key') AS bucket,
        json_extract(payload,'$.collection.archiveBudget.windowMinutes') AS window,
        json_extract(payload,'$.settings.legCount') AS size
        FROM forecasts WHERE slate=? AND book=? AND json_extract(payload,'$.collection.origin')='automated'""",(slate,book))
    seen=set();sizes={};count=0;window_count=0
    for row in rows:
        if row['window']==budget['windowMinutes']:window_count+=1
        if row['bucket']==budget['key']:
            seen.add(row['identity']);count+=1;sizes[str(row['size'])]=sizes.get(str(row['size']),0)+1
    return {'seen':seen,'sizes':sizes,'count':count,'window':window_count}
