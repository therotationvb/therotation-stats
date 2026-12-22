"""MLV (Major League Volleyball) schedule and finals for the MLV scores page.

Reads the league's published schedule from mlvb.com (the same feed its own
schedule page uses) and writes one file per season in the layout of
lovb_home.json, so the MLV page works like the LOVB Pro page:

    mlv_schedule.json        current season (2027)
    mlv_schedule_2026.json   last season (written once with --season 2026)

Each match: id, start (UTC ISO), home, away, home_abbr, away_abbr, conference
(home team's), venue, result ({"home_sets": 3, "away_sets": 1}) once final,
and stats_url (the match's stats page on mlvb.com) once MLV posts it.
MLV's feed has sets won but no set-by-set scores or player stats; its box
scores sit in a VolleyStation widget that blocks automated reads, so the page
links to mlvb.com for them instead of copying them.

Polite by design: a run contacts mlvb.com only when the saved file is older
than 20 hours (to pick up schedule changes) or a match started at least
3 hours ago and has no final yet. Each run makes at most two requests, a
second apart, with a user agent that names the Rotation.

    python3 scripts/collect_mlv.py              # 2027, only if something is due
    python3 scripts/collect_mlv.py --force      # 2027, fetch now
    python3 scripts/collect_mlv.py --season 2026 --force
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

API = "https://mlvb.com/api/schedule-events/"
SITE = "https://mlvb.com"
HEADERS = {"User-Agent": "the-rotation-stats/1.0 (+https://www.therotationvb.com)"}

# mlvb.com season ids (from its schedule page's season picker).
SEASONS = {"2027": 102, "2026": 36}
OUT = {"2027": "mlv_schedule.json", "2026": "mlv_schedule_2026.json"}

EAST = {"Atlanta Vibe", "Columbus Fury", "DC Flight", "Grand Rapids Rise", "Indy Ignite", "Orlando Valkyries"}
WEST = {"Dallas Pulse", "Los Angeles Thunder", "Minnesota Forge", "NorCal Rumble", "Omaha Supernovas", "Vegas Thrill"}


def fetch(season_id, state):
    params = {
        "filter[event_state]": state,
        "filter[season_id]": season_id,
        "sort[0]": "start_datetime",
        "include[0]": "firstTeam",
        "include[1]": "secondTeam",
        "per_page": 200,
    }
    out, page = [], 1
    while True:
        params["page"] = page
        r = requests.get(API, params=params, headers=HEADERS, timeout=30)
        r.raise_for_status()
        d = r.json()
        out += d["data"]
        if page >= d["meta"]["last_page"]:
            return out
        page += 1
        time.sleep(1)


def team(ev, side):
    t = ev.get(side + "_team") or {}
    return (t.get("name") or ev.get(side + "_team_name") or "").strip(), t.get("abbreviation") or ""


def convert(ev, season):
    home, home_abbr = team(ev, "first")
    away, away_abbr = team(ev, "second")
    if ev.get("venue_type") == "away":  # first team listed as the visitor
        home, away, home_abbr, away_abbr = away, home, away_abbr, home_abbr
    title = (ev.get("title") or "").replace("*", "").strip()
    event, stage = None, "regular"
    if "All-Star" in title:
        event = "All-Star Match"
    elif "Championship" in title:
        event, stage = "MLV Championship", "postseason"
    elif title.startswith("No. ") or "semifinal" in title.lower() or "semi-final" in title.lower():
        event, stage = "Semifinal", "postseason"
    m = {
        "id": "mlv-%s" % ev["id"],
        "start": ev["start_datetime"].replace(".000000Z", "Z"),
        "time_tba": ev.get("tba") != "non_tba",
        "home": home or None,
        "away": away or None,
        "home_abbr": home_abbr,
        "away_abbr": away_abbr,
        "event": event,
        "stage": stage,
        "neutral": " at " not in title,
        "venue": ev.get("location") or None,
    }
    if season >= "2027":  # MLV split into conferences for 2027
        m["conference"] = "East" if home in EAST else "West" if home in WEST else None
    hs, as_ = ev.get("first_team_score"), ev.get("second_team_score")
    if ev.get("venue_type") == "away":
        hs, as_ = as_, hs
    if ev.get("status") == "completed" and hs is not None and as_ is not None:
        m["result"] = {"home_sets": int(hs), "away_sets": int(as_)}
    elif ev.get("status") == "completed" and ev.get("result_text"):
        # Some finals carry only "Winner, 2-1" (e.g. the All-Star Match).
        win, _, score = ev["result_text"].rpartition(", ")
        try:
            hi, lo = sorted((int(x) for x in score.split("-")), reverse=True)
            if win.strip() == home:
                m["result"] = {"home_sets": hi, "away_sets": lo}
            elif win.strip() == away:
                m["result"] = {"home_sets": lo, "away_sets": hi}
        except ValueError:
            pass
    elif ev.get("status") in ("postponed", "canceled", "cancelled"):
        m["status"] = "postponed" if ev["status"] == "postponed" else "canceled"
    if ev.get("score_permalink"):
        m["stats_url"] = SITE + ev["score_permalink"]
    return m


def due(path, now):
    if not os.path.exists(path):
        return True
    data = json.load(open(path))
    # Refresh once a day for schedule changes (time changes, postponements).
    # Uses the file's "checked" time, since a fresh CI checkout resets file dates.
    checked = data.get("checked")
    if not checked or now - datetime.fromisoformat(checked) > timedelta(hours=20):
        return True
    for m in data.get("matches", []):
        start = datetime.fromisoformat(m["start"].replace("Z", "+00:00"))
        if "result" not in m and timedelta(hours=3) <= now - start <= timedelta(days=3):
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", default=os.environ.get("MLV_SEASON", "2027"), choices=sorted(SEASONS))
    ap.add_argument("--force", action="store_true", help="fetch even if nothing is due")
    ap.add_argument("--out", help="output path (default: mlv_schedule.json / mlv_schedule_<season>.json)")
    a = ap.parse_args()
    path = a.out or OUT[a.season]
    now = datetime.now(timezone.utc)
    if not a.force and not due(path, now):
        print("MLV %s: nothing due; mlvb.com not contacted." % a.season)
        return 0
    sid = SEASONS[a.season]
    events = fetch(sid, "past")
    time.sleep(1)
    events += fetch(sid, "upcoming")
    seen, matches = set(), []
    for ev in sorted(events, key=lambda e: e["start_datetime"]):
        if ev["id"] in seen:
            continue
        seen.add(ev["id"])
        matches.append(convert(ev, a.season))
    if not matches:
        print("MLV %s: the feed returned no matches; keeping the saved file." % a.season, file=sys.stderr)
        return 1
    data = {
        "season": a.season,
        "source": "Major League Volleyball (mlvb.com)",
        "updated": now.astimezone(timezone(timedelta(hours=-5))).strftime("%Y-%m-%d"),
        "matches": matches,
    }
    old = json.load(open(path)) if os.path.exists(path) else None
    data["checked"] = now.replace(microsecond=0).isoformat()
    if old and old.get("matches") == matches:
        # Nothing changed: only move "checked" forward if it is a day old, so
        # the data repo gets at most one no-change commit a day.
        if old.get("checked") and now - datetime.fromisoformat(old["checked"]) < timedelta(hours=20):
            print("MLV %s: %d matches, no change." % (a.season, len(matches)))
            return 0
        data["updated"] = old.get("updated", data["updated"])
    with open(path, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    finals = sum(1 for m in matches if "result" in m)
    print("MLV %s: wrote %s (%d matches, %d finals)." % (a.season, path, len(matches), finals))
    return 0


if __name__ == "__main__":
    sys.exit(main())
