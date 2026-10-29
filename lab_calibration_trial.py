"""One-shot Lab calibration collection/fit/evaluation on Black-Box only.

Uses existing production scans. It never runs a provider, a production scheduler,
or the old frozen collector. Dates and source identities fail closed.
"""
import argparse
from collections import Counter
import fcntl
import json
import math
from pathlib import Path
import subprocess
from zoneinfo import ZoneInfo

from lab_calibration import (audit_records, fingerprint, game_date, safe_output, sha,
                             timestamp, eligibility, utc, validate_registration)
from lab_calibration_model import fit as fit_model, predict
from joint_evaluation import score
from minutes_challenger import MinutesChallenger
from minutes_stratified import load as load_minutes
from probability_audit import contract, read
from selected_calibration import load_model as load_selected, predict as predict_selected
from selected_trial import durable, comparison
from shadow_settlement import settle
from sgp_validation import validate_ticket
from tools.whole_slate_snapshot import pull, verify
from whole_slate_trial import eligible_game, pool_for, ticket_rows, solve, leg_forecast


def phase(rules, day):
    protected = rules['protectedEvaluation']
    if protected['from'] <= day <= protected['through']:
        return 'protected'
    for key, name in [('legTraining', 'leg'), ('ticketTraining', 'ticket'), ('holdout', 'holdout')]:
        if rules['proposedDates'][key][0] <= day <= rules['proposedDates'][key][1]:
            return name
    return 'outside'


def batches(folder, registration):
    output = []
    for receipt_path in sorted(Path(folder).glob('runs/*/captures/*/receipt.json')):
        receipt = json.loads(receipt_path.read_text()); path = receipt_path.parent / 'forecasts.json'
        if not receipt['eligible'] or (path.parent / 'LATE.json').exists():
            continue
        if sha(path) != receipt['forecastSha256']:
            raise ValueError('changed_lab_capture')
        data = json.loads(path.read_text()); tip = timestamp(receipt['earliestTipoff'])
        if (data['registrationSha256'] != fingerprint(registration)
                or not timestamp(registration['registeredAt']) <= timestamp(data['createdAt']) <= timestamp(receipt['committedAt']) < tip
                or sha(path.parents[2] / 'snapshot/manifest.json') != data['snapshotManifestSha256']):
            raise ValueError('invalid_lab_capture_identity_or_chronology')
        if any(timestamp(t['predictedAt']) != timestamp(data['createdAt'])
               or min(timestamp(l['startsAt']) for l in t['legs']) != tip for t in data['tickets']):
            raise ValueError('ticket_receipt_chronology_mismatch')
        for p in data['tickets']:
            eligibility(p, receipt, registration['policy'], registration['selectorSources'], allow_holdout=True)
            if (any(game_date(l) != p['slate'] for l in p['legs'])
                    or phase(registration['policy'], p['slate']) != data['phase']
                    or data['phase'] not in ('leg', 'ticket', 'holdout')):
                raise ValueError('capture_phase_or_date_mismatch')
        output.append((data, receipt))
    return sorted(output, key=lambda pair: pair[1]['committedAt'])


def load_candidate(folder, registration):
    folder = Path(folder); path = folder / 'model/artifact.json'
    receipt = json.loads((folder / 'model/freeze.json').read_text())
    if receipt['registrationSha256'] != fingerprint(registration) or receipt['artifactSha256'] != sha(path):
        raise ValueError('changed_lab_candidate')
    model = json.loads(path.read_text())
    if model['productionActive'] is not False or model['promotionAllowed'] is not False:
        raise ValueError('candidate_activation_forbidden')
    return model, receipt


