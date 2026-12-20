"""
Fill LOVB finals into lovb_home.json (the homepage scores box) from
site/pro_scores.json, which build_pro_scores.py makes from the collected box scores.

Only matches with no result yet are filled, so a final entered by hand is
never overwritten. A match is matched on its home and away teams and its
Eastern date (a day either way, for late starts).

Usage:
    python3 scripts/fill_lovb_home.py            # after build_pro_scores.py
    python3 scripts/fill_lovb_home.py --dry-run  # show what would change
"""
import argparse
import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HOME_FILE = Path("lovb_home.json")
SCORES_FILE = Path("site/pro_scores.json")
EASTERN = ZoneInfo("America/New_York")


def eastern_date(iso):
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return t.astimezone(EASTERN).date()


def result_of(m):
    """A pro_scores match -> a lovb_home result (home team first)."""
    r = {"home_sets": m["host_sets"], "away_sets": m["guest_sets"], "sets": m["sets"]}
    if m.get("golden_set") in ("host", "guest"):
        r["golden_set"] = "home" if m["golden_set"] == "host" else "away"
    return r


def fill(home, scores):
    """Adds results to home's matches in place; returns the filled matches."""
    finals = scores.get("matches", [])
    filled = []
    for x in home.get("matches", []):
        if x.get("result"):
            continue
        day = eastern_date(x["start"])
        for m in finals:
            if (m["host"], m["guest"]) == (x["home"], x["away"]) and \
                    abs((date.fromisoformat(m["date"]) - day).days) <= 1:
                x["result"] = result_of(m)
                filled.append(x)
                break
    return filled


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    home = json.loads(HOME_FILE.read_text())
    scores = json.loads(SCORES_FILE.read_text()) if SCORES_FILE.exists() else {}
    filled = fill(home, scores)
    for x in filled:
        r = x["result"]
        print(f"  {x['start'][:10]} {x['home']} {r['home_sets']}-{r['away_sets']} {x['away']}")
    if filled and not args.dry_run:
        home["updated"] = datetime.now(EASTERN).strftime("%Y-%m-%d")
        HOME_FILE.write_text(json.dumps(home, indent=1, ensure_ascii=False) + "\n")
    print(f"LOVB homepage: {len(filled)} new final(s)" + (" (dry run)" if args.dry_run else ""))


if __name__ == "__main__":
    main()
