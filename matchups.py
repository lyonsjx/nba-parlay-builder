"""Normalize NBA schedules and current-season rosters for matchup browsing."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

TORONTO = ZoneInfo('America/Toronto')


def tonight_date(now=None):
    return (now or datetime.now(timezone.utc)).astimezone(TORONTO).date().isoformat()


def normalize_scoreboard(payload, day):
    board = payload.get('scoreboard')
    if not isinstance(board, dict) or board.get('gameDate') != day or not isinstance(board.get('games'), list):
        raise ValueError('NBA scoreboard returned an unexpected date or format.')
    games, seen = [], set()
    for raw in board['games']:
        game_id = str(raw.get('gameId') or '')
        if not game_id or game_id in seen:
            continue
        sides = {}
        for side in ('away', 'home'):
            team = raw.get(side + 'Team') or {}
            if not team.get('teamId') or not team.get('teamTricode'):
                raise ValueError('NBA scoreboard is missing a matchup team.')
            sides[side] = {
                'id': str(team['teamId']), 'abbreviation': team['teamTricode'],
                'name': ' '.join(str(team.get(k) or '') for k in ('teamCity', 'teamName')).strip(),
                'nickname': team.get('teamName', ''), 'score': team.get('score'),
            }
        starts_at = raw.get('gameTimeUTC') or ''
        if starts_at:
            start = datetime.fromisoformat(starts_at.replace('Z', '+00:00'))
            if start.astimezone(TORONTO).date().isoformat() != day:
                continue
        games.append({'id':game_id, 'startsAt':starts_at, 'status':raw.get('gameStatus'), 'statusText':raw.get('gameStatusText') or '', **sides})
        seen.add(game_id)
    return sorted(games, key=lambda game:(game['startsAt'] or 'Z', game['id']))


def normalize_roster(rows):
    roster, seen = [], set()
    for row in rows:
        # Supplemental records include players outside the team's main roster.
        # An omitted flag on older NBA responses is treated as the main roster.
        if row.get('SUPPLEMENTAL_STATUS') in (1, '1'):
            continue
        player_id = str(row.get('PLAYER_ID') or '')
        name = str(row.get('PLAYER') or '').strip()
        if not player_id.isdigit() or not name or player_id in seen:
            continue
        roster.append({'id':player_id, 'name':name, 'position':row.get('POSITION') or '', 'jersey':str(row.get('NUM') or '')})
        seen.add(player_id)
    return sorted(roster, key=lambda player:player['name'].casefold())
