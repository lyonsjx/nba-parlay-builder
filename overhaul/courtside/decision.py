"""Freeze a research read for the exact selections entered on a personal ticket."""

from .application import Application
from .availability import UNCERTAIN, RotationHistory
from .defense import current_defense
from .domain import COMBOS, Scenario, utc
from .model import project
from .pricing import phi
from .scenarios import eligible_history


def matches(selection, leg, book, placed):
    market = selection["market"]
    return (
        selection["side"] == leg["side"]
        and market["book"] == book
        and all(
            market[k] == leg[k]
            for k in ("game_id", "team_id", "player_id", "stat", "line")
        )
        and utc(market["starts_at"]) == utc(leg["starts_at"])
        and utc(market["observed_at"]) <= placed
    )


def saved_read(cards, leg, book, placed):
    """A late log can cite only a matching forecast that already existed."""
    for card in reversed(cards):
        if utc(card["as_of"]) > placed:
            continue
        for pick in card["singles"]:
            candidates = [pick]
            partner = pick.get("research_partner")
            if partner:
                candidates.append(partner["secondary"])
            candidates.extend(
                s["secondary"]
                for s in card["slices"]
                if s["anchor"].get("key") == pick.get("key") and pick.get("key")
            )
            evidence = pick.get("evidence", {})
            if "scenario_out" in leg and set(leg["scenario_out"]) != set(
                evidence.get("absent_teammates", [])
            ):
                continue
            for selection in candidates:
                if (
                    "win_probability" in selection
                    and "push_probability" in selection
                    and matches(selection, leg, book, placed)
                ):
                    return {
                        "source": "saved_paper",
                        "as_of": card["as_of"],
                        "model": card.get("model_version"),
                        "mean": evidence.get("mean", {}).get(leg["stat"]),
                        "minutes": evidence.get("projected_minutes"),
                        "rotation": evidence.get("rotation"),
                        "win": selection["win_probability"],
                        "push": selection["push_probability"],
                    }
    return {
        "source": "unavailable",
        "detail": "No matching forecast was saved before this bet.",
    }


def ticket_read(store, legs, book, price, placed, logged):
    cutoff = placed.isoformat()
    app = Application(store, cutoff)
    contexts, _ = app.game_contexts()
    games = {g["id"]: g for g in contexts}
    history = defense = cards = rotations = None
    projections = {}
    reads, hits = [], []
    for leg in legs:
        gid, tid, pid = leg["game_id"], leg["team_id"], leg["player_id"]
        g = games.get(gid)
        if logged >= utc(leg["starts_at"]):
            if cards is None:
                cards = store.paper_forecasts(cutoff)
            reads.append(saved_read(cards, leg, book, placed))
            continue
        roster = g["rosters"].get(tid, {}) if g else {}
        if (
            not g
            or g["status"] != 1
            or placed >= utc(g["startsAt"])
            or pid not in roster
            or pid in g["inactive"]
            or g["availability"].get(pid) in UNCERTAIN
        ):
            reads.append(
                {
                    "source": "unavailable",
                    "rotation": g["pregame"].get(pid) if g else None,
                    "detail": "Roster or availability data did not support a forecast at bet time.",
                }
            )
            continue
        absent = tuple(
            sorted(leg.get("scenario_out", set(roster).intersection(g["inactive"])))
        )
        if not set(absent).issubset(roster):
            reads.append(
                {
                    "source": "unavailable",
                    "detail": "The selected lineup was unavailable at bet time.",
                }
            )
            continue
        key = gid, tid, pid, absent
        if key not in projections:
            if history is None:
                history, boxes = store.log_history(cutoff)
                rotations = RotationHistory(contexts, boxes, cutoff)
            scenario = Scenario(pid, tid, absent)
            if len(eligible_history(history, scenario, cutoff)) < 3:
                projections[key] = None
            else:
                if defense is None:
                    defense = current_defense(store, contexts, boxes, cutoff)
                projections[key] = project(
                    history,
                    scenario,
                    gid,
                    cutoff,
                    defense=defense.estimate(g, tid, pid),
                )
        forecast = projections[key]
        if forecast is None:
            reads.append(
                {
                    "source": "unavailable",
                    "detail": "Fewer than three eligible games at bet time.",
                }
            )
            continue
        stats = COMBOS.get(leg["stat"], (leg["stat"],))
        values = [sum(draw[s] for s in stats) for draw in forecast.draws]
        wins = [
            v > leg["line"] if leg["side"] == "over" else v < leg["line"]
            for v in values
        ]
        ev = forecast.evidence
        matchup = ev.get("opponent_defense") or {}
        volume = matchup.get("volume", {})
        fields = set(stats).intersection(("rebounds", "assists"))
        if "threes" in stats or "points" in stats:
            fields.add("three_attempts")
        if "points" in stats:
            fields.update(("two_attempts", "ft_attempts"))
        factors = {k: volume[k] for k in sorted(fields.intersection(volume))}
        reads.append(
            {
                "source": "model",
                "as_of": cutoff,
                "model": forecast.model_version,
                "mean": sum(values) / len(values),
                "minutes": ev["projected_minutes"],
                "rotation": rotations.read(g, tid, pid),
                "games": ev["games"],
                "win": sum(wins) / len(wins),
                "push": values.count(leg["line"]) / len(values),
                "opponent": matchup.get("opponent"),
                "matchup_volume": factors,
                "absent": [roster[p] for p in absent],
                "absence_games": ev["matching_absence_games"],
            }
        )
        if len(legs) == 2:
            hits.append((key, wins))
    result = {"legs": reads, "recorded_at": logged.isoformat()}
    if len(legs) == 1 and "win" in reads[0]:
        read = reads[0]
        read["expected_net_per_unit"] = read["win"] * price + read["push"] - 1
    pair = None
    if len(hits) == 2 and hits[0][0] == hits[1][0]:
        a, b = hits[0][1], hits[1][1]
        joint = sum(x and y for x, y in zip(a, b)) / len(a)
        pair = {
            "joint": joint,
            "independent": reads[0]["win"] * reads[1]["win"],
            "correlation": phi(a, b),
        }
    elif len(legs) == 2 and cards and all(r["source"] == "saved_paper" for r in reads):
        for card in reversed(cards):
            if not all(r["as_of"] == card["as_of"] for r in reads):
                continue
            for saved in card["slices"]:
                if any(
                    matches(saved["anchor"], legs[i], book, placed)
                    and matches(saved["secondary"], legs[1 - i], book, placed)
                    for i in (0, 1)
                ):
                    pair = {
                        "joint": saved["joint_win_probability"],
                        "independent": saved["independent_reference_probability"],
                        "correlation": saved["hit_correlation"],
                    }
                    break
            if pair:
                break
    if pair is not None:
        if all(l["line"] % 1 for l in legs):
            pair["break_even"] = 1 / price
        result["pair"] = pair
    return result