def capture_snapshot(folder, output, registration, clock=utc):
    """One independent research ticket family per game/book; no historical fill."""
    folder, output = Path(folder), Path(output); snapshot = output / 'snapshot'
    manifest = verify(snapshot); now = clock(); rules = registration['policy']
    if not rules['datePlanConfirmed']:
        raise ValueError('development_dates_unconfirmed')
    day = now.astimezone(ZoneInfo('America/Toronto')).date().isoformat(); period = phase(rules, day)
    if period not in ('leg', 'ticket', 'holdout') or manifest['slate'] != day:
        raise ValueError('outside_registered_collection_period')
    if manifest['sourceHashes'] != registration['selectorSources'] or timestamp(manifest['createdAt']) > now:
        raise ValueError('changed_production_selector')
    schedule = json.loads((snapshot / 'schedule.json').read_text())
    if not 0 <= (now-timestamp(schedule['fetchedAt'])).total_seconds() <= 900:
        raise ValueError('stale_schedule')
    prior = batches(folder, registration)
    captured = {(d['gameId'], d['book']) for d, _ in prior}
    with read(snapshot / 'research.sqlite3') as db:
        details = [json.loads(r['payload']) for r in db.execute('SELECT payload FROM boards')]
    evidence = json.loads((snapshot / 'evidence.json').read_text())
    model = model_freeze = None
    if period == 'holdout':
        model, model_freeze = load_candidate(folder, registration)
        if timestamp(model_freeze['frozenAt']) >= now:
            raise ValueError('candidate_not_frozen_before_capture')
    minutes, _ = load_minutes(folder / 'comparators/minutes')
    selected, _ = load_selected(folder / 'comparators/selected'); old_minutes = MinutesChallenger().model
    coverage = []
    for game in schedule['games']:
        for book in ('fanduel', 'bet365'):
            item = {'gameId': game['id'], 'book': book, 'phase': period, 'status': 'not_captured'}
            coverage.append(item)
            if (game['id'], book) in captured:
                item.update(status='already_captured'); continue
            at = clock()
            if not eligible_game(game, at):
                item['reason'] = 'not_pregame'; continue
            try:
                rows, exclusions, metrics = pool_for(schedule, game, book, details, at)
                item.update(exclusions=exclusions, metrics=metrics)
                # Research/comparator support must not change which baseline
                # tickets are selected. Audit histories only after selection.
                inputs = ticket_rows(rows, game, snapshot, at)
                settings = {**rules['settings'], 'book': book, 'gameId': game['id'],
                            'now': at.timestamp()*1000,
                            'evidence': [e for e in evidence if e.get('book') == book and e.get('gameId') == game['id']]}
                result = solve(inputs, settings)
                options = [('primary', result.get('primary'))] + [('alternative', t) for t in result.get('alternatives', [])[:7]]
                created = clock(); tickets = []; histories = {}
                for role, ticket in options:
                    if not ticket:
                        continue
                    legs = validate_ticket(ticket, {**settings, 'now': created.timestamp()*1000,
                                                   'legCount': len(ticket['legs'])}, game['id'], inputs)
                    raw = [l['recommendation']['estimatedHit']/100 for l in legs]
                    if abs(math.prod(raw)-ticket['probability']) > 1e-10:
                        raise ValueError('altered_baseline_probability')
                    p = {'id': fingerprint([game['id'], book, role, [contract(l) for l in legs], registration]),
                         'slate': day, 'book': book, 'selection': role, 'legs': legs,
                         'capturedAt': created.isoformat(), 'predictedAt': created.isoformat(), 'eligible': True,
                         'cohort': {'captureSource': 'lab-calibration-defaults-v1',
                                    'sourceHashes': registration['selectorSources'],
                                    'settingsSha256': fingerprint(rules['settings'])},
                         'baseline': {'modelId': 'season-blend-v1', 'probabilities': raw, 'probability': math.prod(raw)}}
                    # The search may cross the freshness or tipoff boundary. Check
                    # again at prediction time, before computing any new forecast.
                    eligibility(p, {'eligible': True, 'committedAt': created.isoformat(),
                                    'earliestTipoff': game['startsAt']}, rules,
                                registration['selectorSources'], allow_holdout=True)
                    for leg in legs:
                        key = contract(leg)
                        if key not in histories:
                            histories[key] = leg_forecast(leg, snapshot / 'history', minutes,
                                                          old_minutes, selected, created)
                        if 'history' in histories[key]['missing']:
                            raise ValueError('selected_history_unavailable: '+histories[key]['missing']['history'])
                    if model is not None:
                        try:
                            p['candidate'] = predict(model, legs, role)
                        except (ValueError, KeyError, TypeError) as error:
                            p['candidate'] = None; p['candidateMissing'] = str(error)
                        forecasts = [histories[contract(l)] for l in legs]
                        p['comparators'] = {'production': math.prod(raw)}
                        try:
                            p['comparators']['selected-calibration-v3'] = predict_selected(selected, legs)['probability']
                        except (ValueError, KeyError, TypeError) as error:
                            p['selectedComparatorMissing'] = str(error)
                        if all('candidate' in f['probabilities'] for f in forecasts):
                            p['comparators']['minutes-support-v3'] = math.prod(f['probabilities']['candidate'] for f in forecasts)
                        p['candidateArtifactSha256'] = model_freeze['artifactSha256']
                    tickets.append(p)
                if not tickets:
                    item['reason'] = result.get('status', 'no_feasible_ticket'); continue
                target = output / 'captures' / (game['id']+'-'+book); target.mkdir(parents=True)
                data = {'createdAt': created.isoformat(), 'registrationSha256': fingerprint(registration),
                        'snapshotManifestSha256': sha(snapshot / 'manifest.json'), 'gameId': game['id'],
                        'book': book, 'phase': period, 'tickets': tickets, 'search': result.get('search')}
                durable(target / 'forecasts.json', data); committed = clock(); tip = timestamp(game['startsAt'])
                receipt = {'committedAt': committed.isoformat(), 'earliestTipoff': tip.isoformat(),
                           'forecastSha256': sha(target / 'forecasts.json'), 'eligible': created <= committed < tip}
                durable(target / 'receipt.json', receipt)
                if not receipt['eligible'] or clock() >= tip:
                    durable(target / 'LATE.json', {'reason': 'completed_after_tipoff'})
                    raise ValueError('late_capture')
                item.update(status='captured', tickets=len(tickets)); captured.add((game['id'], book))
            except (ValueError, KeyError, TypeError, OSError, RuntimeError, subprocess.SubprocessError) as error:
                item['reason'] = str(error)
    durable(output / 'coverage.json', coverage)
    return coverage


