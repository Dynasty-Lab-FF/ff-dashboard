"""
outside_sources.py - pulls three kinds of outside data into sleeper.db:

  1. Dynasty trade values from FantasyCalc (api.fantasycalc.com), matched to your
     league's settings (teams, QBs, PPR). Saved once per day, so value history builds up.
  2. Trending adds/drops across all Sleeper leagues (Sleeper's official API).
  3. Weekly player projections (Sleeper's undocumented projections endpoint),
     scored with YOUR league's scoring settings.

Run on its own with:   python outside_sources.py
reports.py runs it automatically after the Sleeper sync.
If a source is down, the others still run and the last saved data is kept.
Only league settings are sent (team count, QB count, PPR) - nothing personal.
"""

import csv
import io
import json
import os
import math
import sqlite3
import urllib.request
import sys
from datetime import date, datetime
from pathlib import Path

from sleeper_sync import get as sleeper_get, request_json

sys.stdout.reconfigure(encoding="utf-8")
DB_PATH = Path(__file__).with_name("sleeper.db")
PROJECTION_WEEKS_AHEAD = 3   # current week + this many more

SCHEMA = """
CREATE TABLE IF NOT EXISTS player_values (
    date TEXT, player_id TEXT, name TEXT, position TEXT, value INTEGER, overall_rank INTEGER,
    position_rank INTEGER, trend_30_day INTEGER, raw TEXT, PRIMARY KEY (date, player_id));
CREATE TABLE IF NOT EXISTS pick_values (
    date TEXT, name TEXT, value INTEGER, PRIMARY KEY (date, name));
-- FantasyPros dynasty expert consensus rankings, as published by DynastyProcess (weekly)
CREATE TABLE IF NOT EXISTS expert_values (
    date TEXT, player_id TEXT, name TEXT, position TEXT, ecr REAL, ecr_pos REAL, dp_value INTEGER, fp_id TEXT,
    PRIMARY KEY (date, player_id));
CREATE TABLE IF NOT EXISTS expert_pick_values (
    date TEXT, name TEXT, ecr REAL, PRIMARY KEY (date, name));
CREATE TABLE IF NOT EXISTS id_map (fantasypros_id TEXT PRIMARY KEY, sleeper_id TEXT);
CREATE TABLE IF NOT EXISTS source_meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS trending (
    date TEXT, kind TEXT, player_id TEXT, count INTEGER, PRIMARY KEY (date, kind, player_id));
CREATE TABLE IF NOT EXISTS projections (
    season TEXT, week INTEGER, player_id TEXT, points REAL, opponent TEXT, fetched_at TEXT, stats TEXT,
    PRIMARY KEY (season, week, player_id));
-- what every NFL player scored each finished week (with this league's scoring), rostered or not
CREATE TABLE IF NOT EXISTS weekly_stats (
    season TEXT, week INTEGER, player_id TEXT, points REAL, snaps INTEGER, team_snaps INTEGER,
    targets INTEGER, carries INTEGER, PRIMARY KEY (season, week, player_id));
"""


def latest_league(db):
    row = db.execute("SELECT raw FROM leagues ORDER BY season DESC LIMIT 1").fetchone()
    return json.loads(row[0]) if row else None


def fetch_values(db, lg):
    today = date.today().isoformat()
    if db.execute("SELECT 1 FROM player_values WHERE date=? LIMIT 1", (today,)).fetchone():
        print("Dynasty values: already downloaded today.")
        return
    positions = lg.get("roster_positions") or []
    num_qbs = 2 if "SUPER_FLEX" in positions or positions.count("QB") > 1 else 1
    ppr = (lg.get("scoring_settings") or {}).get("rec", 1)
    url = (f"https://api.fantasycalc.com/values/current?isDynasty=true&numQbs={num_qbs}"
           f"&numTeams={lg.get('total_rosters', 12)}&ppr={ppr:g}")
    values = request_json(url)
    players = picks = 0
    for v in values:
        p = v.get("player") or {}
        if p.get("position") == "PICK":
            db.execute("INSERT OR REPLACE INTO pick_values VALUES (?,?,?)", (today, p["name"], v["value"]))
            picks += 1
        elif p.get("sleeperId"):
            db.execute("INSERT OR REPLACE INTO player_values VALUES (?,?,?,?,?,?,?,?,?)",
                       (today, str(p["sleeperId"]), p.get("name"), p.get("position"), v.get("value"),
                        v.get("overallRank"), v.get("positionRank"), v.get("trend30Day"), json.dumps(v)))
            players += 1
    db.commit()
    print(f"Dynasty values (FantasyCalc, {num_qbs}QB/{lg.get('total_rosters')} teams/{ppr:g} PPR): "
          f"{players} players, {picks} draft picks.")


