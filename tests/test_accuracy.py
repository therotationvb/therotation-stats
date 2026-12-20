"""Accuracy tests for the stat pages.

Each test pins down a rule that keeps a wrong name or number off the site.
The daily stats run runs these before it publishes anything; if one fails, nothing is published.

Run: python tests/test_accuracy.py   (pytest works too)
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from names import canonical_names, display_name, fix_caps, name_key  # noqa: E402


def row(player="Test Player", team_id="1", team_seo="test", game_id="g", date="2026-10-01",
        kills=0, errors=0, attempts=0, hit=0.0, digs=0, assists=0, aces=0,
        bs=0, ba=0, sets=4):
    return {"player": player, "team_id": team_id, "team": "Test", "team_seo": team_seo,
            "game_id": game_id, "date": date, "position": "OH",
            "kills": kills, "attackErrors": errors, "attackAttempts": attempts,
            "hittingPercentage": hit, "digs": digs, "assists": assists,
            "serviceAces": aces, "blockSolos": bs, "blockAssists": ba, "gamesPlayed": sets}


# ── Names ─────────────────────────────────────────────────────────────────────

def test_name_key_ignores_feed_capitals_and_hyphens():
    assert name_key("Claire Little chambers") == name_key("Claire Little Chambers")
    assert name_key("Trinity Shadd-ceres") == name_key("Trinity Shadd-Ceres")
    assert name_key("Leah Mcdonald") == name_key("Leah McDonald")
    assert name_key("Ava Smith") != name_key("Ava Smyth")


def test_garbled_accents_are_repaired():
    garbled = "Teodora Kri\u00e4\x8dkovi\u00e4\x87"
    assert name_key(garbled) == name_key("Teodora Kričković")
    assert fix_caps(garbled) == "Teodora Kričković"
    assert canonical_names([row(player=garbled)])[("1", name_key(garbled))] == "Teodora Kričković"
    assert name_key("José Núñez") == "josé núñez"  # real accents untouched


def test_canonical_spelling_prefers_capitals_then_frequency():
    rows = ([row(player="Leah McDonald")] * 5 + [row(player="Leah Mcdonald")] * 9
            + [row(player="Albertine van der Goot")] * 30 + [row(player="Albertine Van der goot")])
    canon = canonical_names(rows)
    assert canon[("1", name_key("leah mcdonald"))] == "Leah McDonald"
    assert canon[("1", name_key("albertine van der goot"))] == "Albertine van der Goot"


def test_fix_caps_for_names_never_seen_before():
    assert fix_caps("Trinity Shadd-ceres") == "Trinity Shadd-Ceres"
    assert fix_caps("Katherine St. john") == "Katherine St. John"
    assert fix_caps("Kelli jo Burgess") == "Kelli Jo Burgess"
    assert fix_caps("Albertine van der Goot") == "Albertine van der Goot"
    assert display_name("7", "Claire Little chambers",
                        {"7|claire little chambers": "Claire Little Chambers"}) == "Claire Little Chambers"


# ── LOVB Pro ──────────────────────────────────────────────────────────────────

import collect_lovb_stats as lovb  # noqa: E402
import build_pro_leaders  # noqa: E402

LOVB_GAME = {"gameSlug": "270101-atl-mad", "startDate": "2027-01-02T01:00:00.000Z",
             "tag": "Head-to-head",
             "host": {"name": "Madison", "slug": "lovb-madison-volleyball"},
             "guest": {"name": "Atlanta", "slug": "lovb-atlanta-volleyball"}}


def _lovb_row(rid, aid, slug, opp_slug, sets, kills, team_ref=None, opp_ref=None):
    team = team_ref or {"id": "1", "slug": "x", "name": "x"}
    opp = opp_ref or {"id": "2", "slug": opp_slug, "name": "x"}
    return {"id": rid, "athlete": {"id": aid, "slug": slug, "pro_team": team}, "opponent": opp,
            "sets_played": sets, "attack_kills": kills, "attack_e": 1, "attack_att": 10,
            "setting_assist": "$undefined", "serving_ace": 1, "defense_digs": 2, "block_blks": 1}


def _lovb_page(rows, ended=True, golden=0):
    """A minimal lovb.com match page: the data travels in self.__next_f.push chunks."""
    snap = {"hasEnded": ended,
            "gameStats": {"set1_host": 25, "set1_guest": 20, "set2_host": 25, "set2_guest": 23,
                          "set3_host": 20, "set3_guest": 25, "set4_host": 25, "set4_guest": 22,
                          "set5_host": "$undefined", "set5_guest": "$undefined",
                          "golden_set_host": golden, "golden_set_guest": 0},
            "boxScore": {"mainMatch": rows, "goldenSet": [_lovb_row("9", "7", "golden-only",
                                                                    "lovb-atlanta-volleyball", 1, 99)]},
            "boxScoreAthleteDisplayByAthleteId": {
                "7": {"fullName": "Kaisa  Alanko", "position": "Setter"},
                "8": {"fullName": "Ana Ruiz", "position": "Outside Hitter"}}}
    text = json.dumps(snap)
    half = len(text) // 2  # split mid-object, as the real pages do
    return "".join(f'<script>self.__next_f.push([1,{json.dumps(part)}])</script>'
                   for part in (text[:half], text[half:]))


def test_lovb_box_score_main_match_only_and_teams_from_opponent():
    rows = [_lovb_row("1", "7", "kaisa-alanko", "lovb-atlanta-volleyball", 4, 3),
            _lovb_row("2", "8", "ana-ruiz", "lovb-madison-volleyball", 4, 20),
            _lovb_row("3", "8", "bench", "lovb-madison-volleyball", 0, 0)]
    out = lovb.parse_match(_lovb_page(rows, golden=15), "270101-atl-mad", LOVB_GAME)
    players = {p["player"]: p for p in out["players"]}
    assert set(players) == {"Kaisa Alanko", "Ana Ruiz"}  # bench player and golden set left out
    assert players["Kaisa Alanko"]["team"] == "Madison" and players["Kaisa Alanko"]["position"] == "S"
    assert players["Ana Ruiz"]["team"] == "Atlanta" and players["Ana Ruiz"]["kills"] == 20
    assert players["Ana Ruiz"]["assists"] == 0  # "$undefined" reads as 0
    m = out["match"]
    assert (m["host_sets"], m["guest_sets"], m["sets_played"], m["golden_set"]) == (3, 1, 4, True)
    assert m["date"] == "2027-01-01" and m["stage"] == "regular"  # 8 PM Eastern, Jan. 1


def test_lovb_unfinished_match_is_skipped():
    rows = [_lovb_row("1", "7", "kaisa-alanko", "lovb-atlanta-volleyball", 2, 3)]
    assert lovb.parse_match(_lovb_page(rows, ended=False), "s", LOVB_GAME) is None


def test_lovb_repeated_objects_are_followed():
    ref = "$19:props:children:2:props:initialSnapshot:boxScore:mainMatch:0:opponent"
    rows = [_lovb_row("1", "7", "kaisa-alanko", "lovb-atlanta-volleyball", 4, 3),
            _lovb_row("2", "8", "ana-ruiz", None, 4, 5, opp_ref=ref)]
    out = lovb.parse_match(_lovb_page(rows), "s", LOVB_GAME)
    assert [p["team"] for p in out["players"]] == ["Madison", "Madison"]


def test_lovb_schedule_reads_games_with_a_game_id():
    game = {"id": "first-serve", "game_id": 157, "gameSlug": "261216-neb-atx",
            "host": {"name": "Austin", "slug": "a"}, "guest": {"name": "Nebraska", "slug": "n"},
            "startDate": "2026-12-17T01:00:00.000Z"}
    page = '<script>self.__next_f.push([1,' + json.dumps('{"games":[' + json.dumps(game, separators=(",", ":")) + ']}') + '])</script>'
    old = lovb.fetch
    lovb.fetch = lambda path: page
    try:
        assert [g["gameSlug"] for g in lovb.schedule("2027")] == ["261216-neb-atx"]
    finally:
        lovb.fetch = old


def test_lovb_checks_only_matches_due_after_they_end():
    from datetime import datetime, timezone
    now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    home = {"matches": [
        {"id": "ended", "start": "2026-12-20T02:00:00Z"},     # 10 hours ago: due
        {"id": "playing", "start": "2026-12-20T09:30:00Z"},   # 2.5 hours ago: may still be on
        {"id": "old", "start": "2026-12-10T01:00:00Z"},       # 10 days ago: given up
        {"id": "saved", "start": "2026-12-19T01:00:00Z"},     # already saved
        {"id": "future", "start": "2026-12-25T01:00:00Z"}]}
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "saved.json").write_text("{}")
        assert lovb.due(home, Path(tmp), now) == ["ended"]


def test_lovb_box_score_keeps_set_scores():
    rows = [_lovb_row("1", "7", "kaisa-alanko", "lovb-atlanta-volleyball", 4, 3)]
    out = lovb.parse_match(_lovb_page(rows), "s", LOVB_GAME)
    assert out["sets"] == [[25, 20], [25, 23], [20, 25], [25, 22]]


def test_lovb_playoffs_are_postseason():
    assert lovb.stage({"tag": "LOVB Playoffs"}) == "postseason"
    assert lovb.stage({"tag": "LOVB Championship"}) == "postseason"
    assert lovb.stage({"tag": "LOVB Classic"}) == "regular"
    assert lovb.stage({"tag": "Head-to-head"}) == "regular"


def test_pro_leaders_regular_season_and_qualifying():
    import csv
    with tempfile.TemporaryDirectory() as tmp:
        old = build_pro_leaders.DATA_DIR
        build_pro_leaders.DATA_DIR = Path(tmp)
        try:
            folder = Path(tmp) / "2027"
            folder.mkdir()
            ms = [{"date": "2027-01-0%d" % i, "match": "m%d" % i, "stage": st, "tag": "",
                   "host": "Madison", "guest": "Atlanta", "host_sets": 3, "guest_sets": 1,
                   "sets_played": 4, "golden_set": False}
                  for i, st in ((1, "regular"), (2, "regular"), (3, "postseason"))]
            def pr(match, stage, aid, name, sets, kills):
                return {"date": "", "match": match, "stage": stage, "team": "Madison",
                        "team_slug": "", "opponent": "Atlanta", "athlete_id": aid, "player": name,
                        "position": "OH", "sets": sets, **{c: 0 for c in lovb.FIELDS}, "kills": kills}
            ps = [pr("m1", "regular", 1, "Starter", 4, 20), pr("m2", "regular", 1, "Starter", 4, 20),
                  pr("m3", "postseason", 1, "Starter", 4, 50),
                  pr("m1", "regular", 2, "Sub", 2, 12)]  # 6 kills a set, but 2 of 8 sets
            for name, cols, rows in (("matches.csv", lovb.MATCH_COLUMNS, ms),
                                     ("player_stats.csv", lovb.PLAYER_COLUMNS, ps)):
                with open(folder / name, "w", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=cols)
                    w.writeheader()
                    w.writerows(rows)
            d = build_pro_leaders.build("2027")
        finally:
            build_pro_leaders.DATA_DIR = old
    kills = d["boards"]["kills"]
    assert d["matches"] == 2
    assert [(p["name"], p["v"]) for p in kills["total"]] == [("Starter", 40), ("Sub", 12)]
    assert [p["name"] for p in kills["perSet"]] == ["Starter"]


def test_pro_leaders_from_scores_regular_season_and_playoffs_apart():
    def pl(name, sets, k, pos=""):
        return {"name": name, "pos": pos, "sets": sets, "k": k, "e": 0, "ta": 0, "pct": None,
                "a": 0, "sa": 0, "d": 0, "b": 0}
    def match(day, stage, host_players):
        return {"date": "2026-01-0%d" % day, "match": "m%d" % day, "stage": stage, "tag": "",
                "host": "Madison", "guest": "Atlanta", "host_sets": 3, "guest_sets": 1, "sets": [],
                "golden_set": None,
                "teams": {"host": {"name": "Madison", "players": host_players},
                          "guest": {"name": "Atlanta", "players": [pl("Opp", 4, 0)]}}}
    scores = {"season": 2026, "matches": [
        match(1, "regular", [pl("Starter", 4, 20), pl("Sub", 2, 12), pl("Bench", 0, 0)]),
        match(2, "regular", [pl("Starter", 4, 20), pl("Libero", 4, 0, "L")]),
        match(3, "postseason", [pl("Starter", 4, 50)])]}
    d = build_pro_leaders.build_from_scores(scores)
    kills = d["boards"]["kills"]
    assert d["matches"] == 2 and d["withPlayoffs"]["matches"] == 3
    assert [(p["name"], p["v"], p["m"]) for p in kills["total"]] == [("Starter", 40, 2), ("Sub", 12, 1)]
    assert [p["name"] for p in kills["perSet"]] == ["Starter"]  # Sub: 2 of 8 sets
    assert d["withPlayoffs"]["boards"]["kills"]["total"][0]["v"] == 90
    assert "Bench" not in [p["name"] for b in d["boards"].values() for p in b["total"]]


def test_pro_leaders_2026_match_the_box_scores():
    root = Path(__file__).parent.parent
    scores = json.loads((root / "pro_scores_2026.json").read_text())
    published = json.loads((root / "pro_leaders_2026.json").read_text())

    def from_box(name, key, stages):
        return sum(p[key] for m in scores["matches"] if m["stage"] in stages
                   for side in ("host", "guest") for p in m["teams"][side]["players"]
                   if p["name"] == name)

    def board(d, stat, name):
        return next(p["v"] for p in d["boards"][stat]["total"] if p["name"] == name)

    assert published["matches"] == 60 and published["withPlayoffs"]["matches"] == 66
    # Spot checks, summed straight from the box scores.
    for stat, key, name in (("kills", "k", "Jordan Thompson"), ("assists", "a", "Lauren Carlini"),
                            ("digs", "d", "Manami Kojima"), ("aces", "sa", "Logan Eggleston")):
        assert board(published, stat, name) == from_box(name, key, {"regular"}), name
        assert board(published["withPlayoffs"], stat, name) == from_box(
            name, key, {"regular", "postseason"}), name
    assert board(published, "kills", "Jordan Thompson") == 423
    # The published file is what the script builds today.
    rebuilt = build_pro_leaders.build_from_scores(scores)
    assert rebuilt["boards"] == published["boards"]
    assert rebuilt["withPlayoffs"]["boards"] == published["withPlayoffs"]["boards"]



# ── LOVB Pro via volleydata (pyvolleydata's files) ─────────────────────────────

import collect_volleydata as vd  # noqa: E402


def _vd_row(match_id, when, team, name, set_no, kills=0, digs=0, libero=False):
    return {"match_id": match_id, "match_datetime": when, "team_name": team,
            "player_name": name, "set_number": str(set_no), "is_libero": str(libero),
            "attack_kills": str(float(kills)), "successful_digs": str(float(digs)),
            "assists": "", "serve_aces": "1.0", "block_points": "0.0"}


def test_volleydata_sets_add_up_per_match_and_season_by_date():
    schedule = [
        {"match_id": "1", "home_team": "Austin", "away_team": "Nebraska", "phase": "Week 1",
         "home_team_set_wins": "3", "away_team_set_wins": "1"},
        {"match_id": "2", "home_team": "Madison", "away_team": "Atlanta", "phase": "Week 17",
         "home_team_set_wins": "3", "away_team_set_wins": "0"},
        {"match_id": "3", "home_team": "Austin", "away_team": "Houston", "phase": "Week 3",
         "home_team_set_wins": "0", "away_team_set_wins": "0"},  # not played yet
        {"match_id": "4", "home_team": "Austin", "away_team": "Houston", "phase": "Week 18",
         "home_team_set_wins": "3", "away_team_set_wins": "2"},
        {"match_id": "0", "home_team": "Austin", "away_team": "Houston", "phase": "Week 9",
         "home_team_set_wins": "3", "away_team_set_wins": "2"},  # last season
    ]
    players = [
        # 8 PM Eastern Dec. 16, 2026 is 01:00 UTC Dec. 17: still Dec. 16, 2027 season
        _vd_row("1", "2026-12-17T01:00:00.000Z", "LOVB Austin", "Ana  Ruiz", 1, kills=5),
        _vd_row("1", "2026-12-17T01:00:00.000Z", "LOVB Austin", "Ana  Ruiz", 2, kills=7, digs=2),
        _vd_row("1", "2026-12-17T01:00:00.000Z", "LOVB Nebraska", "Lia Ko", 1, digs=4, libero=True),
        _vd_row("2", "2027-04-12T01:00:00.000Z", "LOVB Madison", "Mo Lee", 1, kills=3),  # Apr. 11 ET
        _vd_row("4", "2027-04-20T00:00:00.000Z", "LOVB Austin", "Ana  Ruiz", 1, kills=9),
        _vd_row("0", "2026-02-01T00:00:00.000Z", "LOVB Austin", "Ana  Ruiz", 1, kills=40),
    ]
    matches, rows = vd.convert(schedule, players, "2027")
    assert [(m["date"], m["stage"]) for m in matches] == [
        ("2026-12-16", "regular"), ("2027-04-11", "regular"), ("2027-04-19", "postseason")]
    ana = [r for r in rows if r["player"] == "Ana Ruiz"]
    assert [(r["team"], r["sets"], r["kills"], r["digs"]) for r in ana] == [
        ("Austin", 2, 12, 2), ("Austin", 1, 9, 0)]
    assert ana[0]["opponent"] == "Nebraska" and ana[0]["assists"] == 0
    lia = next(r for r in rows if r["player"] == "Lia Ko")
    assert lia["team"] == "Nebraska" and lia["position"] == "L"


def test_volleydata_needs_a_regular_season_end_date():
    try:
        vd.convert([], [], "2031")
    except SystemExit as e:
        assert "REGULAR_SEASON_END" in str(e)
    else:
        raise AssertionError("expected a clear error for an unknown season")


# ── LOVB Pro scores page ──────────────────────────────────────────────────────

import build_pro_scores  # noqa: E402


def test_set_scores_one_row_per_set_and_only_played_matches():
    st = lambda mid, n, side, pts: {"match_id": mid, "set_number": n, "team_involved": side, "points_scored": pts}
    sets = [st("1", 1, "home", 25), st("1", 1, "away", 20), st("1", 2, "home", 23), st("1", 2, "away", 25),
            st("2", 1, "home", 25), st("2", 1, "away", 10),      # not a played match this season
            st("1", 3, "home", None), st("1", 3, "away", None)]  # set not finished yet
    assert vd.set_scores(sets, {"1"}) == [
        {"match": "vd-1", "set": 1, "host_points": 25, "guest_points": 20},
        {"match": "vd-1", "set": 2, "host_points": 23, "guest_points": 25}]


def _pq_sched(mid, when, home, away, hs, as_, game_type="regular season", parent=None):
    from datetime import datetime, timezone
    return {"match_id": mid, "parent_match_id": parent, "start_time_utc": datetime.fromisoformat(when).replace(tzinfo=timezone.utc),
            "game_type": game_type, "home_team": home, "away_team": away,
            "home_team_set_wins": hs, "away_team_set_wins": as_, "status": "completed"}


def _pq_row(mid, team, name, set_no, kills=0, played=True, libero=False):
    stat = (lambda v: v) if played else (lambda v: None)
    return {"match_id": mid, "team_name": team, "player_name": name, "set_number": set_no, "is_libero": libero,
            "serves": stat(0), "attack_attempts": stat(kills), "receptions": stat(0), "successful_digs": stat(0),
            "block_touches": stat(0), "assists": stat(0), "attack_kills": stat(kills), "serve_aces": stat(0),
            "block_points": stat(0)}


def test_volleydata_parquet_rows_bench_golden_set_and_weeks():
    schedule = [
        _pq_sched("10", "2026-12-17T01:00:00", "Austin", "Nebraska", 3, 1),          # Wed Dec. 16 ET: week 1
        _pq_sched("11", "2026-12-21T00:00:00", "Atlanta", "Madison", 0, 0),          # listed "completed", no result yet
        _pq_sched("12", "2027-04-18T22:00:00", "Austin", "Houston", 2, 3, "semi-final"),
        _pq_sched("13", "2027-04-18T23:30:00", "Houston", "Austin", 0, 1, "golden set", parent="12"),
        _pq_sched("14", "2027-01-05T01:00:00", "Madison", "Miami", None, None),     # not played
    ]
    players = [
        _pq_row("10", "LOVB Austin", "Ana Ruiz", 1, kills=5), _pq_row("10", "LOVB Austin", "Ana Ruiz", 2, kills=7),
        _pq_row("10", "LOVB Austin", "Bench Sub", 1, played=False), _pq_row("10", "LOVB Austin", "Bench Sub", 2),
        _pq_row("10", "LOVB Nebraska", "Lia Ko", 1, libero=True),
        _pq_row("11", "LOVB Atlanta", "Starter", 1),                                  # lineup only
        _pq_row("12", "LOVB Austin", "Ana Ruiz", 1, kills=9),
        _pq_row("13", "LOVB Austin", "Ana Ruiz", 1, kills=4),                         # golden set: left out
    ]
    matches, rows = vd.convert(schedule, players, "2027")
    assert [(m["match"], m["date"], m["stage"], m["tag"]) for m in matches] == [
        ("vd-10", "2026-12-16", "regular", "Week 1"), ("vd-12", "2027-04-18", "postseason", "Week 18")]
    semi = matches[1]
    assert (semi["host_sets"], semi["guest_sets"], semi["golden_set"]) == (3, 3, True)  # Austin won the golden set
    ana = [(r["match"], r["sets"], r["kills"]) for r in rows if r["player"] == "Ana Ruiz"]
    assert ana == [("vd-10", 2, 12), ("vd-12", 1, 9)]
    assert next(r for r in rows if r["player"] == "Bench Sub")["sets"] == 1
    assert next(r for r in rows if r["player"] == "Lia Ko")["position"] == "L"


def _scores_build(match, sets, player=None):
    import csv
    with tempfile.TemporaryDirectory() as tmp:
        old = build_pro_scores.DATA_DIR
        build_pro_scores.DATA_DIR = Path(tmp)
        try:
            folder = Path(tmp) / "2027"
            folder.mkdir()
            m = {"date": "2027-01-01", "match": "m1", "stage": "regular", "tag": "Week 1",
                 "host": "Madison", "guest": "Atlanta", "sets_played": len(sets), "golden_set": False, **match}
            p = {"date": "", "match": "m1", "stage": "regular", "team": "Madison", "team_slug": "",
                 "opponent": "Atlanta", "athlete_id": "a", "player": "Ana Ruiz", "position": "", "sets": 3,
                 **{c: 0 for c in lovb.FIELDS}, "kills": 10, "attackErrors": 2, "attackAttempts": 32, **(player or {})}
            files = (("matches.csv", lovb.MATCH_COLUMNS, [m]), ("player_stats.csv", lovb.PLAYER_COLUMNS, [p]),
                     ("set_scores.csv", vd.SET_COLUMNS,
                      [{"match": "m1", "set": i + 1, "host_points": h, "guest_points": g} for i, (h, g) in enumerate(sets)]))
            for name, cols, rows in files:
                with open(folder / name, "w", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=cols)
                    w.writeheader()
                    w.writerows(rows)
            return build_pro_scores.build("2027")["matches"][0]
        finally:
            build_pro_scores.DATA_DIR = old


def test_scores_hitting_percentage_and_set_line():
    m = _scores_build({"host_sets": 3, "guest_sets": 0}, [(25, 20), (25, 22), (25, 18)])
    assert m["sets"] == [[25, 20], [25, 22], [25, 18]] and m["golden_set"] is None
    ana = m["teams"]["host"]["players"][0]
    assert (ana["k"], ana["e"], ana["ta"], ana["pct"]) == (10, 2, 32, 0.25)


def test_scores_blocked_attacks_count_as_errors_like_lovb():
    # Tessa Grubbs, Atlanta vs. SF, Dec. 19, 2026: 17 kills, 0 errors, 1 blocked, 34 attempts;
    # LOVB's box score shows .471.
    m = _scores_build({"host_sets": 3, "guest_sets": 0}, [(25, 17), (26, 24), (25, 22)],
                      {"kills": 17, "attackErrors": 0, "attackBlocked": 1, "attackAttempts": 34})
    ana = m["teams"]["host"]["players"][0]
    assert (ana["e"], ana["pct"]) == (1, 0.471)


def test_scores_golden_set_goes_to_the_team_a_set_short():
    m = _scores_build({"host_sets": 3, "guest_sets": 3}, [(25, 23), (19, 25), (25, 22), (29, 31), (15, 11)])
    assert m["golden_set"] == "guest" and len(m["sets"]) == 5


def test_scores_that_disagree_with_sets_won_are_left_out():
    m = _scores_build({"host_sets": 3, "guest_sets": 0}, [(20, 25), (25, 22), (25, 18)])
    assert m["sets"] == [] and m["golden_set"] is None



# ── LOVB homepage finals (lovb_home.json) ─────────────────────────────────────

import fill_lovb_home  # noqa: E402


def test_homepage_finals_fill_only_empty_matches_home_first():
    home = {"matches": [
        {"start": "2026-12-17T01:00:00Z", "home": "Austin", "away": "Nebraska", "result": None},
        {"start": "2026-12-20T20:00:00Z", "home": "Madison", "away": "Atlanta",
         "result": {"home_sets": 3, "away_sets": 0, "sets": [[25, 1], [25, 2], [25, 3]]}},  # entered by hand
        {"start": "2026-12-21T00:00:00Z", "home": "Houston", "away": "Miami", "result": None},
    ]}
    scores = {"matches": [
        {"date": "2026-12-16", "host": "Austin", "guest": "Nebraska", "host_sets": 3, "guest_sets": 4,
         "sets": [[25, 20], [20, 25]], "golden_set": "guest"},
        {"date": "2026-12-20", "host": "Madison", "guest": "Atlanta", "host_sets": 1, "guest_sets": 3,
         "sets": [], "golden_set": None},
        {"date": "2026-12-20", "host": "Miami", "guest": "Houston", "host_sets": 3, "guest_sets": 0,
         "sets": [], "golden_set": None},  # teams the other way round: not this match
    ]}
    filled = fill_lovb_home.fill(home, scores)
    assert len(filled) == 1
    assert home["matches"][0]["result"] == {"home_sets": 3, "away_sets": 4, "sets": [[25, 20], [20, 25]],
                                           "golden_set": "away"}
    assert home["matches"][1]["result"]["home_sets"] == 3  # hand-entered final kept
    assert home["matches"][2]["result"] is None


if __name__ == "__main__":
    tests = [(k, v) for k, v in globals().items() if k.startswith("test_")]
    failed = 0
    for name, t in tests:
        try:
            t()
            print(f"  PASS  {name}")
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"  FAIL  {name}: {e!r}")
    print(f"\n{len(tests) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
