"""
sleeper_sync.py - copies your Sleeper fantasy football history into sleeper.db

Run it with:   python sleeper_sync.py
Add --full to re-download seasons that are already finished and saved.

It only READS from Sleeper's public API (no login needed) and writes to a
local SQLite database file (sleeper.db) next to this script.
"""

import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------- settings
# Who you are and which leagues to track live in config.json, which stays on your computer.
# In the cloud there is no config.json: GitHub passes the same two settings in as secrets.
_config_file = Path(__file__).with_name("config.json")
_config = json.loads(_config_file.read_text(encoding="utf-8")) if _config_file.exists() else {}
MY_USER_ID = os.environ.get("SLEEPER_USER_ID") or _config.get("sleeper_user_id", "")
# Only these leagues are downloaded (matched by name, ignoring upper/lower case).
# Earlier seasons are still followed even if the league had a different name then.
TRACKED_LEAGUE_NAMES = [os.environ["SLEEPER_LEAGUE_NAME"]] if os.environ.get("SLEEPER_LEAGUE_NAME") else _config.get("league_names", [])
if not MY_USER_ID or not TRACKED_LEAGUE_NAMES:
    raise SystemExit("Missing settings: config.json needs sleeper_user_id and league_names.")
FIRST_SLEEPER_SEASON = 2017            # Sleeper launched fantasy football in 2017
MAX_WEEK = 18                          # NFL regular season + fantasy playoffs fit in 18 weeks
SECONDS_BETWEEN_REQUESTS = 0.5         # ~120 requests/minute; Sleeper's limit is 1000/minute
PLAYER_LIST_MAX_AGE_HOURS = 24         # refresh the big player list at most once a day

API = "https://api.sleeper.app/v1"
DB_PATH = Path(__file__).with_name("sleeper.db")

sys.stdout.reconfigure(encoding="utf-8")  # team names often contain emoji

# ---------------------------------------------------------------- talking to Sleeper
_last_request = 0.0
request_count = 0


def get(path):
    """Download one path from the Sleeper API (e.g. "/state/nfl") and return the parsed JSON."""
    return request_json(API + path)


def request_json(url):
    """Download one URL and return the parsed JSON (None if it doesn't exist).
    Waits between requests so we stay far below rate limits, and retries
    a few times if the site is busy or the internet hiccups."""
    global _last_request, request_count
    for attempt in range(5):
        wait = SECONDS_BETWEEN_REQUESTS - (time.time() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.time()
        request_count += 1
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "personal-fantasy-tool"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code == 429 or e.code >= 500:
                time.sleep(5 * (attempt + 1))   # back off, then try again
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"Gave up on {url} after 5 tries")


# ---------------------------------------------------------------- database layout
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

-- One row per person, keyed by their permanent Sleeper user ID.
CREATE TABLE IF NOT EXISTS managers (
    user_id TEXT PRIMARY KEY, display_name TEXT, avatar TEXT, last_seen_season TEXT);

-- One row per league per season. root_league_id ties all seasons of the
-- same league together (it is the league_id of the oldest season).
CREATE TABLE IF NOT EXISTS leagues (
    league_id TEXT PRIMARY KEY, season TEXT, name TEXT, previous_league_id TEXT,
    root_league_id TEXT, status TEXT, total_rosters INTEGER, draft_id TEXT,
    i_am_member INTEGER, synced_complete INTEGER DEFAULT 0, fetched_at TEXT, raw TEXT);

-- Who was in each league season, and what they called their team that year.
CREATE TABLE IF NOT EXISTS league_users (
    league_id TEXT, user_id TEXT, display_name TEXT, team_name TEXT, is_commissioner INTEGER,
    raw TEXT, PRIMARY KEY (league_id, user_id));

CREATE TABLE IF NOT EXISTS rosters (
    league_id TEXT, roster_id INTEGER, owner_id TEXT, co_owners TEXT,
    wins INTEGER, losses INTEGER, ties INTEGER, points_for REAL, points_against REAL,
    players TEXT, raw TEXT, PRIMARY KEY (league_id, roster_id));

-- Links each team (roster) to the people who ran it, including co-owners.
CREATE TABLE IF NOT EXISTS roster_owners (
    league_id TEXT, roster_id INTEGER, user_id TEXT, role TEXT,
    PRIMARY KEY (league_id, roster_id, user_id));