DP_BASE = "https://raw.githubusercontent.com/dynastyprocess/data/master/files/"


def download_csv(url):
    req = urllib.request.Request(url, headers={"User-Agent": "personal-fantasy-tool"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return list(csv.DictReader(io.StringIO(r.read().decode("utf-8"))))


def fetch_expert_values(db, lg):
    """FantasyPros dynasty expert consensus (ECR) via DynastyProcess's open data on GitHub.
    They publish about weekly; we check once a day and only save when there's a new edition."""
    meta = dict(db.execute("SELECT key, value FROM source_meta"))
    today = date.today().isoformat()
    if meta.get("dp_checked") == today:
        print("Expert values (FantasyPros via DynastyProcess): already checked today.")
        return
    positions = lg.get("roster_positions") or []
    two_qb = "SUPER_FLEX" in positions or positions.count("QB") > 1
    # player id table (FantasyPros id -> Sleeper id): refresh weekly
    ids_age = (date.today() - date.fromisoformat(meta["dp_ids"])).days if meta.get("dp_ids") else 99
    if ids_age >= 7:
        rows = download_csv(DP_BASE + "db_playerids.csv")
        db.executemany("INSERT OR REPLACE INTO id_map VALUES (?,?)",
                       [(r["fantasypros_id"], r["sleeper_id"]) for r in rows
                        if r.get("fantasypros_id") not in (None, "", "NA") and r.get("sleeper_id") not in (None, "", "NA")])
        db.execute("INSERT OR REPLACE INTO source_meta VALUES ('dp_ids', ?)", (today,))
    id_map = dict(db.execute("SELECT fantasypros_id, sleeper_id FROM id_map"))
    players = download_csv(DP_BASE + "values-players.csv")
    edition = max((r.get("scrape_date") or "") for r in players) or today
    if db.execute("SELECT 1 FROM expert_values WHERE date=? LIMIT 1", (edition,)).fetchone():
        print(f"Expert values (FantasyPros via DynastyProcess): no new edition (latest {edition}).")
    else:
        ecr_col, val_col = ("ecr_2qb", "value_2qb") if two_qb else ("ecr_1qb", "value_1qb")
        saved = 0
        for r in players:
            sid = id_map.get(r.get("fp_id"))
            if not sid or r.get(ecr_col) in (None, "", "NA"):
                continue
            db.execute("INSERT OR REPLACE INTO expert_values VALUES (?,?,?,?,?,?,?,?)",
                       (edition, sid, r["player"], r["pos"], float(r[ecr_col]),
                        float(r["ecr_pos"]) if r.get("ecr_pos") not in (None, "", "NA") else None,
                        int(float(r[val_col])) if r.get(val_col) not in (None, "", "NA") else None, r["fp_id"]))
            saved += 1
        for r in download_csv(DP_BASE + "values-picks.csv"):
            if r.get(ecr_col) not in (None, "", "NA"):
                db.execute("INSERT OR REPLACE INTO expert_pick_values VALUES (?,?,?)",
                           (edition, r["player"], float(r[ecr_col])))
        print(f"Expert values (FantasyPros via DynastyProcess, edition {edition}): {saved} players matched to Sleeper.")
    db.execute("INSERT OR REPLACE INTO source_meta VALUES ('dp_checked', ?)", (today,))
    db.commit()


def fetch_trending(db):
    today = date.today().isoformat()
    db.execute("DELETE FROM trending WHERE date=?", (today,))
    for kind in ("add", "drop"):
        rows = sleeper_get(f"/players/nfl/trending/{kind}?lookback_hours=24&limit=50") or []
        for r in rows:
            db.execute("INSERT OR REPLACE INTO trending VALUES (?,?,?,?)", (today, kind, r["player_id"], r["count"]))
    db.commit()
    print("Trending adds/drops (last 24 hours): updated.")


def fetch_projections(db, lg):
    state = sleeper_get("/state/nfl")
    if not state or state.get("season_type") != "regular" and lg.get("status") != "in_season":
        print("Projections: no games coming up (offseason) - skipped.")
        return
    season, week = state["season"], int(state.get("week") or 1)
    settings = lg.get("settings") or {}
    rounds = max(1, math.ceil(math.log2(settings.get("playoff_teams") or 4)))
    last_week = settings.get("playoff_week_start", 15) + rounds - 1   # through the fantasy final
    scoring = lg.get("scoring_settings") or {}
    pos = "&".join(f"position[]={p}" for p in ("QB", "RB", "WR", "TE", "K", "DEF"))
    now = datetime.now().isoformat(timespec="seconds")
    weeks = list(range(week, min(week + PROJECTION_WEEKS_AHEAD, last_week) + 1))
    for w in weeks:
        rows = request_json(f"https://api.sleeper.app/projections/nfl/{season}/{w}?season_type=regular&{pos}") or []
        db.execute("DELETE FROM projections WHERE season=? AND week=?", (season, w))
        for r in rows:
            stats = r.get("stats") or {}
            pts = sum(stats[k] * v for k, v in scoring.items() if k in stats and isinstance(stats[k], (int, float)))
            db.execute("INSERT OR REPLACE INTO projections VALUES (?,?,?,?,?,?,?)",
                       (season, w, r["player_id"], round(pts, 2), r.get("opponent"), now, json.dumps(stats)))
    db.commit()
    print(f"Projections (Sleeper, scored with your league settings): weeks {weeks[0]}-{weeks[-1]}.")


HISTORY = Path(__file__).with_name("history")


def load_value_history(db):
    """Add saved daily values (history/values-YYYY.csv) for any day this database doesn't have."""
    have = {d for d, in db.execute("SELECT DISTINCT date FROM player_values")}
    have.add(date.today().isoformat())   # today's are always downloaded fresh, with pick values and trends
    for f in sorted(HISTORY.glob("values-*.csv")):
        with open(f, encoding="utf-8") as fh:
            rows = [(r["date"], r["player_id"], int(r["value"])) for r in csv.DictReader(fh) if r["date"] not in have]
        db.executemany("INSERT OR IGNORE INTO player_values (date, player_id, value) VALUES (?,?,?)", rows)
    db.commit()


def save_value_history(db):
    """Write every day's values to history/values-YYYY.csv (one file per year)."""
    HISTORY.mkdir(exist_ok=True)
    by_year = {}
    for d, pid, v in db.execute("SELECT date, player_id, value FROM player_values ORDER BY date, player_id"):
        by_year.setdefault(d[:4], []).append((d, pid, v))
    for year, rows in by_year.items():
        with open(HISTORY / f"values-{year}.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["date", "player_id", "value"])
            w.writerows(rows)


def fetch_weekly_stats(db, lg):
    """Real weekly scoring for all QB/RB/WR/TE, so free agents can be judged on recent games."""
    state = sleeper_get("/state/nfl") or {}
    season = lg["season"]
    if str(state.get("season")) != str(season):
        print("Weekly stats: this league's season isn't being played right now - skipped.")
        return
    finished = min(int(state.get("week") or 1) - 1, 18) if state.get("season_type") == "regular" else 18
    if state.get("season_type") == "pre":
        finished = 0
    scoring = lg.get("scoring_settings") or {}
    saved = {w for w, in db.execute("SELECT DISTINCT week FROM weekly_stats WHERE season=?", (season,))}
    # finished weeks we don't have yet, plus the latest two again (the NFL corrects stats for a few days)
    weeks = [w for w in range(1, finished + 1) if w not in saved or w > finished - 2]
    pos = "&".join(f"position[]={p}" for p in ("QB", "RB", "WR", "TE"))
    for w in weeks:
        rows = request_json(f"https://api.sleeper.app/stats/nfl/{season}/{w}?season_type=regular&{pos}") or []
        if not rows:
            continue   # keep what we have
        db.execute("DELETE FROM weekly_stats WHERE season=? AND week=?", (season, w))
        for r in rows:
            s = r.get("stats") or {}
            if not (s.get("gp") or s.get("off_snp")):
                continue   # didn't play
            pts = sum(s[k] * v for k, v in scoring.items() if isinstance(s.get(k), (int, float)))
            db.execute("INSERT OR REPLACE INTO weekly_stats VALUES (?,?,?,?,?,?,?,?)",
                       (season, w, r["player_id"], round(pts, 2), s.get("off_snp") or 0, s.get("tm_off_snp") or 0,
                        s.get("rec_tgt") or 0, s.get("rush_att") or 0))
        db.commit()
    print(f"Weekly stats (all players, your league's scoring): {len(weeks)} week(s) downloaded, through week {finished}.")


def main():
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)
    lg = latest_league(db)
    if not lg:
        print("Run sleeper_sync.py first.")
        return
    for name, job in (("Value history", lambda: load_value_history(db)),
                      ("Dynasty values", lambda: fetch_values(db, lg)),
                      ("Expert values", lambda: fetch_expert_values(db, lg)),
                      ("Trending", lambda: fetch_trending(db)),
                      ("Projections", lambda: fetch_projections(db, lg)),
                      ("Weekly stats", lambda: fetch_weekly_stats(db, lg)),
                      ("Save history", lambda: save_value_history(db) if os.environ.get("SAVE_HISTORY") else None)):
        try:
            job()
        except Exception as e:   # one source failing shouldn't stop the others
            print(f"{name}: couldn't update ({e}). Keeping the last saved data.")
    db.close()


if __name__ == "__main__":
    main()
