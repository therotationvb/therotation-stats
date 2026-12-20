"""
Collect LOVB Pro player box scores from lovb.com.

LOVB's stats are recorded by VolleyStation and built into lovb.com's own pages:
the season schedule page lists every match, and each finished match's page
carries a player-by-player box score. This script reads those pages and writes
one row per player per match.

The "Update LOVB" workflow runs it once an hour, but it only goes to lovb.com
when a match on lovb_home.json's schedule started at least 3 hours ago (LOVB
matches, golden sets included, are over well before then) and isn't saved yet.
Then it reads the schedule page and that match's page (one request each, a
second apart). A saved match is never downloaded again, and a match still
unfinished 3 days after its start stops being checked. So lovb.com sees a
couple of requests per match, after it's over.

Usage:
    python3 scripts/collect_lovb_stats.py                 # 2027 season so far
    python3 scripts/collect_lovb_stats.py --season 2026   # a past season
    python3 scripts/collect_lovb_stats.py --all           # ignore lovb_home.json; check every started match

Output:
    cache/lovb/<season>/<match>.json  the parsed box score of each finished match
                                      (kept in the repo, so it is read only once)
    data/lovb/<season>/player_stats.csv  one row per player per match
    data/lovb/<season>/matches.csv       one row per finished match
    data/lovb/<season>/set_scores.csv    one row per set: the points each team scored

Only the main match counts. LOVB decides some matches with a golden set (a
single set to 15 played after the match is tied); its stats are listed
separately on lovb.com and are left out here, the way LOVB's own season
totals leave them out. Each row is marked regular or postseason.
"""
import argparse
import csv
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

BASE_URL = "https://www.lovb.com"
HEADERS = {"User-Agent": "the-rotation-stats/1.0 (+https://www.therotationvb.com)"}
REQUEST_GAP = 1.0  # seconds between page downloads; be gentle with lovb.com

DATA_DIR = Path("data/lovb")
CACHE_DIR = Path("cache/lovb")
HOME_FILE = Path("lovb_home.json")
AFTER_START = timedelta(hours=3)   # first check this long after the start, when the match is over
GIVE_UP = timedelta(days=3)        # stop checking an unfinished match after this
SET_COLUMNS = ["match", "set", "host_points", "guest_points"]

# CSV column -> field in LOVB's box score row
FIELDS = {
    "kills": "attack_kills",
    "attackErrors": "attack_e",
    "attackBlocked": "attack_b",
    "attackAttempts": "attack_att",
    "assists": "setting_assist",
    "serviceAces": "serving_ace",
    "serviceErrors": "serving_e",
    "serveAttempts": "serving_att",
    "digs": "defense_digs",
    "blocks": "block_blks",
    "receptionAttempts": "reception_att",
    "receptionErrors": "reception_error",
    "points": "points",
}
PLAYER_COLUMNS = ["date", "match", "stage", "team", "team_slug", "opponent", "athlete_id", "player",
                  "position", "sets", *FIELDS]
MATCH_COLUMNS = ["date", "match", "stage", "tag", "host", "guest", "host_sets", "guest_sets", "sets_played",
                 "golden_set"]

POSITIONS = {
    "Outside Hitter": "OH", "Opposite Hitter": "OPP", "Opposite": "OPP",
    "Middle Blocker": "MB", "Setter": "S", "Libero": "L", "Defensive Specialist": "DS",
}

_last_request = 0.0


# ---------- reading lovb.com pages ----------

def fetch(path):
    """Download a lovb.com page. Returns its HTML, or None if the page doesn't exist."""
    global _last_request
    wait = REQUEST_GAP - (time.time() - _last_request)
    if wait > 0:
        time.sleep(wait)
    for attempt in range(4):
        try:
            r = requests.get(BASE_URL + path, headers=HEADERS, timeout=30)
            _last_request = time.time()
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.text
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt * 2)


def page_data(html):
    """The page's data stream (Next.js) as one string, with JSON escapes undone."""
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', html)
    return "".join(json.loads('"' + c + '"') for c in chunks)


_decoder = json.JSONDecoder()


def value_after(data, key, start=0):
    """Decode the JSON value that follows the first "key": at or after start."""
    i = data.find('"' + key + '":', start)
    if i < 0:
        return None
    j = i + len(key) + 3
    while data[j].isspace():
        j += 1
    return _decoder.raw_decode(data, j)[0]


def schedule(season):
    """Every match on the season's schedule page, sorted by start time."""
    html = fetch(f"/{season}/schedule")
    if html is None:
        raise SystemExit(f"No schedule page for the {season} season on lovb.com.")
    data = page_data(html)
    games = {}
    for m in re.finditer(r'\{"id":"[^"]+",(?:"game_id":[^,]+,)?"gameSlug"', data):
        g = _decoder.raw_decode(data, m.start())[0]
        games[g["gameSlug"]] = g  # the same match can appear in more than one list
    return sorted(games.values(), key=lambda g: g["startDate"])


def resolve(value, box):
    """Follow a "$..:boxScore:mainMatch:1:athlete:pro_team" reference inside the box score.

    The page sends an object once and points back to it the next time it appears."""
    if not (isinstance(value, str) and value.startswith("$") and ":boxScore:" in value):
        return value
    node = box
    for part in value.split(":boxScore:", 1)[1].split(":"):
        node = node[int(part)] if isinstance(node, list) else node[part]
    return node


