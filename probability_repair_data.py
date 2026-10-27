"""Offline, date-lagged stat distributions. Never fetches data from a provider."""
from collections import Counter, defaultdict
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from backtest import TARGETS, load_season
from recommendations import posterior_parameters, role_context

METRICS = ('PTS', 'REB', 'AST', 'FG3M')
PROB_NAMES = ('season_blend', 'last10', 'last30', 'exponential30')
CONTEXT_NAMES = ('log_current_n', 'log_prior_n', 'early_season', 'minutes_change',
                 'minutes_sd10', 'recent_minutes', 'team_changed', 'rest_days', 'no_prior')
ARCHIVES = {
    '2023-24': '3ae42dd7d4043c69b808f251a8bd3f1b44a56a2efa2ef3926b959e621d2ad9fb',
    '2024-25': 'f3b498a53b283debb07f235c290d06ff4c242ed1146de3bcbd0bd66fd0788f13',
    '2025-26': 'b40bb73d624849bcbd922cf1fb2ed856a577f220a898777a6ff3de9527ca8991',
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def archives(root):
    logs, inventory = {}, {}
    for season, expected in ARCHIVES.items():
        path = Path(root) / 'data/backtests' / f'nba_{season}_Regular_Season.json.gz'
        if not path.is_file() or digest(path) != expected:
            raise ValueError('missing_or_changed_offline_archive: ' + season)
        with gzip.open(path, 'rt') as stream:
            rows = json.load(stream)['rows']
        identities = {(str(r['PLAYER_ID']), str(r['GAME_ID'])) for r in rows}
        if len(identities) != len(rows):
            raise ValueError('duplicate_raw_player_game')
        logs[season], inventory[season] = load_season(season, path.parent)
    return logs, inventory


def features(current, prior, day, team, metric, targets):
    """No target-game box score, minutes, final result, or injury field accepted."""
    current = sorted(current, key=lambda g: (g['date'], g['id']), reverse=True)
    prior = sorted(prior, key=lambda g: (g['date'], g['id']), reverse=True)
    history = current + prior
    if len(history) < 10:
        raise ValueError('insufficient_history')
    if any(g['date'] >= day for g in history):
        raise ValueError('same_date_or_future_history')
    if len({g['id'] for g in history}) != len(history):
        raise ValueError('duplicate_history')
    rec = history[:10]
    minutes = np.array([g['MIN'] for g in rec], dtype=float)
    if not np.isfinite(minutes).all() or np.any(minutes <= 0):
        raise ValueError('invalid_minutes_history')
    if minutes.mean() < 5:
        raise ValueError('low_historical_minutes')
    role = role_context(current, prior, team)
    prior_minutes = np.mean([g['MIN'] for g in prior]) if prior else minutes.mean()
    context = [np.log1p(len(current)), np.log1p(len(prior)), float(len(current) < 5),
               np.clip((minutes[:5].mean() - prior_minutes) / 10, -3, 3),
               minutes.std() / 10, minutes.mean() / 30,
               float(role['teamChanged'] or role['currentTeamChanged']),
               min(14, (date.fromisoformat(day) - date.fromisoformat(history[0]['date'])).days) / 14,
               float(not prior)]
    probabilities = []
    for target in targets:
        a, b, _ = posterior_parameters(sum(g[metric] >= target for g in current), len(current),
                                      sum(g[metric] >= target for g in prior), len(prior), role['roleChanged'])
        empirical = [(sum(g[metric] >= target for g in history[:n]) + .5) / (min(n, len(history)) + 1)
                     for n in (10, 30)]
        weights = .5 ** (np.arange(min(30, len(history))) / 10)
        decayed = (.5 + np.dot(weights, [g[metric] >= target for g in history[:30]])) / (1 + weights.sum())
        probabilities.append([a / (a + b), *empirical, decayed])
    return np.asarray(probabilities), np.asarray(context), {
        'through': max(g['date'] for g in history), 'currentN': len(current),
        'roleChanged': role['roleChanged'], 'recentMinutes': float(minutes.mean())}


def build(current, prior, metric):
    timeline, histories = defaultdict(list), defaultdict(list)
    for player, games in current.items():
        for game in games:
            timeline[game['date']].append((player, game))
    output, excluded = defaultdict(list), Counter()
    targets = np.asarray(TARGETS[metric])
    seen = set()
    for day, appearances in sorted(timeline.items()):
        for player, game in sorted(appearances, key=lambda item: (item[1]['id'], item[0])):
            identity = (player, game['id'])
            if identity in seen:
                raise ValueError('duplicate_target_appearance')
            seen.add(identity)
            try:
                ps, x, meta = features(histories[player], prior.get(player, []), day, game['team'], metric, targets)
            except ValueError as error:
                if str(error) not in ('insufficient_history', 'low_historical_minutes'):
                    raise
                excluded[str(error)] += 1
                continue
            n = len(targets)
            output['probabilities'].append(ps)
            output['X'].append(np.tile(x, (n, 1)))
            output['y'].append((game[metric] >= targets).astype(int))
            output['target'].append(targets)
            representative = np.zeros(n, dtype=bool)
            representative[min(range(n), key=lambda i: (abs(ps[i, 0] - .8), targets[i]))] = True
            output['representative'].append(representative)
            for key, value in dict(player=player, game=game['id'], date=day, **meta).items():
                output[key].append(np.repeat(value, n))
        # No same-day outcome can influence another forecast on this date.
        for player, game in appearances:
            histories[player].insert(0, game)
    data = {k: np.concatenate(v) for k, v in output.items()}
    if not len(data.get('y', [])):
        raise ValueError('empty_dataset')
    if len(data['y']) > 1_000_000 or np.any(data['through'] >= data['date']):
        raise ValueError('dataset_size_or_temporal_boundary')
    return data, {'totalAppearances': len(seen), 'eligibleAppearances': int(data['representative'].sum()),
                  'rows': len(data['y']), 'exclusions': dict(excluded), 'dateViolations': 0}


def take(data, mask):
    return {k: v[mask] for k, v in data.items()}
