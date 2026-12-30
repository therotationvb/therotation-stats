# The Rotation stats data

Data files for the Stats page on [therotationvb.com](https://www.therotationvb.com/stats).

- `leaders.json`: NCAA Division I women's volleyball stat leaders (kills, assists, digs, blocks, aces), per set and totals.
- `rankings.json`: College Power Rankings, the Rotation Rating, for every NCAA Division I team (rank, rating, record, sets, move, strength of schedule, best win). See `scripts/build_rankings.py` for how the rating works.
- `pro_leaders.json`: LOVB Pro stat leaders (kills, assists, digs, blocks, aces), per set and totals, regular season only, from LOVB's published box scores. Same layout as `leaders.json`; the Stats page's **Pro** tab reads it. See "LOVB Pro" below.
- `pro_leaders_2026.json`: the finished 2026 LOVB Pro season's leaders, built once from `pro_scores_2026.json` (`python3 scripts/build_pro_leaders.py --from-scores pro_scores_2026.json --out pro_leaders_2026.json`). Regular season, plus a `withPlayoffs` copy that adds the 6 postseason matches. The Stats page shows it until the 2027 season has 6 matches.
- `home-scores.html`: the homepage scores box (NCAA and LOVB Pro tabs). It's the beehiiv home page's top HTML embed, pasted in whole; edit it here and paste it again. It opens on the NCAA tab (`DEFAULT_TAB`) whenever the NCAA has matches to show.
- `lovb_home.json`: the LOVB Pro schedule for the homepage scores box (LOVB Pro tab), entered by hand from LOVB's published schedule. Each final goes under `result` (`{"home_sets":3,"away_sets":1,"sets":[[25,20],...]}`, home score first): the "Update LOVB" workflow fills it from LOVB's box score once the match is over, and a final can still be entered by hand sooner. The workflow fills only matches with no result, so a hand-entered final is never overwritten. The Pro scores page (`pro-scores.html`) also shows these finals until the box score is in. During a match the box shows LIVE and links to the broadcast listed under `watch`.
- `mlv_tv.json`: the TV channel of every MLV match, from MLV's 2027 broadcast list, for the Where to watch page (`/where-to-watch`). Each entry is the Eastern date (MMDD) and the start of the home team's name; to change a channel, move the entry to another line, and make the same change in the MLV page's own list. The page takes dates, times and finals from `lovb_home.json` and `mlv_schedule.json`, and LOVB channels from `watch` in `lovb_home.json`.
- `cal/*.ics`: the team calendars fans subscribe to from the Team Calendar page (`/calendar`), one per LOVB and MLV team and one per league. `scripts/build_calendars.py` makes them from `lovb_home.json`, `mlv_schedule.json` and `mlv_tv.json`; the **Update calendars** workflow reruns it when one of those changes. Never rename or delete a file here: its address is saved in fans' calendars.
- `team_usa.json`: every date, name, price, link and text on the US team page (`/us-team`): 2027 schedule, World Cup pools, how to watch, tickets, roster and coaches. Kept by hand; no job writes it. Change the entry and `updated`, and the page shows it without a publish. To give a finished event its result, add `result` to it. Players with a page on `/players` carry the last part of its address.
- `lovb_players.json`: the LOVB player list and player pages (`/players`). `scripts/build_player_pages.py` makes it from the box scores, the leader lists and `lovb_player_facts.json`, and "Update LOVB" reruns it after each new final. A player gets a page only once their name is under `cleared` in the facts file.
- `lovb_teams.json`: the hand-kept lines on the LOVB team pages (`/teams`): coach, photo, signings and departures, last season's record and sources. Everything else there comes from `lovb_home.json`, `lovb_players.json`, `lovb_player_facts.json` and `story_links.json`. No job writes it. Change the line and `checked`, and the page shows it without a publish. Its `_how` line explains each field.
- `lovb_player_facts.json`: colleges, positions, name changes, 2027 roster spots, and our stories and videos for the player pages, kept by hand, each with its source.
- `story_links.json`: the video and match each story links to, in the row under the story on the website. One line per story, keyed by the last part of its address; a story with no line shows the general links. LOVB match ids come from `pro_scores.json` (the link opens `/pro-scores#m=ID`), college ids from `bracket.json` (`/bracket#g=ID`). Add a line when a story goes up, and its video when that comes out.
- `bracket.json`: the NCAA tournament bracket with results, set-by-set scores, box-score stats and Rotation Rating win chances (`scripts/build_bracket.py`). The **Update bracket** workflow refreshes it every 2 minutes while matches are live during the tournament (Dec. 3-21), and the daily run refreshes the win chances with the new ratings.

## How it updates

The **Update stats** workflow (`.github/workflows/update-stats.yml`) runs every day at 5:30 AM Eastern on GitHub's servers. It downloads the NCAA box scores through yesterday with `scripts/collect_ncaa_stats.py`, rebuilds the leaders with `scripts/build_leaders.py` and the rankings with `scripts/build_rankings.py`, and commits the new `leaders.json` and `rankings.json`. The Stats page shows the new numbers a few minutes later.

To update right away, open the repo's **Actions** tab, pick **Update stats**, and click **Run workflow**. To stop the daily runs after the season, open the workflow and choose **Disable workflow**.

## LOVB Pro

LOVB's stats are recorded by VolleyStation and published on lovb.com. The "Update LOVB" workflow (`.github/workflows/update-lovb.yml`, hourly) reads those published box scores after each match is over. The Rotation decided on Dec. 20, 2026 to read them this way. (Before that the data came from volleydata; see below.)

- `scripts/collect_lovb_stats.py` goes to lovb.com only when a match on `lovb_home.json`'s schedule started at least 3 hours ago (matches are over by then) and isn't saved yet. It then reads the schedule page and that match's page, a second apart, with a user agent that names the Rotation. It saves the parsed box score in `cache/lovb/<season>/<match>.json`, which is committed, so no match is read twice. A match still unfinished 3 days after its start stops being checked. Runs with nothing due don't contact lovb.com at all. It writes `data/lovb/<season>/player_stats.csv`, `matches.csv` and `set_scores.csv`.
- `scripts/build_pro_leaders.py` turns those into `pro_leaders.json`, and `scripts/build_pro_scores.py` into `pro_scores.json` (the Pro scores page).
- `scripts/fill_lovb_home.py` copies new finals from `pro_scores.json` into `lovb_home.json` for the homepage.
- It publishes only when a match was added or changed, so finals and box scores usually appear 3 to 4 hours after the start.
- To pick up a match that isn't on `lovb_home.json`, or one older than 3 days, run `python3 scripts/collect_lovb_stats.py --all` once and commit `cache/`.
- `scripts/collect_volleydata.py` (the [volleydata](https://github.com/awosoga/volleydata) project's files, the data behind [pyvolleydata](https://pypi.org/project/pyvolleydata/)) was the source until Dec. 20, 2026. It's kept as a fallback and writes the same files. On the same matches its numbers matched LOVB's except a few bench players (for example 1 kill LOVB doesn't list) and name spellings.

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
python3 scripts/collect_lovb_stats.py --season 2027
python3 scripts/build_pro_leaders.py --season 2027
python3 scripts/build_pro_scores.py --season 2027
python3 scripts/fill_lovb_home.py
cp site/pro_leaders.json site/pro_scores.json .
```

It needs `pip install requests` (plus `pyarrow` for the volleydata fallback and the tests).

For a new season, change `LOVB_SEASON` in `.github/workflows/update-lovb.yml` and add the season's last regular-season day to `REGULAR_SEASON_END`. Seasons are named for the year they end: the 2027 season starts in December 2026.
