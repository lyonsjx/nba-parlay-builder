"""Map official game-scoped NBA injury reports to the loaded NBA rosters."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
import re
from urllib.error import HTTPError
from urllib.request import urlopen
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/Toronto")
BASE = "https://ak-static.cms.nba.com/referee/injury/"


def normalized(text):
    return " ".join(text.replace("’", "'").split())


def parse_report(text, games):
    text = normalized(text)
    header = re.search(r"Injury Report: (\d\d/\d\d/\d\d) (\d\d:\d\d [AP]M)", text)
    if not header:
        raise ValueError("Official report publication time missing")
    published = datetime.strptime(" ".join(header.groups()), "%m/%d/%y %I:%M %p").replace(tzinfo=ET)
    matches = {}
    team_names = {}
    for game in games:
        tag = game["away"]["abbreviation"] + "@" + game["home"]["abbreviation"]
        matches[
            (
                datetime.fromisoformat(game["startsAt"].replace("Z", "+00:00"))
                .astimezone(ET)
                .strftime("%m/%d/%Y"),
                tag,
            )
        ] = game
        for side in ("home", "away"):
            team = game[side]
            for name in (team["name"], "LA Clippers" if team["abbreviation"] == "LAC" else None):
                if name:
                    team_names[name] = team["id"]
    day, game, team = None, None, None
    names = "|".join(re.escape(k) for k in sorted(team_names, key=len, reverse=True))
    pattern = re.compile(
        r"\b(?P<date>\d\d/\d\d/20\d\d)\b|\b(?P<game>[A-Z]{2,3}@[A-Z]{2,3})\b"
        + (r"|\b(?P<team>" + names + r")\b" if names else "")
    )
    events = list(pattern.finditer(text))
    statuses = {}
    for idx, event in enumerate(events):
        if event.lastgroup == "date":
            day = event.group()
            game = team = None
        elif event.lastgroup == "game":
            game = matches.get((day, event.group()))
            team = None
        else:
            team = team_names[event.group()]
        if not game or team not in game["rosters"]:
            continue
        block = text[event.end() : events[idx + 1].start() if idx + 1 < len(events) else len(text)]
        for pid, name in game["rosters"][team].items():
            words = normalized(name).split()
            variants = [
                re.escape(" ".join(words[i:])) + r",\s*" + re.escape(" ".join(words[:i]))
                for i in range(1, len(words))
            ]
            if not variants:
                continue
            found = re.findall(
                r"(?<![\w'-])(?:"
                + "|".join(variants)
                + r")\s+(Out|Doubtful|Questionable|Probable|Available)\b",
                block,
                re.I,
            )
            if len(set(found)) > 1:
                raise ValueError("Conflicting player statuses in one NBA injury report")
            if found:
                statuses.setdefault(game["id"], {})[pid] = found[0].title()
    return published.astimezone(timezone.utc).isoformat(), statuses


def sync_report(store):
    try:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
    except ImportError:
        raise ValueError("Install overhaul/requirements.txt to read NBA injury PDFs") from None
    now = datetime.now(timezone.utc)
    local = (now - timedelta(minutes=2)).astimezone(ET)
    slot = local.replace(minute=local.minute // 15 * 15, second=0, microsecond=0)
    games = [
        g
        for _, _, g in store.nba_snapshots(now)
        if g["status"] == 1 and datetime.fromisoformat(g["startsAt"].replace("Z", "+00:00")) > now
    ]
    if not games:
        return {"games": 0, "message": "No upcoming games loaded"}
    for offset in range(3):
        timestamp = slot - timedelta(minutes=15 * offset)
        url = BASE + "Injury-Report_" + timestamp.strftime("%Y-%m-%d_%I_%M%p") + ".pdf"
        try:
            with urlopen(url, timeout=10) as response:
                content = response.read(5_000_001)
        except HTTPError as error:
            if error.code in (403, 404):
                continue
            raise
        if not content.startswith(b"%PDF-") or len(content) > 5_000_000:
            raise ValueError("Invalid injury report document")
        try:
            text = " ".join(page.extract_text() for page in PdfReader(BytesIO(content)).pages)
        except PyPdfError as error:
            raise ValueError("Unable to read the official injury report") from error
        published, players = parse_report(text, games)
        if datetime.fromisoformat(published) != timestamp:
            raise ValueError("NBA report timestamp differs from the requested edition")
        received = datetime.now(timezone.utc).isoformat()
        store.save_report(published, received, {"url": url, "players": players})
        return {
            "reported": published,
            "games_with_matches": len(players),
            "matched_players": sum(map(len, players.values())),
        }
    raise ValueError("Recent official NBA injury reports unavailable")