def training_rows(folder, snapshot, registration):
    verify(snapshot)
    proposed = [(p, r) for d, r in batches(folder, registration) if d['phase'] in ('leg', 'ticket') for p in d['tickets']]
    records = []; metadata_exclusions = Counter()
    for p, r in proposed:
        try:
            eligibility(p, r, registration['policy'], registration['selectorSources'])
            records.append((p, r))
        except (ValueError, TypeError, KeyError) as error:
            metadata_exclusions[str(error)] += 1
    with read(Path(snapshot) / 'research.sqlite3') as db:
        # Await every captured training game's final box before the single fit;
        # missing results must not select the development sample opportunistically.
        for gid in {l['gameId'] for p, _ in records for l in p['legs']}:
            row = db.execute('SELECT payload FROM final_games WHERE game_id=?', (gid,)).fetchone()
            if row is None or json.loads(row[0]).get('status') != 3:
                raise ValueError('training_labels_not_mature')
        def label(payload):
            boxes = {}
            for gid in {l['gameId'] for l in payload['legs']}:
                row = db.execute('SELECT payload FROM final_games WHERE game_id=?', (gid,)).fetchone()
                if row:
                    boxes[gid] = json.loads(row[0])
            return settle(payload['legs'], boxes, utc())
        admitted, exclusions, inventory = audit_records(records, label, registration['policy'], registration['selectorSources'])
        return admitted, dict(metadata_exclusions + Counter(exclusions)), inventory


def refresh_labels(folder):
    """Explicit read-only results transfer; never captures or predicts a past game."""
    folder = safe_output(folder); registration = validate_registration(folder)
    games = sorted({d['gameId'] for d, _ in batches(folder, registration)})
    if not games:
        return {'status': 'NO_CAPTURED_GAMES', 'copiedInputs': False}
    now = utc(); output = folder / 'labels' / now.strftime('%Y%m%dT%H%M%S.%fZ')
    pull(output, now.astimezone(ZoneInfo('America/Toronto')).date().isoformat(),
         list(registration['selectorSources']), label_games=games)
    return {'snapshot': str(output), 'games': len(games), 'productionModified': False}


