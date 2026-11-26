"""Research-only, point-in-time assist comparison on local SQLite snapshots."""

import argparse
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from math import exp
from pathlib import Path

from .domain import utc
from .pricing import american_to_decimal, two_sided_reference


def poisson_over(line, mean):
    term = total = exp(-mean)
    for k in range(1, int(line) + 1):
        term *= mean / k
        total += term
    return max(0, min(1, 1 - total))


def metrics(rows):
    bins = defaultdict(list)
    for probability, outcome in rows:
        bins[min(9, int(probability * 10))].append((probability, outcome))
    return {
        "n": len(rows),
        "brier": sum((p - y) ** 2 for p, y in rows) / len(rows) if rows else None,
        "calibration": [
            {"bin": low, "n": len(items), "mean_probability": sum(p for p, _ in items) / len(items),
             "observed": sum(y for _, y in items) / len(items)}
            for low, items in sorted(bins.items())
        ],
    }


def compare(db, start, end):
    start, end = utc(start), utc(end)
    if start >= end:
        raise ValueError("Holdout end must follow start")
    games, history, final, lines = {}, defaultdict(list), {}, {}
    for gid, received, context, logs in db.execute(
        "SELECT id,received,context,logs FROM nba_games ORDER BY received"
    ):
        game = json.loads(context)
        if game["status"] != 3:
            continue
        games[gid] = utc(game["startsAt"])
        for row in json.loads(logs):
            key = (gid, row["team_id"], row["player_id"])
            final[key] = row
            history[(row["team_id"], row["player_id"])].append((utc(received), gid, row))
    for gid, tid, pid, captured, starts, line, over, under in db.execute(
        """SELECT game_id,team_id,player_id,captured,starts_at,line,over_american,under_american
        FROM archived_fanduel_lines WHERE stat='assists' AND captured<starts_at ORDER BY captured"""
    ):
        if gid in games and start <= games[gid] < end and utc(starts) == games[gid]:
            key = (gid, tid, pid)
            lines[key] = (line, over, under)
    lines = {key: value for key, value in lines.items() if value[0] >= 0 and value[0] % 1 == .5}

    cohorts = {name: defaultdict(list) for name in ("all", "tracking_covered", "fallback")}
    skipped = defaultdict(int)
    for (gid, tid, pid), (line, over, under) in lines.items():
        target = final.get((gid, tid, pid))
        if not target or not target["minutes"] or pid in target.get("early_exit_ids", ()):
            skipped["missing_or_ungradable_final"] += 1
            continue
        tip = games[gid]
        prior = {}
        for received, prior_gid, row in history[(tid, pid)]:
            if received < tip and games[prior_gid] < tip:
                prior[prior_gid] = row
        rows = [
            row for _, row in sorted(prior.items(), key=lambda item: games[item[0]])
            if row["minutes"] > 0 and pid not in row.get("early_exit_ids", ())
        ][-20:]
        if len(rows) < 3:
            skipped["fewer_than_three_prior_games"] += 1
            continue
        minutes_total = sum(row["minutes"] for row in rows)
        minutes = minutes_total / len(rows)
        baseline = poisson_over(line, minutes * sum(row["assists"] for row in rows) / minutes_total)
        tracked = [
            row for row in rows if row.get("potential_assists") is not None
            and row["potential_assists"] >= row["assists"]
        ]
        candidate = baseline
        group = "fallback"
        if len(tracked) >= 5:
            chances = sum(row["potential_assists"] for row in tracked)
            rate = chances / sum(row["minutes"] for row in tracked)
            # Fixed shrinkage toward 50%, specified before scoring the holdout.
            conversion = (sum(row["assists"] for row in tracked) + 5) / (chances + 10)
            candidate = poisson_over(line, minutes * rate * conversion)
            group = "tracking_covered"
        outcome = int(target["assists"] > line)
        price = two_sided_reference(american_to_decimal(over), american_to_decimal(under))["over"]
        for cohort in ("all", group):
            for name, probability in (("baseline", baseline), ("candidate", candidate), ("no_vig", price)):
                cohorts[cohort][name].append((probability, outcome))
    return {
        "holdout_start": start.isoformat(), "holdout_end": end.isoformat(),
        "archived_half_lines": len(lines), "skipped": dict(skipped),
        "results": {cohort: {name: metrics(rows[name]) for name in ("baseline", "candidate", "no_vig")}
                    for cohort, rows in cohorts.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("start", help="Inclusive UTC holdout start")
    parser.add_argument("end", help="Exclusive UTC holdout end")
    args = parser.parse_args()
    with closing(sqlite3.connect(args.snapshot.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        print(json.dumps(compare(db, args.start, args.end), indent=2))


if __name__ == "__main__":
    main()
