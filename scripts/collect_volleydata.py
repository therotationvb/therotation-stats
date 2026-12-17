"""
Collect LOVB Pro player box scores from the volleydata project, the data
behind the pyvolleydata package (https://pypi.org/project/pyvolleydata/).

volleydata (github.com/awosoga/volleydata) publishes LOVB schedules, box
scores and set scores as Parquet files, one per league in each release
(schedule, player-boxscore, sets). Since Dec. 2026 these replace its older
lovb-* CSV releases, which stopped updating after the 2026 season. Reading them means this script never touches
lovb.com itself, whose terms of use forbid automated collection without
LOVB's permission. (scripts/collect_lovb_stats.py reads lovb.com directly;
it stays switched off until LOVB says yes.)

Usage:
    python3 scripts/collect_volleydata.py                  # 2027 season so far
    python3 scripts/collect_volleydata.py --season 2026    # a past season

Output (in ./data/lovb/<season>, the same files collect_lovb_stats.py writes,
so scripts/build_pro_leaders.py reads either):
    player_stats.csv   one row per player per match
    matches.csv        one row per match
    set_scores.csv     one row per set: the points each team scored

How volleydata differs from LOVB's own box scores (checked on the 2026 season):
- Its player rows are per set; this script adds them up per match.
- Its totals run slightly high: about 1 kill or 1 dig per team in roughly half
  the matches, so a few players are off by 1 or 2 over a season. Assists and
  aces matched LOVB's official team totals exactly.
- Names are as volleydata has them, which sometimes differ from what LOVB
  shows (married names, no accents).
- A player's sets count every set she appeared in, which can be more than
  LOVB's own count for substitutes.
- Golden sets are separate matches in its schedule (parent_match_id points
  at the match they decide). Their winner is added to the parent match's
  sets won; their player stats stay out, the same as LOVB's season totals.
- A match counts as played once its schedule row has sets won and it has
  box-score rows (volleydata lists lineups before a match is over).
"""
import argparse
import io
from collections import defaultdict
from datetime import date as Date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq
import requests

from collect_lovb_stats import FIELDS, MATCH_COLUMNS, PLAYER_COLUMNS, write_csv

BASE_URL = "https://github.com/awosoga/volleydata/releases/download"
FILES = {
    "schedule": "schedule/lovb_schedule.parquet",
    "players": "player-boxscore/lovb_player_boxscore.parquet",
    "sets": "sets/lovb_sets.parquet",
}
SET_COLUMNS = ["match", "set", "host_points", "guest_points"]
HEADERS = {"User-Agent": "the-rotation-stats"}
DATA_DIR = Path("data/lovb")
EASTERN = ZoneInfo("America/New_York")

# Each season runs from August to July and is named for the year it ends,
# as lovb.com names it (the 2027 season opens Dec. 16, 2026).
# REGULAR_SEASON_END: the last day of the regular season, Eastern time; later
# matches are postseason. volleydata labels matches only by week, so this
# comes from LOVB's published schedule. Update it if LOVB changes the schedule.
REGULAR_SEASON_END = {
    "2026": "2026-04-05",
    "2027": "2027-04-11",
}

# volleydata column -> our column (see FIELDS in collect_lovb_stats.py)
COLUMNS = {
    "kills": "attack_kills",
    "attackErrors": "attack_errors",
    "attackBlocked": None,  # not in volleydata
    "attackAttempts": "attack_attempts",
    "assists": "assists",
    "serviceAces": "serve_aces",
    "serviceErrors": "serve_errors",
    "serveAttempts": "serves",
    "digs": "successful_digs",
    "blocks": "block_points",
    "receptionAttempts": "receptions",
    "receptionErrors": "reception_errors",
    "points": "earned_points",
}
assert set(COLUMNS) == set(FIELDS)


def download(path):
    """One volleydata Parquet file -> list of row dicts."""
    r = requests.get(f"{BASE_URL}/{path}", headers=HEADERS, timeout=120)
    r.raise_for_status()
    return pq.read_table(io.BytesIO(r.content)).to_pylist()


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def team_name(name):
    """'LOVB Atlanta' -> 'Atlanta', the short name the site uses."""
    name = " ".join(name.split())
    return name[5:] if name.startswith("LOVB ") else name


def eastern_date(when):
    """A UTC time (datetime or ISO string) -> its Eastern date, YYYY-MM-DD."""
    t = when if isinstance(when, datetime) else datetime.fromisoformat(str(when).replace("Z", "+00:00"))
    return t.astimezone(EASTERN).strftime("%Y-%m-%d")


def season_of(date):
    """'2026-12-16' -> '2027': seasons run August to July."""
    y, m = int(date[:4]), int(date[5:7])
    return str(y + 1 if m >= 8 else y)


# Box-score columns that are blank in a set the player didn't play. volleydata
# lists every rostered player for every set; only sets with stats count.
PLAYED = ("serves", "attack_attempts", "receptions", "successful_digs", "block_touches", "assists")


def appeared(r):
    return any(r.get(c) not in (None, "") for c in PLAYED)


def week_of(date, first):
    """Week number, LOVB-style: weeks run Monday to Sunday, and week 1 holds
    the season's first match. (Matches every 2026 label and LOVB's 2027
    schedule.)"""
    d, f = Date.fromisoformat(date), Date.fromisoformat(first)
    return (d - (f - timedelta(days=f.weekday()))).days // 7 + 1