def fit(folder, snapshot, clock=utc):
    folder = safe_output(folder); registration = validate_registration(folder); rules = registration['policy']
    day = clock().astimezone(ZoneInfo('America/Toronto')).date().isoformat()
    if not rules['datePlanConfirmed'] or not rules['proposedDates']['ticketTraining'][1] < day < rules['proposedDates']['holdout'][0]:
        raise ValueError('outside_registered_fit_window')
    admitted, exclusions, _ = training_rows(folder, snapshot, registration)
    model = fit_model(admitted, rules)
    target = folder / 'model'; target.mkdir(exist_ok=False)
    durable(target / 'artifact.json', model)
    durable(target / 'freeze.json', {'frozenAt': clock().isoformat(), 'artifactSha256': sha(target / 'artifact.json'),
                                    'registrationSha256': fingerprint(registration),
                                    'labelSnapshotManifestSha256': sha(Path(snapshot) / 'manifest.json'),
                                    'trainingReceiptsSha256': fingerprint([(d, r) for d, r in batches(folder, registration) if d['phase'] in ('leg', 'ticket')]),
                                    'exclusions': exclusions, 'promotionAllowed': False})
    return {'status': 'FROZEN_RESEARCH_ONLY', 'support': model['support'], 'promotionAllowed': False}


def marginal_report(rows):
    """Descriptive selected-leg scores; never count overlapping tickets twice."""
    unique = {}
    for p, settlement in rows:
        actual = {leg['id']: leg for leg in settlement['legs']}
        for leg, q in zip(p['legs'], p['candidate']['legProbabilities']):
            unique.setdefault(contract(leg), {'leg': leg, 'candidate': q,
                              'production': leg['recommendation']['estimatedHit']/100,
                              'y': int(actual[leg['id']]['status'] == 'won')})
    values = list(unique.values())
    def summarize(group):
        return {'contracts': len(group), 'games': len({r['leg']['gameId'] for r in group}),
                'dates': len({game_date(r['leg']) for r in group}),
                **{k: score([r[k] for r in group], [r['y'] for r in group])
                   for k in ('candidate', 'production')}}
    def history_slice(leg):
        n = leg['recommendation'].get('effectiveGames')
        return 'unknown' if n is None else 'under_10' if n < 10 else '10_to_24' if n < 25 else '25_plus'
    def role_slice(leg):
        value = leg.get('pregame', {}).get('role', {}).get('roleIndicators', {}).get('roleChanged')
        return 'unknown' if value is None else 'changed' if value else 'unchanged'
    slices = {}
    for name, key in [('stat', lambda l: l['metric']), ('history', history_slice), ('role', role_slice)]:
        slices[name] = {label: summarize([r for r in values if key(r['leg']) == label])
                        for label in sorted({key(r['leg']) for r in values})}
    return {'overall': summarize(values), 'slices': slices,
            'scope': 'Descriptive, duplicate-free selected legs on fully gradable tickets; not independent games or a promotion test.'}


