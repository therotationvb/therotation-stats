# The Rotation stats data

Data files for the Stats page on [therotationvb.com](https://www.therotationvb.com/stats).

- `leaders.json`: NCAA Division I women's volleyball stat leaders (kills, assists, digs, blocks, aces), per set and totals.
- `rankings.json`: College Power Rankings, the Rotation Rating, for every NCAA Division I team (rank, rating, record, sets, move, strength of schedule, best win). See `scripts/build_rankings.py` for how the rating works.
- `pro_leaders.json`: LOVB Pro stat leaders (kills, assists, digs, blocks, aces), per set and totals, regular season only, from volleydata's LOVB box scores. Same layout as `leaders.json`; the Stats page's **Pro** tab reads it. See "LOVB Pro" below.
- `pro_leaders_2026.json`: the finished 2026 LOVB Pro season's leaders, built once from `pro_scores_2026.json` (`python3 scripts/build_pro_leaders.py --from-scores pro_scores_2026.json --out pro_leaders_2026.json`). Regular season, plus a `withPlayoffs` copy that adds the 6 postseason matches. The Stats page shows it until the 2027 season has 6 matches.
- `home-scores.html`: the homepage scores box (NCAA and LOVB Pro tabs). It's the beehiiv home page's top HTML embed, pasted in whole; edit it here and paste it again. It opens on the NCAA tab (`DEFAULT_TAB`) whenever the NCAA has matches to show.
- `lovb_home.json`: the LOVB Pro schedule for the homepage scores box (LOVB Pro tab), entered by hand from LOVB's published schedule. Each final goes under `result` (`{"home_sets":3,"away_sets":1,"sets":[[25,20],...]}`, home score first): the "Update LOVB" workflow fills it from volleydata once volleydata has the match, and a final can still be entered by hand sooner. The workflow fills only matches with no result, so a hand-entered final is never overwritten. Nothing fills it by reading lovb.com. The Pro scores page (`pro-scores.html`) also shows these finals, until volleydata publishes the same match with its box score. During a match the box shows LIVE and links to the broadcast listed under `watch`.
- `bracket.json`: the NCAA tournament bracket with results, set-by-set scores, box-score stats and Rotation Rating win chances (`scripts/build_bracket.py`). The **Update bracket** workflow refreshes it every 2 minutes while matches are live during the tournament (Dec. 3-21), and the daily run refreshes the win chances with the new ratings.

## How it updates

The **Update stats** workflow (`.github/workflows/update-stats.yml`) runs every day at 5:30 AM Eastern on GitHub's servers. It downloads the NCAA box scores through yesterday with `scripts/collect_ncaa_stats.py`, rebuilds the leaders with `scripts/build_leaders.py` and the rankings with `scripts/build_rankings.py`, and commits the new `leaders.json` and `rankings.json`. The Stats page shows the new numbers a few minutes later.

To update right away, open the repo's **Actions** tab, pick **Update stats**, and click **Run workflow**. To stop the daily runs after the season, open the workflow and choose **Disable workflow**.

## LOVB Pro

LOVB's stats are recorded by VolleyStation and published on lovb.com. lovb.com's terms of use forbid automated collection without LOVB's permission, so nothing here reads lovb.com. The "Update LOVB" workflow (`.github/workflows/update-lovb.yml`, every 3 hours) takes LOVB box scores from the [volleydata](https://github.com/awosoga/volleydata) project instead, the data behind the [pyvolleydata](https://pypi.org/project/pyvolleydata/) package.

- `scripts/collect_volleydata.py` downloads volleydata's LOVB files (Parquet, from its `schedule`, `player-boxscore` and `sets` releases; its older `lovb-*` CSV releases stopped updating after the 2026 season) and writes `data/lovb/<season>/player_stats.csv`, `matches.csv` and `set_scores.csv`. A match counts once volleydata has its sets won and box score.
- `scripts/build_pro_leaders.py` turns those into `pro_leaders.json`, and `scripts/build_pro_scores.py` into `pro_scores.json` (the Pro scores page).
- `scripts/fill_lovb_home.py` copies new finals from `pro_scores.json` into `lovb_home.json` for the homepage.
- It publishes only when a match was added or changed. volleydata refreshes on its own schedule (about once a day so far), so finals usually appear within a day.
- `scripts/collect_lovb_stats.py` reads lovb.com directly. It isn't run; it's kept for when LOVB gives permission. Its numbers matched LOVB's official 2026 team totals exactly.

How the leaders are counted:

- **Regular season only.** Matches after the regular season's last day (`REGULAR_SEASON_END` in `scripts/collect_volleydata.py`, from LOVB's published schedule) count as postseason and are left off, as in LOVB's own season totals. For the 2027 season that's April 11, 2027; update it if LOVB changes the schedule.
- **Golden sets don't count** toward player stats, the same as LOVB's season totals. volleydata lists a golden set as its own match; its winner is added to the deciding match's sets won.
- **Blocks** are block points. LOVB doesn't split solo and assisted blocks the way the NCAA does.

How volleydata compares with LOVB's own box scores, checked on the 2026 season:

- Assists and aces match LOVB's official team totals exactly. Kills and digs run slightly high, by 1 to 5 per team over the season (about 1 per team in roughly half the matches), and blocks by at most 1. In the top 10 for totals, at most one player per stat is off, by 1.
- Sets played count the sets a player has stats in. volleydata lists every rostered player for every set, with blank stats when she didn't play, and those sets aren't counted. (Its older files counted more sets for some substitutes.)
- Names are as volleydata has them, which sometimes differ from what LOVB shows (for example a married name, or no accent).

To run it by hand:

```
python3 scripts/collect_volleydata.py --season 2027
python3 scripts/build_pro_leaders.py --season 2027
python3 scripts/build_pro_scores.py --season 2027
python3 scripts/fill_lovb_home.py
cp site/pro_leaders.json site/pro_scores.json .
```

It needs `pip install requests pyarrow`.

For a new season, change `LOVB_SEASON` in `.github/workflows/update-lovb.yml` and add the season's last regular-season day to `REGULAR_SEASON_END`. Seasons are named for the year they end: the 2027 season starts in December 2026.
