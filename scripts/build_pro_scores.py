"""
Build site/pro_scores.json (LOVB Pro scores and box scores) from the files
collect_lovb_stats.py (or collect_volleydata.py) writes in data/lovb/<season>.

Usage:
    python3 scripts/build_pro_scores.py                  # 2027 season
    python3 scripts/build_pro_scores.py --season 2026

pro-scores.html reads the JSON: matches newest first, each with its set
scores and every player's line (kills, errors, attempts, hitting percentage,
assists, aces, digs, blocks).

Set scores come from set_scores.csv. If a match has none (the source hasn't
added them yet), the page shows the sets each team won and no set line.
LOVB's playoff matches can end in a golden set, which counts in the sets won
but isn't in volleydata's set scores; when the set scores leave one team a
set short, that team is marked as the golden-set winner. A match whose set
scores disagree with its sets won in any other way is shown without them.
"""
import argparse
import csv
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

DATA_DIR = Path("data/lovb")
SITE_DIR = Path("site")


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def read(path):
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def player_line(r):
    # Errors include blocked attacks (as the NCAA counts them), so the hitting
    # percentage matches LOVB's official "efficiency": (kills - errors - blocked) / attempts.
    k, ta = int(num(r["kills"])), int(num(r["attackAttempts"]))
    e = int(num(r["attackErrors"])) + int(num(r.get("attackBlocked")))
    return {
        "name": r["player"], "pos": r.get("position", ""), "sets": int(num(r["sets"])),
        "k": k, "e": e, "ta": ta, "pct": round((k - e) / ta, 3) if ta else None,
        "a": int(num(r["assists"])), "sa": int(num(r["serviceAces"])),
        "d": int(num(r["digs"])), "b": int(num(r["blocks"])),
    }


def team_totals(lines):
    t = {c: sum(p[c] for p in lines) for c in ("k", "e", "ta", "a", "sa", "d", "b")}
    t["pct"] = round((t["k"] - t["e"]) / t["ta"], 3) if t["ta"] else None
    return t


def build(season):
    folder = DATA_DIR / season
    matches = read(folder / "matches.csv")
    players = read(folder / "player_stats.csv")
    sets = defaultdict(dict)
    for s in read(folder / "set_scores.csv"):
        sets[s["match"]][int(num(s["set"]))] = [int(num(s["host_points"])), int(num(s["guest_points"]))]

    by_team = defaultdict(list)
    for r in players:
        by_team[(r["match"], r["team"])].append(player_line(r))

    out = []
    for m in matches:
        hs, gs = int(num(m["host_sets"])), int(num(m["guest_sets"]))
        line = [sets[m["match"]][n] for n in sorted(sets[m["match"]])]
        won = sum(h > g for h, g in line), sum(g > h for h, g in line)
        golden = None
        if line:
            extra = (hs - won[0], gs - won[1])
            if extra == (1, 0):
                golden = "host"
            elif extra == (0, 1):
                golden = "guest"
            elif extra != (0, 0):
                line = []  # disagrees with the official sets won: leave it out
        teams = {}
        for side in ("host", "guest"):
            lines = sorted(by_team[(m["match"], m[side])], key=lambda p: (-p["k"] - p["a"] - p["d"], p["name"]))
            lines = [p for p in lines if p["sets"]]
            teams[side] = {"name": m[side], "players": lines, "totals": team_totals(lines)}
        out.append({
            "date": m["date"], "match": m["match"], "stage": m["stage"], "tag": m["tag"],
            "host": m["host"], "guest": m["guest"], "host_sets": hs, "guest_sets": gs,
            "sets": line, "golden_set": golden, "teams": teams,
        })
    out.sort(key=lambda m: (m["date"], m["match"]), reverse=True)
    return {
        "season": season,
        "generated": datetime.now().strftime("%B %-d, %Y at %-I:%M %p ET"),
        "matches": out,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--season", default="2027")
    args = ap.parse_args()
    data = build(args.season)
    SITE_DIR.mkdir(exist_ok=True)
    with open(SITE_DIR / "pro_scores.json", "w") as f:
        json.dump(data, f, separators=(",", ":"))
    with_sets = sum(bool(m["sets"]) for m in data["matches"])
    print(f"LOVB {args.season}: {len(data['matches'])} matches, {with_sets} with set scores "
          f"-> {SITE_DIR / 'pro_scores.json'}")


if __name__ == "__main__":
    main()
