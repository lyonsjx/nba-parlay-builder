from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict
from datetime import timedelta
from zoneinfo import ZoneInfo

from .availability import UNCERTAIN, RotationHistory, attach_availability
from .bookfeeds import SOURCE as FANLINE_SOURCE
from .defense import current_defense
from .domain import STATS, Leg, Market, Scenario, utc
from .model import MODEL_VERSION, project
from .pricing import correlation_grid, market_reference, single_summary
from .profile import profile
from .scenarios import split_history, summarize_scenario
from .store import Store
from .strategy import SelectionPolicy, add_grid_score, daily_card


class Application:
    def __init__(
        self, store: Store, as_of: str, projections=None, policy: SelectionPolicy | None = None
    ):
        self.store, self.as_of = store, as_of
        self.projections = projections or []
        self.policy = policy or SelectionPolicy()

    def current_markets(self):
        latest = {}
        for market in self.store.load("markets", self.as_of) + self.store.board_markets(self.as_of):
            if market.id not in latest or utc(market.observed_at) > utc(latest[market.id].observed_at):
                latest[market.id] = market
        standard = {}
        for m in latest.values():
            key = (
                (m.game_id, m.book, m.player_id, m.stat)
                if m.source in ("The Odds API", "Observed by user", FANLINE_SOURCE)
                else (m.id,)
            )
            if key not in standard or utc(m.observed_at) > utc(standard[key].observed_at):
                standard[key] = m
        return sorted(standard.values(), key=lambda m: (m.starts_at, m.player_name, m.stat, m.line))

    def game_contexts(self):
        report = self.store.latest_report(self.as_of)
        now = utc(self.as_of)
        lineups = self.store.lineup_snapshots(now)
        contexts = []
        for _, _, game in self.store.nba_snapshots(now):
            attach_availability(game, lineups, report, now)
            contexts.append(game)
        return contexts, report

    def state(self):
        status = self.store.status()
        zone = ZoneInfo(self.policy.timezone)
        now = utc(self.as_of)
        markets = self.current_markets()
        day = now.astimezone(zone).date()
        if status["data_kind"] == "synthetic" and markets:
            day = utc(markets[0].starts_at).astimezone(zone).date()
        markets = [
            m
            for m in markets
            if utc(m.starts_at).astimezone(zone).date() == day and utc(m.starts_at) > now
        ]
        contexts, report = self.game_contexts()
        games = [g for g in contexts if utc(g["startsAt"]).astimezone(zone).date() == day]
        closed = {g["id"] for g in games if g["status"] != 1 or utc(g["startsAt"]) <= now}
        inactive = {(g["id"], pid) for g in games for pid in g["inactive"]}
        markets = [
            m for m in markets if m.game_id not in closed and (m.game_id, m.player_id) not in inactive
        ]
        players = {}
        for g in games:
            for side in ("away", "home"):
                tid = g[side]["id"]
                roster = g["rosters"][tid]
                for pid, name in roster.items():
                    if g["id"] not in closed and (g["id"], pid) in inactive:
                        continue
                    teammates = sorted(set(roster) - {pid}, key=roster.get)
                    players[g["id"], pid] = dict(
                        id=pid,
                        name=name,
                        game_id=g["id"],
                        pregame_closed=g["id"] in closed,
                        team_id=tid,
                        team=g[side]["abbreviation"],
                        position=g.get("roster_positions", {}).get(tid, {}).get(pid)
                        or g.get("positions", {}).get(tid, {}).get(pid),
                        teammates=teammates,
                        status=g["availability"].get(pid),
                        pregame=g["pregame"].get(pid),
                        teammate_names=roster,
                        inactive=[i for i in teammates if (g["id"], i) in inactive],
                    )
        known_games = {g["id"]: g for g in contexts}
        markets = [
            m
            for m in markets
            if m.game_id not in known_games
            or (
                (m.game_id, m.player_id) in players
                and players[m.game_id, m.player_id]["team_id"] == m.team_id
                and utc(m.starts_at) == utc(known_games[m.game_id]["startsAt"])
            )
        ]
        unmatched = [m for m in markets if (m.game_id, m.player_id) not in players]
        logs = self.store.load("logs", self.as_of) if unmatched else []
        for m in unmatched:
            history = [r for r in logs if r.player_id == m.player_id and r.team_id == m.team_id]
            teammates = sorted({t for r in history for t in r.teammate_status})
            players[m.game_id, m.player_id] = dict(
                id=m.player_id,
                name=m.player_name,
                game_id=m.game_id,
                team_id=m.team_id,
                teammates=teammates,
            )
        historical = {}
        for g in sorted(contexts, key=lambda x: x["startsAt"]):
            if g["status"] != 3:
                continue
            for tid, roster in g["rosters"].items():
                historical.setdefault(tid, {}).update(roster)
        active = {(p["team_id"], p["id"]) for p in players.values()}
        team_labels = {g[s]["id"]: g[s]["abbreviation"] for g in contexts for s in ("home", "away")}
        for tid, roster in historical.items():
            for pid, name in roster.items():
                if (tid, pid) in active:
                    continue
                players["history:" + tid, pid] = dict(
                    id=pid,
                    name=name,
                    game_id="history:" + tid,
                    team_id=tid,
                    team=team_labels[tid],
                    historical=True,
                    teammates=sorted(set(roster) - {pid}, key=roster.get),
                    teammate_names=roster,
                )
        saved_lines = self.store.historical_lines(
            [g for g in games if g["id"] in closed], as_of=self.as_of
        )
        research_markets = [
            row for (gid, tid, pid, _, _), row in saved_lines.items()
            if (gid, pid) in players and players[gid, pid]["team_id"] == tid
        ]
        combo_markets = [asdict(m) for m in markets if m.stat not in STATS]
        markets = [m for m in markets if m.stat in STATS]
        eligible = [m for m in markets if players[m.game_id, m.player_id].get("status") not in UNCERTAIN]
        card = daily_card(
            eligible,
            self.projections,
            self.store.load("quotes", self.as_of),
            as_of=self.as_of,
            slate_date=day.isoformat(),
            policy=self.policy,
        )
        return {
            **status,
            "as_of": self.as_of,
            "slate_date": day.isoformat(),
            "teams": {
                team["id"]: {k: team.get(k) for k in ("name", "nickname", "abbreviation")}
                for game in contexts for team in (game["away"], game["home"])
            },
            "games": [
                {
                    "id": g["id"],
                    "away_id": g["away"]["id"],
                    "home_id": g["home"]["id"],
                    "away": g["away"]["abbreviation"],
                    "home": g["home"]["abbreviation"],
                    "starts_at": g["startsAt"],
                    "status": g["status"],
                }
                for g in sorted(games, key=lambda g: g["startsAt"])
            ],
            "injury_report": {k: report[k] for k in ("url", "published")} if report else None,
            "players": sorted(players.values(), key=lambda p: (
                bool(p.get("historical")), bool(p.get("pregame_closed")), p["name"]
            )),
            "saved_pregame_markets": research_markets,
            "milestone_quotes": [
                r for r in self.store.fanduel_milestones(games, now)
                if (r["game_id"], r["player_id"]) in players
                and players[r["game_id"], r["player_id"]]["team_id"] == r["team_id"]
            ],
            "combo_markets": combo_markets,
            "markets": [
                {**asdict(m), "leg_keys": {s: Leg(m, s).key for s in ("over", "under")}} for m in markets
            ],
            "card": card,
            "recommendation_status": "Qualified selections from the evaluated model."
            if card["singles"]
            else "No qualifying selections. The projection model is still being evaluated.",
        }

    def paper_card(self, *, save=True, include_scores=False, book=None):
        state = self.state()
        markets = [Market(**{k: v for k, v in m.items() if k != "leg_keys"}) for m in state["markets"]]
        if book is not None:
            markets = [m for m in markets if m.book == book]
        fresh_since = utc(self.as_of) - timedelta(minutes=self.policy.maximum_price_age_minutes)
        candidates = defaultdict(list)
        for market in markets:
            if include_scores or utc(market.observed_at) >= fresh_since:
                candidates[market.game_id, market.player_id, market.team_id].append(market)
        logs, boxes = self.store.log_history(self.as_of)
        contexts, _ = self.game_contexts()
        games = {g["id"]: g for g in contexts}
        defense = current_defense(self.store, contexts, boxes, self.as_of) if candidates else None
        players = {(p["game_id"], p["id"]): p for p in state["players"]}
        rotations = RotationHistory(contexts, boxes, self.as_of) if candidates else None
        projections = []
        saved_price_scores = {}
        unavailable = {}
        for gid, pid, tid in sorted(candidates):
            player = players[gid, pid]
            offers = candidates[gid, pid, tid]
            if player.get("status") in UNCERTAIN:
                if include_scores:
                    unavailable.update((m.id, player["status"]) for m in offers)
                continue
            scenario = Scenario(pid, tid, tuple(player.get("inactive", [])))
            try:
                matchup = defense.estimate(games.get(gid), tid, pid)
                forecast = project(logs, scenario, gid, self.as_of, defense=matchup, samples=12000)
                forecast.evidence["rotation"] = rotations.read(games.get(gid), tid, pid)
            except ValueError as error:
                if "At least three" not in str(error):
                    raise
                if include_scores:
                    unavailable.update((m.id, "Needs 3 eligible games") for m in offers)
                continue
            if any(utc(m.observed_at) >= fresh_since for m in offers):
                projections.append(forecast)
            # Saved quotes support line research, but cannot qualify a single or a slice.
            for market in offers:
                if utc(market.observed_at) < fresh_since:
                    for side in ("over", "under"):
                        leg = Leg(market, side)
                        add_grid_score(saved_price_scores, leg, single_summary(forecast.draws, leg), forecast)
        card = daily_card(
            markets,
            projections,
            self.store.load("quotes", self.as_of),
            as_of=self.as_of,
            slate_date=state["slate_date"],
            policy=self.policy,
            research_only=True,
            include_scores=include_scores,
        )

        card["model_version"] = MODEL_VERSION
        if include_scores:
            card.update(saved_price_scores=saved_price_scores, unavailable=unavailable,
                        markets=[m for m in state["markets"] if book is None or m["book"] == book])
        if save and card["singles"]:
            self.store.record_forecast("paper:" + self.as_of, self.as_of, card)
        return card

    def research(self, payload: dict):
        scenario = Scenario(
            player_id=payload["player_id"],
            team_id=payload["team_id"],
            absent_teammates=tuple(payload.get("absent_teammates", [])),
            projected_minutes=float(payload["projected_minutes"])
            if payload.get("projected_minutes") is not None
            else None,
        )
        markets = [
            market
            for market in self.current_markets()
            if market.stat in STATS and market.player_id == scenario.player_id
            and market.game_id == payload["game_id"]
            and market.team_id == scenario.team_id
        ]
        contexts, _ = self.game_contexts()
        game = next((g for g in contexts if g["id"] == payload["game_id"]), None)
        matchup = None
        pregame_closed = game is not None and (game["status"] != 1 or utc(game["startsAt"]) <= utc(self.as_of))
        if game:
            roster = game["rosters"].get(scenario.team_id, {})
            if scenario.player_id not in roster or not set(scenario.absent_teammates).issubset(roster):
                raise ValueError("Selected players must belong to this game's roster")
            if not pregame_closed and scenario.player_id in game["inactive"]:
                raise ValueError("Player is listed inactive")
        elif payload["game_id"] == "history:" + scenario.team_id:
            roster = {
                pid
                for g in contexts
                if g["status"] == 3
                for pid in g["rosters"].get(scenario.team_id, {})
            }
            if scenario.player_id not in roster or not set(scenario.absent_teammates).issubset(roster):
                raise ValueError("No matching teammates in the imported history")
        elif not markets or min(utc(m.starts_at) for m in markets) <= utc(self.as_of):
            raise ValueError("No upcoming game for this player")
        logs, boxes = self.store.log_history(self.as_of)
        rotation = RotationHistory(contexts, boxes, self.as_of).read(game, scenario.team_id, scenario.player_id) if game and not pregame_closed else None
        groups = split_history(logs, scenario, self.as_of)
        if payload.get("view") == "prop":
            from .player_view import player_view

            view = player_view(self.store, contexts, game, scenario, groups, boxes,
                               payload.get("phase", "All games"), self.as_of, payload.get("season"))
            view["rotation"] = rotation
            return view
        summary = summarize_scenario(groups, scenario, self.as_of)
        if game or payload["game_id"].startswith("history:"):
            matchup = profile(
                self.store,
                contexts,
                game,
                scenario,
                self.as_of,
                payload.get("shot_type", "all"),
                payload.get("shooters", "all"),
                player_game_ids={row.game_id for row in groups["without"]}
                if scenario.absent_teammates
                else None,
                boxes=boxes,
            )
        forecast = (
            project(
                logs, scenario, payload["game_id"], self.as_of,
                defense=current_defense(self.store, contexts, boxes, self.as_of).estimate(
                    game, scenario.team_id, scenario.player_id
                ) if game else None,
            )
            if not pregame_closed
            and not payload["game_id"].startswith("history:")
            and summary["groups"]["all"]["games"] >= 3
            else None
        )
        if forecast:
            forecast.evidence["rotation"] = rotation
        singles = []
        for market in markets if forecast else []:
            singles.append(
                {
                    "market": asdict(market),
                    "reference": market_reference(market),
                    "over": single_summary(forecast.draws, Leg(market, "over")),
                    "under": single_summary(forecast.draws, Leg(market, "under")),
                }
            )
        return {
            "scenario": asdict(scenario),
            "comparison": summary,
            "correlations": correlation_grid(forecast.draws, markets) if forecast else [],
            "matchup": matchup,
            "projection": {"model_version": forecast.model_version, **forecast.evidence}
            if forecast
            else None,
            "markets": singles,
            "synthetic": self.store.status()["data_kind"] == "synthetic",
        }
