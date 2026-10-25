"""Provisional, per-leg beta-binomial estimates; no fitted/calibrated NBA model.

Last season supplies at most 20 pseudo-games. Each current-season appearance is
one observation; overlapping recent/venue/opponent splits are context only.
"""
import math
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from points import hit_sample, quote_is_fresh

MODEL_VERSION = 'season-blend-v1'
PRIOR_GAMES = 20
CHANGED_ROLE_PRIOR_GAMES = 5


def model_context(day, game):
    day = date.fromisoformat(day)
    year = day.year if day.month >= 10 else day.year - 1
    return {'version': MODEL_VERSION, 'currentSeason': f'{year}-{(year+1)%100:02d}',
            'priorSeason': f'{year-1}-{year%100:02d}',
            'seasonType': 'Playoffs' if str(game['id']).startswith('004') else 'Regular Season',
            'asOfDate': day.isoformat(), 'basePriorGames': PRIOR_GAMES}


def _beta_fraction(a, b, x):
    # Continued fraction for the regularized incomplete beta (modified Lentz).
    tiny = 1e-300
    def nonzero(value):
        return value if abs(value) > tiny else math.copysign(tiny, value)
    c = 1.0
    d = 1 / nonzero(1 - (a+b)*x/(a+1))
    result = d
    for m in range(1, 201):
        for coefficient in (m*(b-m)*x/((a+2*m-1)*(a+2*m)),
                            -(a+m)*(a+b+m)*x/((a+2*m)*(a+2*m+1))):
            d = 1 / nonzero(1 + coefficient*d)
            c = nonzero(1 + coefficient/c)
            delta = d*c
            result *= delta
        if abs(delta-1) < 3e-14:
            return result
    raise ArithmeticError('Beta interval did not converge')


def beta_cdf(x, a, b):
    if x <= 0: return 0.0
    if x >= 1: return 1.0
    scale = math.exp(math.lgamma(a+b)-math.lgamma(a)-math.lgamma(b)
                     + a*math.log(x) + b*math.log1p(-x))
    if x < (a+1)/(a+b+2):
        return scale*_beta_fraction(a,b,x)/a
    return 1-scale*_beta_fraction(b,a,1-x)/b


def beta_quantile(probability, a, b):
    low, high = 0.0, 1.0
    for _ in range(60):
        middle = (low+high)/2
        if beta_cdf(middle,a,b) < probability: low = middle
        else: high = middle
    return (low+high)/2


def _completed_games(games, day, exclude=()):
    seen = set(exclude)
    result = []
    for game in sorted(games, key=lambda g: (g['date'],str(g.get('id',''))), reverse=True):
        # NBA game logs have dates, not final timestamps. Excluding the entire
        # slate date also prevents partial/current-game totals leaking in.
        if game['date'] >= day: continue
        identity = game.get('id')
        if identity and identity in seen: continue
        if identity: seen.add(identity)
        result.append(game)
    return result


def _minutes(games):
    values = [g['MIN'] for g in games if isinstance(g.get('MIN'),(int,float))
              and math.isfinite(g['MIN']) and g['MIN'] > 0]
    return sum(values)/len(values) if values else None


def role_context(current, prior, team):
    """Only pregame history and the player's known team belong here."""
    prior_minutes,current_minutes = _minutes(prior),_minutes(current[:5])
    team_changed = bool(prior and prior[0]['team'] != team)
    current_team_changed = any(g['team'] != team for g in current)
    minutes_changed = (len(current) >= 3 and len(prior) >= 3
                       and prior_minutes is not None and current_minutes is not None
                       and abs(current_minutes-prior_minutes) >= 5
                       and abs(current_minutes-prior_minutes)/prior_minutes >= .20)
    return {'teamChanged':team_changed,'currentTeamChanged':current_team_changed,
            'minutesChanged':minutes_changed,'roleChanged':team_changed or current_team_changed or minutes_changed,
            'priorMinutes':prior_minutes,'currentMinutes':current_minutes}


def posterior_parameters(current_hits, current_n, prior_hits, prior_n, role_changed,
                         prior_games=PRIOR_GAMES, changed_role_prior=CHANGED_ROLE_PRIOR_GAMES):
    """Shared by live estimates and offline walk-forward evaluation."""
    strength = min(prior_games,prior_n)
    if role_changed: strength = min(strength,changed_role_prior)
    if prior_n and strength:
        prior_rate = (prior_hits+.5)/(prior_n+1)
        alpha,beta = prior_rate*strength,(1-prior_rate)*strength
    else:
        alpha,beta = .5,.5
    return alpha+current_hits,beta+current_n-current_hits,strength