CREATE TABLE IF NOT EXISTS matchups (
    league_id TEXT, week INTEGER, roster_id INTEGER, matchup_id INTEGER, points REAL,
    starters TEXT, players TEXT, raw TEXT, PRIMARY KEY (league_id, week, roster_id));

CREATE TABLE IF NOT EXISTS transactions (
    transaction_id TEXT PRIMARY KEY, league_id TEXT, week INTEGER, type TEXT, status TEXT,
    created INTEGER, creator TEXT, roster_ids TEXT, raw TEXT);

-- Each player added or dropped in a transaction, one row per player.
CREATE TABLE IF NOT EXISTS transaction_moves (
    transaction_id TEXT, action TEXT, player_id TEXT, roster_id INTEGER,
    PRIMARY KEY (transaction_id, action, player_id));

-- Future draft picks that changed hands (as the league currently sees them).
CREATE TABLE IF NOT EXISTS traded_picks (
    league_id TEXT, season TEXT, round INTEGER, roster_id INTEGER,
    previous_owner_id INTEGER, owner_id INTEGER, PRIMARY KEY (league_id, season, round, roster_id));

CREATE TABLE IF NOT EXISTS drafts (
    draft_id TEXT PRIMARY KEY, league_id TEXT, season TEXT, type TEXT, status TEXT,
    start_time INTEGER, rounds INTEGER, draft_order TEXT, slot_to_roster_id TEXT, raw TEXT);

CREATE TABLE IF NOT EXISTS draft_picks (
    draft_id TEXT, pick_no INTEGER, round INTEGER, draft_slot INTEGER, roster_id INTEGER,
    picked_by TEXT, player_id TEXT, is_keeper INTEGER, raw TEXT, PRIMARY KEY (draft_id, pick_no));

-- Picks traded before a given draft happened (kept even after the draft is over).
CREATE TABLE IF NOT EXISTS draft_traded_picks (
    draft_id TEXT, season TEXT, round INTEGER, roster_id INTEGER,
    previous_owner_id INTEGER, owner_id INTEGER, PRIMARY KEY (draft_id, season, round, roster_id));

-- Playoff brackets. p = the place this game decides (1 = championship, 3 = 3rd place...).
CREATE TABLE IF NOT EXISTS brackets (
    league_id TEXT, bracket TEXT, round INTEGER, match_id INTEGER, t1 INTEGER, t2 INTEGER,
    winner INTEGER, loser INTEGER, place INTEGER, raw TEXT,
    PRIMARY KEY (league_id, bracket, match_id));

CREATE TABLE IF NOT EXISTS players (
    player_id TEXT PRIMARY KEY, full_name TEXT, position TEXT, team TEXT, status TEXT, raw TEXT);