def evaluate(folder, snapshot, clock=utc):
    folder = safe_output(folder); registration = validate_registration(folder); verify(snapshot)
    model, freeze = load_candidate(folder, registration)
    with read(Path(snapshot) / 'research.sqlite3') as db:
        boxes = {r['game_id']: json.loads(r['payload']) for r in db.execute('SELECT * FROM final_games')}
    seen = set(); states = Counter(); rows = {'primary': [], 'alternative': []}; held = []; marginal_rows = []
    for data, receipt in batches(folder, registration):
        if data['phase'] != 'holdout':
            continue
        for p in data['tickets']:
            key = (p['selection'], tuple(sorted(contract(l) for l in p['legs'])))
            if key in seen:
                continue
            seen.add(key); held.append(p)
            if p['candidateArtifactSha256'] != freeze['artifactSha256'] or timestamp(freeze['frozenAt']) >= timestamp(p['predictedAt']):
                raise ValueError('wrong_or_late_candidate')
            if p.get('candidate') is not None and predict(model, p['legs'], p['selection']) != p['candidate']:
                raise ValueError('candidate_prediction_changed')
            if abs(math.prod(l['recommendation']['estimatedHit']/100 for l in p['legs'])-p['comparators']['production']) > 1e-10:
                raise ValueError('production_comparator_changed')
            s = settle(p['legs'], boxes, clock()); states[p['selection']+':'+s['status']] += 1
            if s['outcome'] in (0, 1) and p.get('candidate') is not None:
                marginal_rows.append((p, s))
                rows[p['selection']].append({'date': p['slate'], 'legs': p['legs'], 'y': s['outcome'],
                                              'candidate': p['candidate'], 'comparators': p['comparators']})
    comparisons = {role: {key: comparison(values, key) for key in ('production', 'minutes-support-v3', 'selected-calibration-v3')}
                   for role, values in rows.items()}
    # Final decisions remain a separate scientific review; no automatic promotion.
    required = registration['policy']['minimumEvaluation']; primary = rows['primary']
    counts = {'primaryTickets': len(primary), 'games': len({l['gameId'] for r in primary for l in r['legs']}),
              'dates': len({r['date'] for r in primary}), 'wins': sum(r['y'] for r in primary),
              'losses': sum(1-r['y'] for r in primary)}
    blockers = [f'{k}_below_floor' for k, n in counts.items() if n < required[k]]
    primary_captured = [p for p in held if p['selection'] == 'primary']
    coverage = sum(p.get('candidate') is not None for p in primary_captured)/len(primary_captured) if primary_captured else 0.
    if coverage < required['modeledCoverage']:
        blockers.append('modeled_coverage_below_floor')
    if clock().astimezone(ZoneInfo('America/Toronto')).date().isoformat() <= registration['policy']['proposedDates']['holdout'][1]:
        blockers.append('fixed_holdout_not_complete')
    if any(k.endswith((':awaiting_data', ':pending', ':review_required')) for k in states):
        blockers.append('labels_not_mature')
    for name, c in comparisons['primary'].items():
        if c.get('paired', 0) < required['pairedPerComparator']:
            blockers.append(name+':insufficient_paired_support'); continue
        a, b = c['candidate'], c['current']
        if c['brierDifference'] > -.001 or any(a[k] > b[k] for k in ('logLoss', 'ece')) or abs(a['predicted']-a['observed']) > abs(b['predicted']-b['observed']):
            blockers.append(name+':metric_guardrail_failed')
        intervals = c['calendarDayIntervals']
        if any(intervals.get(str(k)) is None or intervals[str(k)][1] >= 0 for k in (2, 7)):
            blockers.append(name+':uncertainty_unresolved')
    blockers.append('independent_subgroup_review_required')
    return {'at': clock().isoformat(), 'status': 'UNVERIFIED', 'promotionAllowed': False,
            'states': dict(states), 'primaryEvidence': counts, 'modeledPrimaryCoverage': coverage, 'comparisons': comparisons,
            'selectedMarginals': marginal_report(marginal_rows),
            'blockers': blockers, 'finalReviewRequired': True,
            'scope': 'Fixed baseline-selected research tickets. No claim of improved selection, executable quotes or ROI.'}


def run(folder):
    folder = safe_output(folder); registration = validate_registration(folder); now = utc()
    rules = registration['policy']; day = now.astimezone(ZoneInfo('America/Toronto')).date().isoformat()
    if not rules['datePlanConfirmed']:
        return {'status': 'DATES_UNCONFIRMED', 'copiedInputs': False, 'promotionAllowed': False}
    period = phase(rules, day)
    if period not in ('leg', 'ticket', 'holdout'):
        return {'status': 'NO_COLLECTION_WINDOW', 'phase': period, 'copiedInputs': False, 'promotionAllowed': False}
    with (folder / 'run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if period == 'holdout':
            load_candidate(folder, registration)
        output = folder / 'runs' / now.strftime('%Y%m%dT%H%M%S.%fZ'); output.mkdir(parents=True)
        games = sorted({d['gameId'] for d, _ in batches(folder, registration)})
        pull(output / 'snapshot', day, list(registration['selectorSources']), label_games=games)
        coverage = capture_snapshot(folder, output, registration)
        if period == 'holdout':
            durable(output / 'evaluation.json', evaluate(folder, output / 'snapshot'))
        return {'output': str(output), 'coverage': coverage, 'promotionAllowed': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__); commands = parser.add_subparsers(dest='command', required=True)
    a = commands.add_parser('run'); a.add_argument('experiment')
    a = commands.add_parser('labels'); a.add_argument('experiment')
    for name in ('fit', 'evaluate'):
        a = commands.add_parser(name); a.add_argument('experiment'); a.add_argument('snapshot')
    args = parser.parse_args()
    if args.command in ('run', 'labels'):
        value = (run if args.command == 'run' else refresh_labels)(args.experiment)
    else:
        value = (fit if args.command == 'fit' else evaluate)(args.experiment, args.snapshot)
    print(json.dumps(value, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