def assess_leg(row, context, current_data, prior_data, *, source_stale=False, now=None):
    result = {**context, 'status':'unavailable', 'estimatedHit':None, 'eligible':False,
              'tier':'Model unavailable', 'flags':[]}
    if current_data is None or prior_data is None:
        missing = [context[key] for key,data in (('currentSeason',current_data),('priorSeason',prior_data)) if data is None]
        result['flags'] = ['NBA history unavailable for '+', '.join(missing)]
        return result
    current = _completed_games(current_data['games'],context['asOfDate'])
    prior = _completed_games(prior_data['games'],context['asOfDate'],[g['id'] for g in current if g.get('id')])
    metric,target = row.get('metric','PTS'),row['threshold']
    current_sample,prior_sample = hit_sample(current,target,metric),hit_sample(prior,target,metric)
    result.update(current=current_sample,prior=prior_sample,
                  recent=hit_sample(current[:10],target,metric))
    if not current and not prior:
        result.update(status='empty',tier='No model history',flags=['No completed appearances in either season'])
        return result
    flags = []
    role = role_context(current,prior,row['team'])
    team_changed,current_team_changed = role['teamChanged'],role['currentTeamChanged']
    if team_changed: flags.append('Team changed since last season; prior reduced')
    if current_team_changed: flags.append('Current-season sample includes another team')
    prior_minutes,current_minutes = role['priorMinutes'],role['currentMinutes']
    minutes_changed = role['minutesChanged']
    if minutes_changed: flags.append('Recent minutes changed by at least 5 and 20%; prior reduced')
    role_changed = team_changed or current_team_changed or minutes_changed
    # Jeffreys smoothing avoids declaring 0% or 100% from finite histories.
    # With a prior, its smoothed rate defines the beta prior's mean and its
    # capped strength defines alpha+beta. Current games are then added once.
    alpha,beta,strength = posterior_parameters(current_sample['hits'],len(current),prior_sample['hits'],len(prior),role_changed)
    if not prior:
        flags.append('No prior-season appearances; current-season evidence only')
    probability = alpha/(alpha+beta)
    lower,upper = beta_quantile(.05,alpha,beta),beta_quantile(.95,alpha,beta)
    total = strength+len(current)
    evidence = ('Limited' if len(current)<5 or total<20 or (role_changed and len(current)<10)
                else 'Stronger' if len(current)>=20 and total>=40 and not role_changed else 'Moderate')
    if len(current)<5: flags.append('Early season: fewer than 5 current-season appearances')
    stale = source_stale or current_data.get('stale') or prior_data.get('stale')
    if stale: flags.append('NBA source data could not refresh')
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(ZoneInfo('America/Toronto')).date().isoformat()
    if context['asOfDate'] != today:
        stale = True
        flags.append('This slate is not today; reference estimate only')
    fresh = not row.get('priceStale') and not row.get('offerUnavailable') and quote_is_fresh(row.get('checkedAt') or row.get('updatedAt'),now)
    if not fresh: flags.append('Price needs refresh')
    try: started = datetime.fromisoformat(row['startsAt'].replace('Z','+00:00')) <= now
    except (KeyError,TypeError,ValueError): started = True
    started = started or row.get('gameStatus') in (2,3)
    if started: flags.append('Pregame estimate; current game state is not modeled')
    eligible = not (stale or started or not fresh)
    edge = 100*probability-row['breakEven']
    conservative_edge = 100*lower-row['breakEven']
    tier = ('Saved data' if stale else 'Pregame only' if started else 'Stale price' if not fresh
            else 'Model edge' if conservative_edge>0 and evidence!='Limited'
            else 'Review' if edge>0 else 'Below price')
    result.update(status='stale' if stale else 'ready',eligible=eligible,tier=tier,
                  estimatedHit=100*probability,lower=100*lower,upper=100*upper,
                  intervalLevel=90,edge=edge,estimatedROI=100*(probability*row['decimal']-1),
                  conservativeROI=100*(lower*row['decimal']-1),conservativeEdge=conservative_edge,
                  priorGames=strength,effectiveGames=total,
                  priorWeight=100*strength/total,currentWeight=100*len(current)/total,
                  evidence=evidence,roleChanged=role_changed,
                  priorMinutes=prior_minutes,currentMinutes=current_minutes,flags=flags)
    return result