"""


def j(value):
    """Store lists/dicts as JSON text."""
    return None if value is None else json.dumps(value)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- the player list
def refresh_players(db):
    row = db.execute("SELECT value FROM meta WHERE key='players_fetched_at'").fetchone()
    if row:
        age_hours = (datetime.now(timezone.utc) - datetime.fromisoformat(row[0])).total_seconds() / 3600
        if age_hours < PLAYER_LIST_MAX_AGE_HOURS:
            print(f"Player list is {age_hours:.1f} hours old - using the saved copy.")
            return
    print("Downloading the full NFL player list (big file, once a day)...")
    players = get("/players/nfl") or {}
    db.executemany(
        "INSERT OR REPLACE INTO players VALUES (?,?,?,?,?,?)",
        [(pid, p.get("full_name") or f"{p.get('first_name', '')} {p.get('last_name', '')}".strip(),
          p.get("position"), p.get("team"), p.get("status"), j(p)) for pid, p in players.items()])
    db.execute("INSERT OR REPLACE INTO meta VALUES ('players_fetched_at', ?)", (now(),))
    db.commit()
    print(f"  saved {len(players):,} players")


# ---------------------------------------------------------------- finding leagues
def find_all_leagues(current_season, known_ids=()):
    """Return {league_id: league_json} for every league season to download.
    A season counts if its name matches TRACKED_LEAGUE_NAMES, OR it's already saved here, OR it continues
    (previous_league_id) a tracked season - so a renamed league is still followed into the next year."""
    mine = {}
    # also check next season: Sleeper creates next year's league (for the rookie draft) before the NFL year flips
    print(f"Looking for your leagues, {FIRST_SLEEPER_SEASON}-{current_season + 1}...")
    for season in range(FIRST_SLEEPER_SEASON, current_season + 2):
        for lg in get(f"/user/{MY_USER_ID}/leagues/nfl/{season}") or []:
            mine[lg["league_id"]] = lg
    wanted = {n.strip().lower() for n in TRACKED_LEAGUE_NAMES}
    found = {lid: lg for lid, lg in mine.items()
             if lg["name"].strip().lower() in wanted or lid in known_ids}
    # follow the chain forward: next seasons whose previous league is one we track
    grew = True
    while grew:
        grew = False
        for lid, lg in mine.items():
            if lid not in found and lg.get("previous_league_id") in found:
                found[lid] = lg
                grew = True
                print(f"  found the next season by its link: {lg['season']} {lg['name']}")
    print(f"  you are in {len(mine)} league seasons; tracking {len(found)} of them")

    # Follow each tracked league back through previous_league_id to its first season.
    to_check = list(found.values())
    while to_check:
        prev = to_check.pop().get("previous_league_id")
        if prev and prev != "0" and prev not in found:
            lg = mine.get(prev) or get(f"/league/{prev}")
            if lg:
                found[prev] = lg
                to_check.append(lg)
                print(f"  found earlier season: {lg['season']} {lg['name']}")
    return found


def root_of(league_id, leagues):
    """Walk back through previous_league_id to the oldest season we know."""
    seen = set()
    while True:
        prev = leagues[league_id].get("previous_league_id")
        if not prev or prev == "0" or prev not in leagues or prev in seen:
            return league_id
        seen.add(league_id)
        league_id = prev


# ---------------------------------------------------------------- playoff brackets
def sync_brackets(db, lid):
    db.execute("DELETE FROM brackets WHERE league_id=?", (lid,))
    for name in ("winners", "losers"):
        for g in get(f"/league/{lid}/{name}_bracket") or []:
            t1, t2 = g.get("t1"), g.get("t2")
            db.execute("INSERT OR REPLACE INTO brackets VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (lid, name, g.get("r"), g.get("m"),
                        t1 if isinstance(t1, int) else None, t2 if isinstance(t2, int) else None,
                        g.get("w"), g.get("l"), g.get("p"), j(g)))


# ---------------------------------------------------------------- downloading one league season
def sync_league(db, lg, root_id, last_week):
    lid = lg["league_id"]

    users = get(f"/league/{lid}/users") or []
    for u in users:
        team = (u.get("metadata") or {}).get("team_name")
        db.execute("INSERT OR REPLACE INTO league_users VALUES (?,?,?,?,?,?)",
                   (lid, u["user_id"], u.get("display_name"), team, 1 if u.get("is_owner") else 0, j(u)))
        # Keep each manager's most recent display name.
        db.execute("""INSERT INTO managers VALUES (?,?,?,?)
                      ON CONFLICT(user_id) DO UPDATE SET
                        display_name = CASE WHEN excluded.last_seen_season >= managers.last_seen_season
                                            THEN excluded.display_name ELSE managers.display_name END,
                        avatar = CASE WHEN excluded.last_seen_season >= managers.last_seen_season
                                      THEN excluded.avatar ELSE managers.avatar END,
                        last_seen_season = MAX(managers.last_seen_season, excluded.last_seen_season)""",
                   (u["user_id"], u.get("display_name"), u.get("avatar"), lg["season"]))
    i_am_member = any(u["user_id"] == MY_USER_ID for u in users)

    rosters = get(f"/league/{lid}/rosters") or []
    db.execute("DELETE FROM roster_owners WHERE league_id=?", (lid,))
    for r in rosters:
        s = r.get("settings") or {}
        pf = (s.get("fpts") or 0) + (s.get("fpts_decimal") or 0) / 100
        pa = (s.get("fpts_against") or 0) + (s.get("fpts_against_decimal") or 0) / 100
        db.execute("INSERT OR REPLACE INTO rosters VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (lid, r["roster_id"], r.get("owner_id"), j(r.get("co_owners")), s.get("wins"),
                    s.get("losses"), s.get("ties"), pf, pa, j(r.get("players")), j(r)))
        if r.get("owner_id"):
            db.execute("INSERT OR IGNORE INTO roster_owners VALUES (?,?,?,?)",
                       (lid, r["roster_id"], r["owner_id"], "owner"))
        for co in r.get("co_owners") or []:
            db.execute("INSERT OR IGNORE INTO roster_owners VALUES (?,?,?,?)",
                       (lid, r["roster_id"], co, "co_owner"))

    for week in range(1, last_week + 1):
        for m in get(f"/league/{lid}/matchups/{week}") or []:
            if m.get("matchup_id") is None:      # weeks with no game (bye / after the season)
                continue
            db.execute("INSERT OR REPLACE INTO matchups VALUES (?,?,?,?,?,?,?,?)",
                       (lid, week, m["roster_id"], m["matchup_id"], m.get("points"),
                        j(m.get("starters")), j(m.get("players")), j(m)))

    # Transactions are grouped by week ("round"). Week 0 catches any offseason moves.
    for week in range(0, last_week + 1):
        for t in get(f"/league/{lid}/transactions/{week}") or []:
            tid = t["transaction_id"]
            db.execute("INSERT OR REPLACE INTO transactions VALUES (?,?,?,?,?,?,?,?,?)",
                       (tid, lid, t.get("leg", week), t.get("type"), t.get("status"),
                        t.get("created"), t.get("creator"), j(t.get("roster_ids")), j(t)))
            db.execute("DELETE FROM transaction_moves WHERE transaction_id=?", (tid,))
            for action in ("adds", "drops"):
                for pid, rid in (t.get(action) or {}).items():
                    db.execute("INSERT OR IGNORE INTO transaction_moves VALUES (?,?,?,?)",
                               (tid, action[:-1], pid, rid))

    db.execute("DELETE FROM traded_picks WHERE league_id=?", (lid,))
    for p in get(f"/league/{lid}/traded_picks") or []:
        db.execute("INSERT OR REPLACE INTO traded_picks VALUES (?,?,?,?,?,?)",
                   (lid, p["season"], p["round"], p["roster_id"], p.get("previous_owner_id"), p.get("owner_id")))

    for d in get(f"/league/{lid}/drafts") or []:
        did = d["draft_id"]
        # The league's draft list leaves out which team owned each draft slot,
        # so fetch the draft's own page for the full details.
        d = get(f"/draft/{did}") or d
        db.execute("INSERT OR REPLACE INTO drafts VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (did, lid, d.get("season"), d.get("type"), d.get("status"), d.get("start_time"),
                    (d.get("settings") or {}).get("rounds"), j(d.get("draft_order")),
                    j(d.get("slot_to_roster_id")), j(d)))
        for p in get(f"/draft/{did}/picks") or []:
            db.execute("INSERT OR REPLACE INTO draft_picks VALUES (?,?,?,?,?,?,?,?,?)",
                       (did, p["pick_no"], p.get("round"), p.get("draft_slot"), p.get("roster_id"),
                        p.get("picked_by"), p.get("player_id"), 1 if p.get("is_keeper") else 0, j(p)))
        for p in get(f"/draft/{did}/traded_picks") or []:
            db.execute("INSERT OR REPLACE INTO draft_traded_picks VALUES (?,?,?,?,?,?)",
                       (did, p["season"], p["round"], p["roster_id"], p.get("previous_owner_id"), p.get("owner_id")))

    sync_brackets(db, lid)

    done = 1 if lg.get("status") == "complete" else 0
    db.execute("INSERT OR REPLACE INTO leagues VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               (lid, lg["season"], lg["name"], lg.get("previous_league_id"), root_id, lg.get("status"),
                lg.get("total_rosters"), lg.get("draft_id"), 1 if i_am_member else 0, done, now(), j(lg)))
    db.commit()


# ---------------------------------------------------------------- removing untracked leagues
def remove_other_leagues(db, keep_ids):
    """Delete saved data for any league season that is no longer tracked."""
    others = [r[0] for r in db.execute("SELECT league_id FROM leagues") if r[0] not in keep_ids]
    for lid in others:
        drafts = [r[0] for r in db.execute("SELECT draft_id FROM drafts WHERE league_id=?", (lid,))]
        for did in drafts:
            db.execute("DELETE FROM draft_picks WHERE draft_id=?", (did,))
            db.execute("DELETE FROM draft_traded_picks WHERE draft_id=?", (did,))
        db.execute("""DELETE FROM transaction_moves WHERE transaction_id IN
                      (SELECT transaction_id FROM transactions WHERE league_id=?)""", (lid,))
        for table in ("drafts", "transactions", "traded_picks", "matchups",
                      "roster_owners", "rosters", "league_users", "leagues"):
            db.execute(f"DELETE FROM {table} WHERE league_id=?", (lid,))
    # Forget managers who only appeared in the removed leagues.
    db.execute("DELETE FROM managers WHERE user_id NOT IN (SELECT user_id FROM league_users)")
    db.commit()
    if others:
        print(f"Removed {len(others)} untracked league seasons from the database.")


# ---------------------------------------------------------------- main
def backup_database(keep=7):
    """Once a day, save a dated copy of the database in backups/ and keep the newest `keep` copies."""
    if not DB_PATH.exists():
        return
    folder = DB_PATH.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"sleeper-{datetime.now():%Y-%m-%d}.db"
    if not target.exists():
        src, dst = sqlite3.connect(DB_PATH), sqlite3.connect(target)
        src.backup(dst)   # safe copy, even mid-write
        dst.close(); src.close()
        print(f"Backed up the database to backups/{target.name}")
    for old in sorted(folder.glob("sleeper-*.db"))[:-keep]:
        old.unlink()


def main():
    full = "--full" in sys.argv
    start = time.time()
    backup_database()
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)

    state = get("/state/nfl")
    current_season = int(state["season"])
    # On Tuesdays Sleeper still displays last week while "week" has moved on; use the later one
    # so the upcoming matchups are downloaded right away.
    current_week = max(int(state.get("display_week") or 0), int(state.get("week") or 0)) or MAX_WEEK
    print(f"Current NFL season: {current_season}, week {current_week}")

    refresh_players(db)

    saved_ids = {r[0] for r in db.execute("SELECT league_id FROM leagues")}
    leagues = find_all_leagues(current_season, saved_ids)
    if not leagues:
        print("No matching leagues found - check TRACKED_LEAGUE_NAMES. Nothing was changed.")
        return
    # Safety: never delete a saved season just because Sleeper didn't list it this time
    # (e.g. a hiccup). Only seasons outside the tracked chain are removed.
    roots = {r[0] for r in db.execute("SELECT root_league_id FROM leagues WHERE league_id IN (%s)"
                                      % ",".join("?" * len(leagues)), list(leagues)) if r[0]}
    keep = set(leagues) | {r[0] for r in db.execute("SELECT league_id, root_league_id FROM leagues") if r[1] in roots}
    remove_other_leagues(db, keep)
    already_done = {row[0] for row in db.execute("SELECT league_id FROM leagues WHERE synced_complete=1")}

    for lg in sorted(leagues.values(), key=lambda x: (x["season"], x["name"])):
        lid, root_id = lg["league_id"], root_of(lg["league_id"], leagues)
        if lid in already_done and not full:
            # Finished seasons never change, but keep the chain link up to date.
            db.execute("UPDATE leagues SET root_league_id=? WHERE league_id=?", (root_id, lid))
            if not db.execute("SELECT 1 FROM brackets WHERE league_id=?", (lid,)).fetchone():
                sync_brackets(db, lid)   # fill in brackets for seasons saved before brackets were added
                db.commit()
                print(f"  {lg['season']} {lg['name']}: already saved, added playoff brackets")
                continue
            print(f"  {lg['season']} {lg['name']}: already saved, skipping")
            continue
        in_progress = int(lg["season"]) == current_season and lg.get("status") != "complete"
        # For the season in progress, also grab the rest of the regular season schedule
        # (future weeks have matchups but no points yet) - used for playoff odds.
        reg_end = ((lg.get("settings") or {}).get("playoff_week_start") or MAX_WEEK + 1) - 1
        last_week = min(max(current_week, reg_end), MAX_WEEK) if in_progress else MAX_WEEK
        if int(lg["season"]) > current_season:
            last_week = 0   # next year's league exists already (rookie draft, trades) but no games yet
        print(f"  {lg['season']} {lg['name']}: downloading (weeks 1-{last_week})...")
        sync_league(db, lg, root_id, last_week)
    db.execute("INSERT OR REPLACE INTO meta VALUES ('last_sync_ok', ?)", (now(),))
    db.commit()
    db.close()
    print(f"\nDone. {request_count} requests in {time.time() - start:.0f} seconds. Saved to {DB_PATH.name}")


if __name__ == "__main__":
    main()