def is_true(v):
    return v is True or str(v).strip().lower() == "true"


def convert(schedule, players, season):
    """volleydata rows -> (matches, player rows) in our CSV format, for one season."""
    end = REGULAR_SEASON_END.get(season)
    if end is None:
        raise SystemExit(f"Add the {season} regular-season end date to REGULAR_SEASON_END.")

    by_match = defaultdict(list)
    for r in players:
        if appeared(r):
            by_match[str(r["match_id"])].append(r)

    # The season's first match (played or not), for week numbers.
    dates = [eastern_date(s["start_time_utc"]) for s in schedule if s.get("start_time_utc")]
    first = min((d for d in dates if season_of(d) == season), default=None)

    # Golden sets are their own schedule rows, pointing at the match they decide.
    golden = {}
    for s in schedule:
        parent = s.get("parent_match_id")
        if parent and str(parent) not in ("", "None", "nan"):
            golden[str(parent)] = s

    matches, out = [], []
    for s in schedule:
        mid = str(s["match_id"])
        if mid in {str(g["match_id"]) for g in golden.values()}:
            continue  # a golden set: counted with its parent match below
        rows = by_match.get(mid)
        hs, gs = int(num(s.get("home_team_set_wins"))), int(num(s.get("away_team_set_wins")))
        if not rows or hs + gs == 0:
            continue  # not played yet, or no result or box score yet
        when = s.get("start_time_utc") or rows[0].get("match_datetime")
        date = eastern_date(when)
        if season_of(date) != season:
            continue
        game_type = (s.get("game_type") or "").strip().lower()
        if game_type:
            stage = "regular" if game_type == "regular season" else "postseason"
        else:
            stage = "regular" if date <= end else "postseason"
        slug = f"vd-{mid}"
        host, guest = team_name(s["home_team"]), team_name(s["away_team"])
        golden_set = False
        g = golden.get(mid)
        if g:
            gh, ga = int(num(g.get("home_team_set_wins"))), int(num(g.get("away_team_set_wins")))
            if gh + ga == 1:
                golden_set = True
                # The golden set's home team may differ from the match's.
                winner = team_name(g["home_team"] if gh else g["away_team"])
                if winner == host:
                    hs += 1
                elif winner == guest:
                    gs += 1
                else:
                    golden_set = False
        sets = {r["set_number"] for r in rows}
        matches.append({
            "date": date, "match": slug, "stage": stage,
            "tag": s.get("phase") or (f"Week {week_of(date, first)}" if first else ""),
            "host": host, "guest": guest, "host_sets": hs, "guest_sets": gs,
            "sets_played": len(sets), "golden_set": golden_set,
        })

        # One row per player per set -> one row per player per match
        per_player = {}
        for r in rows:
            team = team_name(r["team_name"])
            name = " ".join(r["player_name"].split())
            p = per_player.setdefault((team, name), {
                "date": date, "match": slug, "stage": stage, "team": team, "team_slug": "",
                "opponent": guest if team == host else host,
                "athlete_id": f"{team}|{name.lower()}", "player": name,
                "position": "L" if is_true(r.get("is_libero")) else "",
                "sets": 0, **{col: 0 for col in FIELDS},
            })
            p["sets"] += 1
            for col, src in COLUMNS.items():
                if src:
                    p[col] += int(num(r.get(src)))
        out.extend(per_player.values())

    return matches, out


def set_scores(sets, match_ids):
    """volleydata sets rows (one per team per set) -> one row per set with
    both teams' points. Only matches in match_ids are included, and a set
    is kept only when both teams' points are there."""
    points = defaultdict(dict)
    for r in sets:
        mid = str(r.get("match_id"))
        if mid not in match_ids or r.get("points_scored") is None:
            continue
        side = r.get("team_involved")
        if side not in ("home", "away"):
            continue
        points[(mid, int(num(r["set_number"])))][side] = int(num(r["points_scored"]))
    out = []
    for (mid, set_no) in sorted(points):
        p = points[(mid, set_no)]
        if set_no < 1 or len(p) < 2 or p["home"] + p["away"] == 0:
            continue
        out.append({"match": f"vd-{mid}", "set": set_no,
                    "host_points": p["home"], "guest_points": p["away"]})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--season", default="2027")
    args = ap.parse_args()

    schedule = download(FILES["schedule"])
    players = download(FILES["players"])
    matches, rows = convert(schedule, players, args.season)

    out_dir = DATA_DIR / args.season
    out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(out_dir / "matches.csv", MATCH_COLUMNS, matches)
    write_csv(out_dir / "player_stats.csv", PLAYER_COLUMNS, rows)

    # Set scores for the scores page. A failed download only skips them.
    played = {m["match"][3:] for m in matches}
    try:
        sets = set_scores(download(FILES["sets"]), played) if played else []
    except requests.RequestException as e:
        print(f"No set scores for LOVB {args.season} ({e}); the scores page shows sets won only.")
        sets = []
    write_csv(out_dir / "set_scores.csv", SET_COLUMNS, sets)
    last = max((m["date"] for m in matches), default="none yet")
    print(f"volleydata, LOVB {args.season}: {len(matches)} matches (latest {last}), "
          f"{len(rows)} player rows, {len(sets)} set scores -> {out_dir}")


if __name__ == "__main__":
    main()