def parse_match(html, slug, game):
    """The box score of a finished match, or None if it hasn't finished."""
    data = page_data(html)
    if value_after(data, "hasEnded") is not True:
        return None
    box = value_after(data, "boxScore")
    people = value_after(data, "boxScoreAthleteDisplayByAthleteId") or {}
    raw_stats = value_after(data, "gameStats") or {}
    stats = {k: v if isinstance(v, (int, float)) else 0 for k, v in raw_stats.items()}
    if not box or not box.get("mainMatch"):
        return None

    host, guest = game["host"], game["guest"]
    teams = {host["slug"]: host["name"], guest["slug"]: guest["name"]}
    played = [n for n in range(1, 6)
              if (stats.get(f"set{n}_host") or 0) + (stats.get(f"set{n}_guest") or 0) > 0]
    match = {
        "date": local_date(game["startDate"]), "match": slug,
        "stage": stage(game), "tag": game.get("tag") or "",
        "host": host["name"], "guest": guest["name"],
        "host_sets": sum((stats.get(f"set{n}_host") or 0) > (stats.get(f"set{n}_guest") or 0) for n in played),
        "guest_sets": sum((stats.get(f"set{n}_guest") or 0) > (stats.get(f"set{n}_host") or 0) for n in played),
        "sets_played": len(played),
        "golden_set": bool((stats.get("golden_set_host") or 0) + (stats.get("golden_set_guest") or 0)),
    }

    players = []
    for row in box["mainMatch"]:
        athlete = resolve(row["athlete"], box)
        opponent = resolve(row["opponent"], box)
        opp_slug = opponent["slug"] if isinstance(opponent, dict) else None
        # The player's team is whichever of the two teams she isn't facing.
        team_slug = next((s for s in teams if s != opp_slug), None)
        if team_slug is None or not num(row.get("sets_played")):
            continue  # on the roster but didn't play
        who = people.get(str(athlete["id"]), {})
        players.append({
            "date": match["date"], "match": slug, "stage": match["stage"],
            "team": teams[team_slug], "team_slug": team_slug, "opponent": teams.get(opp_slug, ""),
            "athlete_id": athlete["id"],
            "player": " ".join((who.get("fullName") or athlete["slug"].replace("-", " ").title()).split()),
            "position": POSITIONS.get(who.get("position", ""), who.get("position", "")),
            "sets": num(row["sets_played"]),
            **{col: num(row.get(field)) for col, field in FIELDS.items()},
        })
    sets = [[num(stats.get(f"set{n}_host")), num(stats.get(f"set{n}_guest"))] for n in played]
    return {"match": match, "players": players, "sets": sets}


def stage(game):
    """'postseason' for playoff and championship matches, else 'regular'.

    LOVB's schedule tags them "LOVB Playoffs" and "LOVB Championship"; its season
    totals count the regular season only (the LOVB Classic counts as regular)."""
    tag = (game.get("tag") or "").lower()
    return "postseason" if "playoff" in tag or "championship" in tag else "regular"


def num(v):
    """A stat value; the page writes "$undefined" for a stat it doesn't have."""
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def local_date(iso):
    """Match date in Eastern time (LOVB lists start times in UTC)."""
    from zoneinfo import ZoneInfo
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return t.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")


# ---------- main ----------

def started_at(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def due(home, cache_dir, now):
    """lovb_home.json matches that are worth checking now: started at least
    AFTER_START ago, less than GIVE_UP ago, and not saved yet."""
    return [m["id"] for m in home.get("matches", [])
            if AFTER_START <= now - started_at(m["start"]) <= GIVE_UP
            and not (cache_dir / f"{m['id']}.json").exists()]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--season", default="2027", help="season year as lovb.com writes it (default 2027)")
    ap.add_argument("--all", action="store_true", help="check every started match, not just lovb_home.json's due ones")
    args = ap.parse_args()

    out_dir = DATA_DIR / args.season
    cache_dir = CACHE_DIR / args.season
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)

    check = None  # None: every started match
    if not args.all and HOME_FILE.exists():
        home = json.loads(HOME_FILE.read_text())
        if str(home.get("season")) == args.season:
            check = set(due(home, cache_dir, now))
            if not check:
                print("No LOVB match due for a check; lovb.com not contacted.")

    waiting = []
    if check is None or check:
        games = schedule(args.season)
        started = [g for g in games if now - started_at(g["startDate"]) >= AFTER_START]
        todo = [g for g in started if not (cache_dir / f"{g['gameSlug']}.json").exists()
                and (check is None or g["gameSlug"] in check)]
        print(f"{len(games)} matches on the {args.season} schedule; checking {len(todo)}")
        for g in todo:
            slug = g["gameSlug"]
            # The page is usually at gamePageSlug, but some listed slugs don't load
            # (a stray "-2"), so fall back to gameSlug.
            html = None
            for page in dict.fromkeys(filter(None, [g.get("gamePageSlug"), g["gameSlug"]])):
                html = fetch(f"/{args.season}/schedule/{page}")
                if html:
                    break
            result = parse_match(html, slug, g) if html else None
            if result is None:
                waiting.append(slug)
                continue
            (cache_dir / f"{slug}.json").write_text(json.dumps(result))
            print(f"  {slug}: {len(result['players'])} players")

    if waiting:
        print(f"No final box score yet for {len(waiting)}: {', '.join(waiting)}")

    matches, players, sets = [], [], []
    for path in sorted(cache_dir.glob("*.json")):
        result = json.loads(path.read_text())
        matches.append(result["match"])
        players.extend(result["players"])
        sets.extend({"match": result["match"]["match"], "set": n, "host_points": h, "guest_points": g}
                    for n, (h, g) in enumerate(result.get("sets", []), 1))
    write_csv(out_dir / "matches.csv", MATCH_COLUMNS, matches)
    write_csv(out_dir / "player_stats.csv", PLAYER_COLUMNS, players)
    write_csv(out_dir / "set_scores.csv", SET_COLUMNS, sets)
    print(f"{len(matches)} finished matches, {len(players)} player rows -> {out_dir}")


def write_csv(path, columns, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
