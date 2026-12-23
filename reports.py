"""
reports.py - league history reports for your tracked Sleeper league.

Run it with:   python reports.py
It first pulls any new data from Sleeper (about 25 seconds), then writes CSV files
(open them in Excel) to the "reports" folder and prints highlights on screen.
Add --no-sync to skip the update and use the data already saved.

Notes on how things are counted:
  - Records, points for/against and head-to-head use REGULAR SEASON games only,
    and only weeks Sleeper has finished scoring. Playoff results are separate.
  - Managers are tracked by Sleeper user ID, so name changes don't split anyone's history.
  - A team with co-owners is credited to its main owner.
"""

import csv
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).parent
OUT = HERE / "reports"

# ---------------------------------------------------------------- step 1: get fresh data
if "--no-sync" not in sys.argv:
    try:
        import sleeper_sync
        sleeper_sync.main()
        print()
    except Exception as e:   # no internet etc. - carry on with what's saved
        print(f"Couldn't update from Sleeper ({e}). Using the data already saved.\n")
    try:
        import outside_sources
        outside_sources.main()
        print()
    except Exception as e:   # no internet etc. - carry on with what's saved
        print(f"Couldn't update from Sleeper ({e}). Using the data already saved.\n")

from sleeper_sync import MY_USER_ID  # noqa: E402

db = sqlite3.connect(HERE / "sleeper.db")
OUT.mkdir(exist_ok=True)


def write_csv(name, rows):
    path = OUT / name
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        if rows:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    return path


def ordinal(n):
    return f"{n}" + ("th" if 10 < n % 100 < 14 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))


# ---------------------------------------------------------------- shared lookups
manager_name = dict(db.execute("SELECT user_id, display_name FROM managers"))

leagues = []   # one entry per season, oldest first
for lid, season, status, raw in db.execute(
        "SELECT league_id, season, status, raw FROM leagues ORDER BY season"):
    s = json.loads(raw).get("settings") or {}
    leagues.append({
        "id": lid, "season": season, "status": status,
        "playoff_start": s.get("playoff_week_start") or 15,
        "last_week": s.get("last_scored_leg") or 0,
    })
season_of = {lg["id"]: lg["season"] for lg in leagues}
league_by_season = {lg["season"]: lg for lg in leagues}
latest = leagues[-1]
# In the offseason Sleeper creates next year's league before any games: standings-type reports then
# use the most recent season that has games, while rosters and picks use the newest league.
played_lg = next((lg for lg in reversed(leagues) if lg["last_week"]), latest)

# roster_id -> main owner user_id, for each league season
owner = defaultdict(dict)
for lid, rid, uid in db.execute("SELECT league_id, roster_id, user_id FROM roster_owners WHERE role='owner'"):
    owner[lid][rid] = uid

# managers who run a team in the latest season are "current"; everyone else is "former"
current_uids = set(owner[latest["id"]].values())
status_of = lambda uid: "current" if uid in current_uids else "former"

# team name each season
team_name = {(lid, uid): t for lid, uid, t in db.execute(
    "SELECT league_id, user_id, COALESCE(team_name, display_name) FROM league_users")}

player_info = {pid: (name or pid, pos or "") for pid, name, pos in db.execute(
    "SELECT player_id, full_name, position FROM players")}


def who(lid, rid):
    """Manager display name for a roster in a league season."""
    uid = owner[lid].get(rid)
    return manager_name.get(uid, f"Team {rid} (no owner)") if uid else f"Team {rid} (no owner)"


def player(pid):
    name, pos = player_info.get(pid, (pid, ""))
    return f"{name} ({pos})" if pos else name


# drafted player for a pick: (season, round, original roster) -> player name / player id
drafted = {}
drafted_pid = {}
for did, lid, season, slot_json in db.execute(
        "SELECT draft_id, league_id, season, slot_to_roster_id FROM drafts"):
    slots = {int(k): v for k, v in (json.loads(slot_json) or {}).items() if str(k).isdigit() and v} \
        if slot_json else {}
    for rnd, slot, pid, raw in db.execute(
            "SELECT round, draft_slot, player_id, raw FROM draft_picks WHERE draft_id=?", (did,)):
        meta = (json.loads(raw) or {}).get("metadata") or {}
        name = f"{meta.get('first_name', '')} {meta.get('last_name', '')}".strip() or player(pid)
        if slot in slots:
            drafted[(season, rnd, slots[slot])] = name
            drafted_pid[(season, rnd, slots[slot])] = pid


def pick_label(season, rnd, orig_rid, lid_for_names):
    lid = league_by_season[season]["id"] if season in league_by_season else lid_for_names
    label = f"{season} {ordinal(rnd)} round pick ({who(lid, orig_rid)}'s)"
    became = drafted.get((season, rnd, orig_rid))
    return label, became or ""


# ================================================================ 1. records
games = []          # regular season games: (league, week, uid_a, pts_a, uid_b, pts_b)
weekly_scores = []  # every completed week's score, regular season + playoffs
for lg in leagues:
    lid = lg["id"]
    by_match = defaultdict(list)
    for week, rid, mid, pts in db.execute(
            "SELECT week, roster_id, matchup_id, points FROM matchups WHERE league_id=? AND week<=?",
            (lid, lg["last_week"])):
        if pts:
            weekly_scores.append((pts, lg["season"], week, owner[lid].get(rid), week >= lg["playoff_start"]))
        if week < lg["playoff_start"]:
            by_match[(week, mid)].append((owner[lid].get(rid), pts or 0))
    for (week, _), teams in by_match.items():
        if len(teams) == 2:
            games.append((lg, week, teams[0][0], teams[0][1], teams[1][0], teams[1][1]))

season_rec = defaultdict(lambda: {"W": 0, "L": 0, "T": 0, "PF": 0.0, "PA": 0.0, "G": 0})
h2h = defaultdict(lambda: {"W": 0, "L": 0, "T": 0, "PF": 0.0, "PA": 0.0, "G": 0, "PW": 0, "PL": 0})
for lg, week, a, pa, b, pb in games:
    for me, mine, opp, theirs in ((a, pa, b, pb), (b, pb, a, pa)):
        for rec in (season_rec[(lg["season"], me)], h2h[(me, opp)]):
            rec["G"] += 1
            rec["PF"] += mine
            rec["PA"] += theirs
            rec["W" if mine > theirs else "L" if mine < theirs else "T"] += 1

# all-play: each week, compare every team's score with every other team's score
weekly = defaultdict(list)   # (season, week) -> [(uid, points)]
for lg, week, a, pa, b, pb in games:
    weekly[(lg["season"], week)] += [(a, pa), (b, pb)]
allplay = defaultdict(lambda: {"W": 0, "L": 0, "T": 0})   # (season, uid)
for (season, week), teams in weekly.items():
    for uid, pts in teams:
        rec = allplay[(season, uid)]
        for other, opts in teams:
            if other != uid:
                rec["W" if pts > opts else "L" if pts < opts else "T"] += 1


def luck_fields(ap, actual_w, actual_t, n_games):
    total = ap["W"] + ap["L"] + ap["T"]
    pct = (ap["W"] + ap["T"] / 2) / total if total else 0
    expected = pct * n_games
    return {"all_play_wins": ap["W"], "all_play_losses": ap["L"], "all_play_ties": ap["T"],
            "all_play_pct": round(pct, 3), "expected_wins": round(expected, 1),
            "luck": round(actual_w + actual_t / 2 - expected, 1)}


# playoff results from the winners bracket
finish = {}          # (season, uid) -> place
playoff_teams = set()
for lid, rnd, t1, t2, w, l, place in db.execute(
        "SELECT league_id, round, t1, t2, winner, loser, place FROM brackets WHERE bracket='winners'"):
    season = season_of[lid]
    if league_by_season[season]["status"] != "complete":
        continue   # Sleeper fills in the bracket early from current standings - ignore until it's final
    for rid in (t1, t2):
        if rid:
            playoff_teams.add((season, owner[lid].get(rid)))
    if w and l:
        h2h[(owner[lid].get(w), owner[lid].get(l))]["PW"] += 1
        h2h[(owner[lid].get(l), owner[lid].get(w))]["PL"] += 1
        if place:
            finish[(season, owner[lid].get(w))] = place
            finish[(season, owner[lid].get(l))] = place + 1

manager_seasons = []
warnings = []
for lg in leagues:
    lid, season = lg["id"], lg["season"]
    done = lg["status"] == "complete"
    rows = []
    for rid, uid in owner[lid].items():
        r = season_rec[(season, uid)]
        rows.append((uid, r))
        if done:   # cross-check against Sleeper's own standings
            sw = db.execute("SELECT wins, losses FROM rosters WHERE league_id=? AND roster_id=?",
                            (lid, rid)).fetchone()
            if sw and (sw[0], sw[1]) != (r["W"], r["L"]):
                warnings.append(f"{season} {manager_name.get(uid)}: we count {r['W']}-{r['L']}, "
                                f"Sleeper shows {sw[0]}-{sw[1]}")
    rows.sort(key=lambda x: (x[1]["W"] + x[1]["T"] / 2, x[1]["PF"]), reverse=True)
    for rank, (uid, r) in enumerate(rows, 1):
        place = finish.get((season, uid))
        made = (season, uid) in playoff_teams
        if not done:
            result = "season in progress"
        elif place == 1:
            result = "CHAMPION"
        elif place:
            result = f"{ordinal(place)} place"
        else:
            result = "missed playoffs"
        manager_seasons.append({
            "season": season, "manager": manager_name.get(uid, uid), "team_name": team_name.get((lid, uid), ""),
            "wins": r["W"], "losses": r["L"], "ties": r["T"],
            "points_for": round(r["PF"], 2), "points_against": round(r["PA"], 2),
            "regular_season_rank": rank, "made_playoffs": "yes" if made else ("" if not done else "no"),
            "final_result": result,
            "last_place": "yes" if done and rank == len(rows) else "",
            **luck_fields(allplay[(season, uid)], r["W"], r["T"], r["G"]),
            "manager_status": status_of(uid),
            "manager_user_id": uid})
write_csv("manager_seasons.csv", manager_seasons)

all_time = defaultdict(lambda: {"seasons": 0, "W": 0, "L": 0, "T": 0, "PF": 0.0, "PA": 0.0,
                                "playoffs": 0, "finals": 0, "titles": 0, "last": 0})
for ms in manager_seasons:
    a = all_time[ms["manager_user_id"]]
    a["seasons"] += 1
    a["W"] += ms["wins"]; a["L"] += ms["losses"]; a["T"] += ms["ties"]
    a["PF"] += ms["points_for"]; a["PA"] += ms["points_against"]
    a["playoffs"] += ms["made_playoffs"] == "yes"
    a["finals"] += ms["final_result"] in ("CHAMPION", "2nd place")
    a["titles"] += ms["final_result"] == "CHAMPION"
    a["last"] += ms["last_place"] == "yes"

best_week, worst_week = {}, {}
for pts, season, week, uid, _ in weekly_scores:
    if uid not in best_week or pts > best_week[uid][0]:
        best_week[uid] = (pts, season, week)
    if uid not in worst_week or pts < worst_week[uid][0]:
        worst_week[uid] = (pts, season, week)

records = []
for uid, a in all_time.items():
    g = a["W"] + a["L"] + a["T"]
    bw, ww = best_week.get(uid), worst_week.get(uid)
    records.append({
        "manager": manager_name.get(uid, uid), "seasons": a["seasons"],
        "wins": a["W"], "losses": a["L"], "ties": a["T"],
        "win_pct": round((a["W"] + a["T"] / 2) / g, 3) if g else 0,
        "points_for": round(a["PF"], 2), "points_against": round(a["PA"], 2),
        "points_for_per_game": round(a["PF"] / g, 2) if g else 0,
        "points_against_per_game": round(a["PA"] / g, 2) if g else 0,
        "playoff_appearances": a["playoffs"], "finals": a["finals"], "championships": a["titles"],
        "last_place_finishes": a["last"],
        "best_week": f"{bw[0]:.2f} ({bw[1]} wk {bw[2]})" if bw else "",
        "worst_week": f"{ww[0]:.2f} ({ww[1]} wk {ww[2]})" if ww else "",
        **luck_fields({k: sum(allplay[(s, uid)][k] for s in season_of.values()) for k in "WLT"},
                      a["W"], a["T"], g),
        "status": status_of(uid),
        "manager_user_id": uid})
records.sort(key=lambda r: (r["championships"], r["win_pct"]), reverse=True)
write_csv("manager_records_all_time.csv", records)

# ================================================================ 2. head to head
uids = [r["manager_user_id"] for r in records]
h2h_rows, grid = [], []
for me in uids:
    grid_row = {"manager": manager_name.get(me, me)}
    for opp in uids:
        if me == opp:
            grid_row[manager_name.get(opp, opp)] = "-"
            continue
        r = h2h.get((me, opp))
        if not r or (r["G"] == 0 and r["PW"] + r["PL"] == 0):
            grid_row[manager_name.get(opp, opp)] = ""
            continue
        grid_row[manager_name.get(opp, opp)] = f"{r['W']}-{r['L']}" + (f"-{r['T']}" if r["T"] else "")
        h2h_rows.append({
            "manager": manager_name.get(me, me), "opponent": manager_name.get(opp, opp),
            "reg_season_wins": r["W"], "reg_season_losses": r["L"], "reg_season_ties": r["T"],
            "avg_points_for": round(r["PF"] / r["G"], 2) if r["G"] else "",
            "avg_points_against": round(r["PA"] / r["G"], 2) if r["G"] else "",
            "playoff_wins": r["PW"], "playoff_losses": r["PL"]})
    grid.append(grid_row)
write_csv("head_to_head.csv", h2h_rows)
write_csv("head_to_head_grid.csv", grid)

# ================================================================ 3. trades
trades, assets = [], []
trade_count = Counter()        # (season, uid) -> trades
partners = Counter()           # frozenset(uid pair) -> trades
for tid, lid, week, created, raw in db.execute("""
        SELECT transaction_id, league_id, week, created, raw FROM transactions
        WHERE type='trade' AND status='complete' ORDER BY created"""):
    t = json.loads(raw)
    season = season_of[lid]
    date = datetime.fromtimestamp(created / 1000).strftime("%Y-%m-%d") if created else ""
    rids = t.get("roster_ids") or []
    parts = []
    for rid in rids:
        got = []
        for pid, to in (t.get("adds") or {}).items():
            if to == rid:
                frm = (t.get("drops") or {}).get(pid)
                got.append(player(pid))
                assets.append({"trade_id": tid, "date": date, "season": season, "week": week,
                               "received_by": who(lid, rid), "sent_by": who(lid, frm) if frm else "",
                               "asset_type": "player", "asset": player(pid), "pick_became": ""})
        for dp in t.get("draft_picks") or []:
            if dp.get("owner_id") == rid:
                label, became = pick_label(str(dp["season"]), dp["round"], dp["roster_id"], lid)
                got.append(label + (f" -> {became}" if became else ""))
                assets.append({"trade_id": tid, "date": date, "season": season, "week": week,
                               "received_by": who(lid, rid), "sent_by": who(lid, dp.get("previous_owner_id")),
                               "asset_type": "draft pick", "asset": label, "pick_became": became})
        for wb in t.get("waiver_budget") or []:
            if wb.get("receiver") == rid:
                got.append(f"${wb['amount']} FAAB")
                assets.append({"trade_id": tid, "date": date, "season": season, "week": week,
                               "received_by": who(lid, rid), "sent_by": who(lid, wb.get("sender")),
                               "asset_type": "FAAB", "asset": f"${wb['amount']}", "pick_became": ""})
        parts.append(f"{who(lid, rid)} gets: {', '.join(got) if got else 'nothing'}")
        trade_count[(season, owner[lid].get(rid))] += 1
    us = [owner[lid].get(r) for r in rids]
    for i in range(len(us)):
        for k in range(i + 1, len(us)):
            partners[frozenset((us[i], us[k]))] += 1
    trades.append({"trade_id": tid, "date": date, "season": season, "week": week,
                   "managers": " / ".join(who(lid, r) for r in rids), "details": "  |  ".join(parts)})
write_csv("trades.csv", trades)
write_csv("trade_assets.csv", assets)

seasons = [lg["season"] for lg in leagues]
trade_rows = []
for uid in uids:
    row = {"manager": manager_name.get(uid, uid)}
    for s in seasons:
        row[s] = trade_count.get((s, uid), 0)
    row["total"] = sum(row[s] for s in seasons)
    trade_rows.append(row)
trade_rows.sort(key=lambda r: r["total"], reverse=True)
write_csv("trades_per_manager.csv", trade_rows)
partner_rows = sorted(({"manager_1": manager_name.get(a, a), "manager_2": manager_name.get(b, b), "trades": n}
                       for (a, b), n in ((tuple(k), v) for k, v in partners.items() if len(k) == 2)),
                      key=lambda r: r["trades"], reverse=True)
write_csv("trade_partners.csv", partner_rows)

# pick ownership: past drafts (from each draft) + upcoming picks (from the current league)
pick_rows = []
for did, season, rnd, rid, prev, own in db.execute("""
        SELECT d.draft_id, t.season, t.round, t.roster_id, t.previous_owner_id, t.owner_id
        FROM draft_traded_picks t JOIN drafts d ON d.draft_id = t.draft_id ORDER BY t.season, t.round"""):
    lid = league_by_season[season]["id"] if season in league_by_season else latest["id"]
    pick_rows.append({"season": season, "round": rnd, "original_owner": who(lid, rid),
                      "final_owner": who(lid, own), "status": "used",
                      "became": drafted.get((season, rnd, rid), "")})
drafted_seasons = {r["season"] for r in pick_rows}
for season, rnd, rid, prev, own in db.execute(
        "SELECT season, round, roster_id, previous_owner_id, owner_id FROM traded_picks WHERE league_id=? "
        "ORDER BY season, round", (latest["id"],)):
    if season in drafted_seasons and season <= latest["season"]:
        continue
    pick_rows.append({"season": season, "round": rnd, "original_owner": who(latest["id"], rid),
                      "final_owner": who(latest["id"], own), "status": "upcoming", "became": ""})
write_csv("traded_picks.csv", pick_rows)

# ================================================================ 4. drafts
current_rosters = {}   # uid -> set of player ids on their team right now
for rid, players in db.execute("SELECT roster_id, players FROM rosters WHERE league_id=?", (latest["id"],)):
    current_rosters[owner[latest["id"]].get(rid)] = set(json.loads(players or "[]"))
holder = {pid: uid for uid, ps in current_rosters.items() for pid in ps}

draft_rows = []
rookie_picks = Counter()
first_draft_season = min((r[0] for r in db.execute("SELECT season FROM drafts")), default=None)
for did, lid, season, dtype in db.execute(
        "SELECT d.draft_id, d.league_id, l.season, d.type FROM drafts d JOIN leagues l ON l.league_id=d.league_id "
        "ORDER BY l.season"):
    kind = "startup" if season == first_draft_season else "rookie"
    n_teams = len(owner[lid]) or 10
    for pick_no, rnd, rid, pid, raw in db.execute(
            "SELECT pick_no, round, roster_id, player_id, raw FROM draft_picks WHERE draft_id=? ORDER BY pick_no",
            (did,)):
        meta = (json.loads(raw) or {}).get("metadata") or {}
        uid = owner[lid].get(rid)
        if kind == "rookie":
            rookie_picks[uid] += 1
        name = f"{meta.get('first_name', '')} {meta.get('last_name', '')}".strip() or player(pid)
        now_with = holder.get(pid)
        draft_rows.append({
            "manager": manager_name.get(uid, uid), "season": season, "draft": kind,
            "pick": f"{rnd}.{pick_no - (rnd - 1) * n_teams:02d}", "overall": pick_no,
            "player": name, "position": meta.get("position", ""),
            "still_on_drafting_team": "yes" if now_with == uid else "no",
            "currently_rostered_by": manager_name.get(now_with, "") if now_with else "not rostered",
            "player_id": pid, "manager_user_id": uid})
draft_rows.sort(key=lambda r: (r["manager"].lower(), r["season"], r["overall"]))
write_csv("draft_picks_by_manager.csv", draft_rows)

# ================================================================ 5. waivers & free agents
wv = defaultdict(lambda: {"claims": 0, "fa": 0, "spent": 0, "max": 0})
bids = []
for lid, week, ttype, raw in db.execute(
        "SELECT league_id, week, type, raw FROM transactions "
        "WHERE type IN ('waiver','free_agent') AND status='complete'"):
    t = json.loads(raw)
    rid = (t.get("roster_ids") or [None])[0]
    uid = owner[lid].get(rid)
    rec = wv[(season_of[lid], uid)]
    if ttype == "free_agent":
        rec["fa"] += 1
        continue
    rec["claims"] += 1
    bid = (t.get("settings") or {}).get("waiver_bid") or 0
    rec["spent"] += bid
    rec["max"] = max(rec["max"], bid)
    added = ", ".join(player(p) for p in (t.get("adds") or {}))
    dropped = ", ".join(player(p) for p in (t.get("drops") or {}))
    bids.append({"season": season_of[lid], "week": week, "manager": manager_name.get(uid, uid),
                 "bid": bid, "added": added, "dropped": dropped})
waiver_rows = [{"season": s, "manager": manager_name.get(u, u), "waiver_claims": r["claims"],
                "free_agent_adds": r["fa"], "faab_spent": r["spent"],
                "avg_bid": round(r["spent"] / r["claims"], 1) if r["claims"] else 0, "largest_bid": r["max"]}
               for (s, u), r in sorted(wv.items(), key=lambda x: (x[0][0], manager_name.get(x[0][1], "").lower()))]
write_csv("waivers_by_manager_season.csv", waiver_rows)
bids.sort(key=lambda b: b["bid"], reverse=True)
write_csv("biggest_faab_bids.csv", bids[:50])

# ================================================================ 6. trade results
# Scores each side of a trade by the fantasy points its incoming players scored
# FOR THAT MANAGER afterwards (every finished week they sat on that manager's team,
# in this league). "Started points" only counts weeks the player was in the lineup -
# the points that actually helped win games. Traded picks count the points of the
# player drafted with them, once on that manager's team.
player_weeks = defaultdict(list)   # pid -> [((season, week), uid, points, started)]
for lg in leagues:
    lid = lg["id"]
    for week, rid, raw in db.execute(
            "SELECT week, roster_id, raw FROM matchups WHERE league_id=? AND week<=?", (lid, lg["last_week"])):
        m = json.loads(raw)
        uid = owner[lid].get(rid)
        starters = set(m.get("starters") or [])
        for pid, pts in (m.get("players_points") or {}).items():
            player_weeks[pid].append(((int(lg["season"]), week), uid, pts or 0, pid in starters))


def points_after(pid, uid, start):
    started = total = 0.0
    weeks = 0
    for when, holder_uid, pts, was_started in player_weeks.get(pid, []):
        if holder_uid == uid and when >= start:
            total += pts
            weeks += 1
            if was_started:
                started += pts
    return started, total, weeks


current_season = int(latest["season"])
trade_results = []
trade_record = defaultdict(lambda: {"trades": 0, "won": 0, "lost": 0, "net": 0.0})
for tid, lid, week, created, raw in db.execute("""
        SELECT transaction_id, league_id, week, created, raw FROM transactions
        WHERE type='trade' AND status='complete' ORDER BY created"""):
    t = json.loads(raw)
    season = int(season_of[lid])
    start = (season, week or 0)
    date = datetime.fromtimestamp(created / 1000).strftime("%Y-%m-%d") if created else ""
    sides, ongoing = [], False
    for rid in t.get("roster_ids") or []:
        uid = owner[lid].get(rid)
        items, started, total = [], 0.0, 0.0
        for pid, to in (t.get("adds") or {}).items():
            if to == rid:
                s, tot, _ = points_after(pid, uid, start)
                started += s; total += tot
                items.append(f"{player(pid)} [{s:.0f}]")
                ongoing |= holder.get(pid) == uid
        for dp in t.get("draft_picks") or []:
            if dp.get("owner_id") == rid:
                ps = str(dp["season"])
                label, became = pick_label(ps, dp["round"], dp["roster_id"], lid)
                pid = drafted_pid.get((ps, dp["round"], dp["roster_id"]))
                if pid:
                    s, tot, _ = points_after(pid, uid, (int(ps), 0))
                    started += s; total += tot
                    items.append(f"{label} -> {became} [{s:.0f}]")
                    ongoing |= holder.get(pid) == uid
                else:
                    items.append(f"{label} [not drafted yet]")
                    ongoing = True
        for wb in t.get("waiver_budget") or []:
            if wb.get("receiver") == rid:
                items.append(f"${wb['amount']} FAAB")
        sides.append({"uid": uid, "started": started, "total": total, "items": items})
    if len(sides) < 2:
        continue
    ranked = sorted(sides, key=lambda s: s["started"], reverse=True)
    margin = ranked[0]["started"] - ranked[1]["started"]
    too_early = season == current_season and latest["status"] != "complete" and \
        (latest["last_week"] - (week or 0)) < 4
    if too_early:
        verdict = "too early to tell"
    elif margin < 25:
        verdict = "even"
    else:
        verdict = f"{manager_name.get(ranked[0]['uid'], '?')} won"
    for s in sides:
        rec = trade_record[s["uid"]]
        rec["trades"] += 1
        other = max((o["started"] for o in sides if o is not s), default=0)
        rec["net"] += s["started"] - other
        if not too_early and margin >= 25:
            rec["won" if s is ranked[0] else "lost"] += 1
    row = {"trade_id": tid, "date": date, "season": season, "week": week, "verdict": verdict,
           "margin_started_points": round(margin, 1),
           "status": "players still on teams - can still change" if ongoing else "final"}
    for i, s in enumerate(sides[:3], 1):
        row[f"manager_{i}"] = manager_name.get(s["uid"], "?")
        row[f"manager_{i}_started_points"] = round(s["started"], 1)
        row[f"manager_{i}_total_points"] = round(s["total"], 1)
        row[f"manager_{i}_received"] = ", ".join(s["items"])
    trade_results.append(row)
# make all rows have the same columns (3-team trades add extra ones)
cols = []
for r in trade_results:
    cols += [c for c in r if c not in cols]
trade_results = [{c: r.get(c, "") for c in cols} for r in trade_results]
write_csv("trade_results.csv", trade_results)

trade_summary = [{"manager": manager_name.get(u, u), "trades": r["trades"], "won": r["won"], "lost": r["lost"],
                  "even_or_too_early": r["trades"] - r["won"] - r["lost"],
                  "net_started_points": round(r["net"], 1)}
                 for u, r in trade_record.items()]
trade_summary.sort(key=lambda r: r["net_started_points"], reverse=True)
write_csv("trade_results_by_manager.csv", trade_summary)

# ================================================================ 7. league record book
# Every finished game, labeled regular season / playoffs / consolation.
bracket_rosters = defaultdict(set)
for lid, t1, t2 in db.execute("SELECT league_id, t1, t2 FROM brackets WHERE bracket='winners'"):
    bracket_rosters[lid].update(r for r in (t1, t2) if r)

all_games = []   # dicts: season, week, kind, a, pa, b, pb  (a = higher score)
for lg in leagues:
    lid = lg["id"]
    by_match = defaultdict(list)
    for week, rid, mid, pts in db.execute(
            "SELECT week, roster_id, matchup_id, points FROM matchups WHERE league_id=? AND week<=?",
            (lid, lg["last_week"])):
        by_match[(week, mid)].append((rid, pts or 0))
    for (week, _), teams in by_match.items():
        if len(teams) != 2 or not (teams[0][1] or teams[1][1]):
            continue
        (ra, pa), (rb, pb) = sorted(teams, key=lambda t: t[1], reverse=True)
        if week < lg["playoff_start"]:
            kind = "regular season"
        elif lg["status"] == "complete" and ra in bracket_rosters[lid] and rb in bracket_rosters[lid]:
            kind = "playoffs"
        else:
            kind = "consolation"
        all_games.append({"season": lg["season"], "week": week, "kind": kind,
                          "a": owner[lid].get(ra), "pa": pa, "b": owner[lid].get(rb), "pb": pb})
real_games = [g for g in all_games if g["kind"] != "consolation"]

record_rows = []


def add_records(category, items, fmt, n=10):
    """items: list of (value, manager_uid, opponent_uid_or_None, season, week, kind, details)."""
    for rank, (value, uid, opp, season, week, kind, details) in enumerate(items[:n], 1):
        record_rows.append({"category": category, "rank": rank, "value": fmt(value),
                            "manager": manager_name.get(uid, uid or ""),
                            "opponent": manager_name.get(opp, opp or "") if opp else "",
                            "season": season, "week": week, "game_type": kind, "details": details})


f2 = lambda v: f"{v:.2f}"
scores = [(g["pa"], g["a"], g["b"], g["season"], g["week"], g["kind"], f"won {g['pa']:.2f}-{g['pb']:.2f}") for g in real_games] + \
         [(g["pb"], g["b"], g["a"], g["season"], g["week"], g["kind"],
           f"{'lost' if g['pb'] < g['pa'] else 'tied'} {g['pb']:.2f}-{g['pa']:.2f}") for g in real_games]
add_records("Highest single-week score", sorted(scores, key=lambda s: s[0], reverse=True), f2)
add_records("Lowest single-week score", sorted(scores, key=lambda s: s[0]), f2)
add_records("Most points in a loss", sorted((s for s in scores if s[6].startswith("lost")),
                                            key=lambda s: s[0], reverse=True), f2)
add_records("Fewest points in a win", sorted((s for s in scores if s[6].startswith("won")),
                                             key=lambda s: s[0]), f2)
games_fmt = lambda g, label: (g["pa"] - g["pb"] if label == "margin" else g["pa"] + g["pb"],
                              g["a"], g["b"], g["season"], g["week"], g["kind"], f"{g['pa']:.2f}-{g['pb']:.2f}")
add_records("Biggest blowout (winning margin)",
            sorted((games_fmt(g, "margin") for g in real_games), key=lambda x: x[0], reverse=True), f2)
add_records("Closest game", sorted((games_fmt(g, "margin") for g in real_games if g["pa"] != g["pb"]),
                                   key=lambda x: x[0]), f2)
add_records("Highest combined score", sorted((games_fmt(g, "total") for g in real_games),
                                             key=lambda x: x[0], reverse=True), f2)
add_records("Lowest combined score", sorted((games_fmt(g, "total") for g in real_games), key=lambda x: x[0]), f2)

# season records (regular season; finished seasons only)
done_seasons = [ms for ms in manager_seasons if league_by_season[ms["season"]]["status"] == "complete"]
season_item = lambda ms, v, d: (v, ms["manager_user_id"], None, ms["season"], "", "regular season", d)
rec_str = lambda ms: f"{ms['wins']}-{ms['losses']}" + (f"-{ms['ties']}" if ms["ties"] else "")
add_records("Most points in a season", sorted((season_item(ms, ms["points_for"], rec_str(ms)) for ms in done_seasons),
                                              key=lambda x: x[0], reverse=True), f2, 5)
add_records("Fewest points in a season", sorted((season_item(ms, ms["points_for"], rec_str(ms)) for ms in done_seasons),
                                                key=lambda x: x[0]), f2, 5)
add_records("Most points against in a season",
            sorted((season_item(ms, ms["points_against"], rec_str(ms)) for ms in done_seasons),
                   key=lambda x: x[0], reverse=True), f2, 5)
add_records("Best regular season record",
            sorted((season_item(ms, ms["wins"], f"{ms['points_for']:.2f} points") for ms in done_seasons),
                   key=lambda x: (x[0], float(x[6].split()[0])), reverse=True),
            lambda v: f"{v} wins", 5)
add_records("Worst regular season record",
            sorted((season_item(ms, ms["wins"], f"{ms['points_for']:.2f} points") for ms in done_seasons),
                   key=lambda x: (x[0], float(x[6].split()[0]))),
            lambda v: f"{v} wins", 5)

# streaks: consecutive regular season games, can carry over between seasons
results = defaultdict(list)   # uid -> [(season, week, 'W'/'L'/'T')]
for g in real_games:
    if g["kind"] != "regular season":
        continue
    tie = g["pa"] == g["pb"]
    results[g["a"]].append((g["season"], g["week"], "T" if tie else "W"))
    results[g["b"]].append((g["season"], g["week"], "T" if tie else "L"))
streaks = {"W": [], "L": []}
for uid, res in results.items():
    res.sort()
    run, start = 0, None
    for i, (season, week, r) in enumerate(res + [("9999", 0, "end")]):
        if i and r == res[i - 1][2]:
            run += 1
        else:
            if i and res[i - 1][2] in streaks:
                s0, w0 = start
                streaks[res[i - 1][2]].append((run, uid, None, s0, w0, "regular season",
                                               f"{s0} wk {w0} to {res[i - 1][0]} wk {res[i - 1][1]}"))
            run, start = 1, (season, week)
add_records("Longest winning streak", sorted(streaks["W"], key=lambda x: x[0], reverse=True),
            lambda v: f"{v} games", 5)
add_records("Longest losing streak", sorted(streaks["L"], key=lambda x: x[0], reverse=True),
            lambda v: f"{v} games", 5)

# individual player weeks (in a starting lineup)
pweeks = [(pts, uid, None, str(when[0]), when[1], "", player(pid))
          for pid, rows in player_weeks.items() for when, uid, pts, started in rows if started]
add_records("Highest scoring player week (starter)", sorted(pweeks, key=lambda x: x[0], reverse=True), f2)

# activity
tr_season = sorted(((n, uid, None, s, "", "", "") for (s, uid), n in trade_count.items()),
                   key=lambda x: x[0], reverse=True)
add_records("Most trades in a season", tr_season, lambda v: f"{v} trades", 5)
moves = sorted(((r["claims"] + r["fa"], uid, None, s, "", "", f"{r['claims']} waivers, {r['fa']} free agents")
                for (s, uid), r in wv.items()), key=lambda x: x[0], reverse=True)
add_records("Most waiver + free agent adds in a season", moves, lambda v: f"{v} adds", 5)
write_csv("league_records.csv", record_rows)

# ================================================================ 8. draft pick value
# Started points each drafted player scored for the manager who drafted him.
for r in draft_rows:
    s, _, w = points_after(r["player_id"], r["manager_user_id"], (int(r["season"]), 0))
    r["started_points_for_drafter"] = round(s, 1)
    r["weeks_on_drafting_team"] = w
write_csv("draft_picks_by_manager.csv", draft_rows)

# ================================================================ 9. power rankings (latest season)
cur_lg = played_lg
reg_last = min(cur_lg["last_week"], cur_lg["playoff_start"] - 1)
cur_weeks = sorted(w for (s, w) in weekly if s == cur_lg["season"] and w <= reg_last)
cur_games = [(w, a, pa, b, pb) for lg_, w, a, pa, b, pb in games if lg_["season"] == cur_lg["season"]]


def standings_through(week):
    rows = {}
    for uid in current_uids:
        ap = {"W": 0, "L": 0, "T": 0}
        pts, n, recent = 0.0, 0, []
        for w in cur_weeks:
            if w > week:
                continue
            teams = weekly[(cur_lg["season"], w)]
            mine = next((p for u, p in teams if u == uid), None)
            if mine is None:
                continue
            for u, p in teams:
                if u != uid:
                    ap["W" if mine > p else "L" if mine < p else "T"] += 1
            pts += mine; n += 1; recent.append(mine)
        tot = sum(ap.values())
        rows[uid] = {"ap": ap, "ap_pct": (ap["W"] + ap["T"] / 2) / tot if tot else 0,
                     "ppg": pts / n if n else 0, "last3": sum(recent[-3:]) / len(recent[-3:]) if recent else 0}
    max_ppg = max((r["ppg"] for r in rows.values()), default=0) or 1
    max_l3 = max((r["last3"] for r in rows.values()), default=0) or 1
    for r in rows.values():
        r["score"] = 0.6 * r["ap_pct"] + 0.25 * r["ppg"] / max_ppg + 0.15 * r["last3"] / max_l3
    order = sorted(rows, key=lambda u: rows[u]["score"], reverse=True)
    for i, u in enumerate(order, 1):
        rows[u]["rank"] = i
    return rows


power_rows = []
if cur_weeks:
    now_w = cur_weeks[-1]
    now = standings_through(now_w)
    before = standings_through(cur_weeks[-2]) if len(cur_weeks) > 1 else {}
    # toughest loss: the loss where the team's score ranked highest that week
    toughest = {}
    for w in cur_weeks:
        teams = sorted(weekly[(cur_lg["season"], w)], key=lambda t: t[1], reverse=True)
        place = {u: i for i, (u, _) in enumerate(teams, 1)}
        for gw, a, pa, b, pb in cur_games:
            if gw != w or pa == pb:
                continue
            loser, lpts = (b, pb) if pa > pb else (a, pa)
            if loser not in toughest or place[loser] < toughest[loser][0]:
                toughest[loser] = (place[loser], w, lpts)
    for uid, r in sorted(now.items(), key=lambda x: x[1]["rank"]):
        rec = season_rec[(cur_lg["season"], uid)]
        prev = before.get(uid, {}).get("rank")
        tl = toughest.get(uid)
        power_rows.append({
            "rank": r["rank"], "last_week_rank": prev or "", "change": (prev - r["rank"]) if prev else "",
            "manager": manager_name.get(uid, uid), "team_name": team_name.get((cur_lg["id"], uid), ""),
            "record": f"{rec['W']}-{rec['L']}" + (f"-{rec['T']}" if rec["T"] else ""),
            "all_play": f"{r['ap']['W']}-{r['ap']['L']}" + (f"-{r['ap']['T']}" if r["ap"]["T"] else ""),
            "all_play_pct": round(r["ap_pct"], 3), "points_per_game": round(r["ppg"], 2),
            "last_3_avg": round(r["last3"], 2),
            "luck": round(rec["W"] + rec["T"] / 2 - r["ap_pct"] * rec["G"], 1),
            "toughest_loss": f"lost with the {ordinal(tl[0])}-highest score in week {tl[1]} ({tl[2]:.2f})" if tl else "",
            "through_week": now_w, "season": cur_lg["season"]})
write_csv("power_rankings.csv", power_rows)

# ================================================================ 10. rosters & roster ages (latest season)
today = datetime.now()


def age_of(info):
    bd = info.get("birth_date")
    if bd:
        try:
            b = datetime.strptime(bd, "%Y-%m-%d")
            return round((today - b).days / 365.25, 1)
        except ValueError:
            pass
    return info.get("age") or ""


cur_lg = latest   # rosters, picks and this-week views follow the newest league
cur_season_int = int(cur_lg["season"])
roster_rows = []
for rid, raw in db.execute("SELECT roster_id, raw FROM rosters WHERE league_id=?", (cur_lg["id"],)):
    r = json.loads(raw)
    uid = owner[cur_lg["id"]].get(rid)
    taxi, reserve, starters = set(r.get("taxi") or []), set(r.get("reserve") or []), set(r.get("starters") or [])
    for pid in r.get("players") or []:
        info_raw = db.execute("SELECT raw FROM players WHERE player_id=?", (pid,)).fetchone()
        info = json.loads(info_raw[0]) if info_raw else {}
        s, tot, wks = 0.0, 0.0, 0
        for when, holder_uid, pts, started in player_weeks.get(pid, []):
            if when[0] == cur_season_int and holder_uid == uid:
                tot += pts; wks += 1
                if started:
                    s += pts
        roster_rows.append({
            "manager": manager_name.get(uid, uid), "player": player_info.get(pid, (pid, ""))[0],
            "position": info.get("position") or player_info.get(pid, ("", ""))[1], "nfl_team": info.get("team") or "FA",
            "age": age_of(info), "years_exp": info.get("years_exp", ""),
            "slot": "taxi" if pid in taxi else "IR" if pid in reserve else "starter" if pid in starters else "bench",
            "season_started_points": round(s, 1), "season_total_points": round(tot, 1),
            "injury_status": info.get("injury_status") or "", "player_id": pid})
roster_rows.sort(key=lambda r: (r["manager"].lower(), "QB RB WR TE K DEF".find(r["position"] or "Z"),
                                -r["season_started_points"]))
write_csv("rosters.csv", roster_rows)

age_rows = []
for uid in current_uids:
    mine = [r for r in roster_rows if r["manager"] == manager_name.get(uid) and isinstance(r["age"], (int, float))]
    avg = lambda rows: round(sum(r["age"] for r in rows) / len(rows), 1) if rows else ""
    row = {"manager": manager_name.get(uid, uid), "players": len(mine), "avg_age": avg(mine),
           "avg_age_starters": avg([r for r in mine if r["slot"] == "starter"])}
    for pos in ("QB", "RB", "WR", "TE"):
        row[f"avg_age_{pos}"] = avg([r for r in mine if r["position"] == pos])
    # age of the players who actually produced: weighted by this season's started points
    wsum = sum(r["season_started_points"] for r in mine)
    row["production_weighted_age"] = round(sum(r["age"] * r["season_started_points"] for r in mine) / wsum, 1) if wsum else ""
    age_rows.append(row)
age_rows.sort(key=lambda r: r["avg_age"] or 99)
write_csv("roster_ages.csv", age_rows)

# ================================================================ 11. future draft picks
lg_settings = json.loads(db.execute("SELECT raw FROM leagues WHERE league_id=?", (cur_lg["id"],)).fetchone()[0])["settings"]
draft_rounds = lg_settings.get("draft_rounds") or 4
last_drafted = max((int(s) for (s,) in db.execute("SELECT season FROM drafts WHERE status='complete'")), default=cur_season_int)
traded_future = {(s, rnd, rid): own for s, rnd, rid, own in db.execute(
    "SELECT season, round, roster_id, owner_id FROM traded_picks WHERE league_id=?", (cur_lg["id"],))}
future_rows = []
for season in range(last_drafted + 1, last_drafted + 4):
    for rnd in range(1, draft_rounds + 1):
        for rid in sorted(owner[cur_lg["id"]]):
            own = traded_future.get((str(season), rnd, rid), rid)
            future_rows.append({"season": season, "round": rnd, "original_owner": who(cur_lg["id"], rid),
                                "current_owner": who(cur_lg["id"], own), "traded": "yes" if own != rid else ""})
write_csv("future_picks.csv", future_rows)

# ================================================================ 12. manager list
first_last = defaultdict(list)
for ms in manager_seasons:
    first_last[ms["manager_user_id"]].append(ms["season"])
manager_rows = [{"manager": manager_name.get(u, u), "status": status_of(u), "first_season": min(s), "last_season": max(s),
                 "current_team_name": team_name.get((cur_lg["id"], u), "") if u in current_uids else "",
                 "manager_user_id": u} for u, s in first_last.items()]
manager_rows.sort(key=lambda r: (r["status"], r["manager"].lower()))
write_csv("managers.csv", manager_rows)

# ================================================================ 13. outside data: values, projections, trending
import math      # noqa: E402
import random    # noqa: E402
from statistics import pstdev   # noqa: E402

has_table = lambda t: db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()

# ---- dynasty values (latest download)
values, value_trend, pick_values, values_date = {}, {}, {}, None
if has_table("player_values"):
    values_date = (db.execute("SELECT MAX(date) FROM player_values").fetchone() or [None])[0]
    for pid, v, t in db.execute("SELECT player_id, value, trend_30_day FROM player_values WHERE date=?", (values_date,)):
        values[pid], value_trend[pid] = v, t
    pick_values = dict(db.execute("SELECT name, value FROM pick_values WHERE date=(SELECT MAX(date) FROM pick_values)"))

# standing of each roster this season (1 = best) - used to guess early/mid/late for next year's picks
cur_order = sorted(owner[cur_lg["id"]].items(),
                   key=lambda x: (season_rec[(played_lg["season"], x[1])]["W"], season_rec[(played_lg["season"], x[1])]["PF"]),
                   reverse=True)
standing = {rid: i for i, (rid, _) in enumerate(cur_order, 1)}
n_teams = len(cur_order) or 10


def value_of_pick(season, rnd, orig_rid):
    season = int(season)
    base = f"{season} {ordinal(rnd)}"
    if season == last_drafted + 1 and orig_rid in standing:
        place = standing[orig_rid]
        tier = "Late" if place <= n_teams * 0.3 else "Early" if place > n_teams * 0.7 else "Mid"
        if f"{base} ({tier})" in pick_values:
            return pick_values[f"{base} ({tier})"], f"{base} ({tier})"
    return pick_values.get(base, 0), base


if values:
    for r in roster_rows:
        r["dynasty_value"] = values.get(r["player_id"], 0)
        r["value_trend_30_day"] = value_trend.get(r["player_id"], "")
    write_csv("rosters.csv", roster_rows)
    rid_of_name = {who(cur_lg["id"], rid): rid for rid in owner[cur_lg["id"]]}
    for r in future_rows:
        r["value"], r["value_as"] = value_of_pick(r["season"], r["round"], rid_of_name.get(r["original_owner"]))
    write_csv("future_picks.csv", future_rows)

team_values = []
if values:
    for uid in current_uids:
        name = manager_name.get(uid, uid)
        mine = [r for r in roster_rows if r["manager"] == name]
        pv = sum(r["dynasty_value"] for r in mine)
        kv = sum(r["value"] for r in future_rows if r["current_owner"] == name)
        top = max(mine, key=lambda r: r["dynasty_value"], default=None)
        row = {"manager": name, "player_value": pv, "pick_value": kv, "total_value": pv + kv}
        for pos in ("QB", "RB", "WR", "TE"):
            row[f"{pos}_value"] = sum(r["dynasty_value"] for r in mine if r["position"] == pos)
        row["most_valuable_player"] = f"{top['player']} ({top['dynasty_value']:,})" if top else ""
        team_values.append(row)
    team_values.sort(key=lambda r: r["total_value"], reverse=True)
    for i, r in enumerate(team_values, 1):
        r["rank"] = i
    write_csv("team_values.csv", team_values)

# ---- trades judged by today's dynasty value
if values:
    by_id = {r["trade_id"]: r for r in trade_results}
    value_net = defaultdict(float)
    for tid, lid, raw in db.execute(
            "SELECT transaction_id, league_id, raw FROM transactions WHERE type='trade' AND status='complete'"):
        row = by_id.get(tid)
        if not row:
            continue
        t = json.loads(raw)
        side_vals = []
        for rid in t.get("roster_ids") or []:
            v = sum(values.get(pid, 0) for pid, to in (t.get("adds") or {}).items() if to == rid)
            for dp in t.get("draft_picks") or []:
                if dp.get("owner_id") == rid:
                    pid = drafted_pid.get((str(dp["season"]), dp["round"], dp["roster_id"]))
                    v += values.get(pid, 0) if pid else value_of_pick(dp["season"], dp["round"], dp["roster_id"])[0]
            side_vals.append((owner[lid].get(rid), v))
        for i, (uid, v) in enumerate(side_vals[:3], 1):
            row[f"manager_{i}_value_now"] = v
        for uid, v in side_vals:
            value_net[uid] += v - max((o for u, o in side_vals if u != uid), default=0)
        ranked = sorted(side_vals, key=lambda x: x[1], reverse=True)
        if len(ranked) >= 2:
            gap = ranked[0][1] - ranked[1][1]
            row["value_verdict"] = "even" if gap < max(500, 0.1 * ranked[0][1]) else \
                f"{manager_name.get(ranked[0][0], '?')} ahead"
            row["value_gap_now"] = gap
    cols = []
    for r in trade_results:
        cols += [c for c in r if c not in cols]
    trade_results = [{c: r.get(c, "") for c in cols} for r in trade_results]
    write_csv("trade_results.csv", trade_results)
    for r in trade_summary:
        uid = next((u for u, n in manager_name.items() if n == r["manager"]), None)
        r["net_value_now"] = round(value_net.get(uid, 0))
    write_csv("trade_results_by_manager.csv", trade_summary)

# ---- projections for the season in progress
proj = {}
if has_table("projections"):
    for week, pid, pts in db.execute("SELECT week, player_id, points FROM projections WHERE season=?", (cur_lg["season"],)):
        proj[(week, pid)] = pts
# only weeks still to come: not ones already scored, and nothing after the league's final
fantasy_final = cur_lg["playoff_start"] + math.ceil(math.log2(lg_settings.get("playoff_teams") or 4)) - 1
proj_weeks = sorted({w for w, _ in proj if cur_lg["last_week"] < w <= fantasy_final})
positions = lg_settings and json.loads(db.execute("SELECT raw FROM leagues WHERE league_id=?",
                                                  (cur_lg["id"],)).fetchone()[0]).get("roster_positions") or []
# ---- a normal week's points for each rostered player, for the trade calculator: the average of his upcoming projections,
# or his average game this season when he has none (injured, or the season is over). On week 15, projections were the closer guess.
played = defaultdict(list)
if has_table("weekly_stats"):
    for pid, pts, snaps in db.execute("SELECT player_id, points, snaps FROM weekly_stats WHERE season=?", (played_lg["season"],)):
        if snaps:
            played[pid].append(pts or 0)
for r in roster_rows:
    ahead, past = [proj[(w, r["player_id"])] for w in proj_weeks if proj.get((w, r["player_id"]))], played[r["player_id"]]
    r["week_points"] = round(sum(ahead) / len(ahead), 1) if ahead else round(sum(past) / len(past), 1) if past else ""
    r["points_from"] = "projection" if ahead else "season" if past else ""
write_csv("rosters.csv", roster_rows)
SLOT_OK = {"QB": {"QB"}, "RB": {"RB"}, "WR": {"WR"}, "TE": {"TE"}, "K": {"K"}, "DEF": {"DEF"},
           "FLEX": {"RB", "WR", "TE"}, "WRRB_FLEX": {"RB", "WR"}, "REC_FLEX": {"WR", "TE"},
           "SUPER_FLEX": {"QB", "RB", "WR", "TE"}}
slots = sorted([p for p in positions if p in SLOT_OK], key=lambda s: len(SLOT_OK[s]))   # strictest first
pos_of = {r["player_id"]: r["position"] for r in roster_rows}
roster_pool = defaultdict(list)   # uid -> players who can be started (not taxi / IR)
for r in roster_rows:
    if r["slot"] not in ("taxi", "IR"):
        uid = next((u for u in current_uids if manager_name.get(u) == r["manager"]), None)
        roster_pool[uid].append(r["player_id"])


def best_lineup(uid, week):
    pool = sorted(roster_pool[uid], key=lambda p: proj.get((week, p), 0), reverse=True)
    used, lineup = set(), []
    for s in slots:
        pick = next((p for p in pool if p not in used and pos_of.get(p) in SLOT_OK[s]), None)
        if pick:
            used.add(pick)
            lineup.append((s, pick))
    return lineup


lineup_pts = lambda lineup, week: sum(proj.get((week, p), 0) for _, p in lineup)

# score spread (how much a team's weekly score swings) from this season's finished weeks
team_sd = {}
for uid in current_uids:
    scores = [p for (s, w), teams in weekly.items() if s == cur_lg["season"] for u, p in teams if u == uid]
    team_sd[uid] = pstdev(scores) if len(scores) >= 4 else 25.0
win_prob = lambda pa, pb, sa, sb: 0.5 * (1 + math.erf((pa - pb) / math.sqrt(2 * (sa * sa + sb * sb))))

matchup_rows, lineup_rows, odds_rows = [], [], []
season_live = cur_lg["status"] != "complete"
if proj_weeks and season_live:
    this_week = proj_weeks[0]
    nfl_team = dict(db.execute("SELECT player_id, team FROM players"))
    rows_this_week = [(rid, mid, pts, json.loads(raw)) for rid, mid, pts, raw in db.execute(
        "SELECT roster_id, matchup_id, points, raw FROM matchups WHERE league_id=? AND week=?",
        (cur_lg["id"], this_week))]
    # An NFL team "has played" once any of its players has points this week (in any roster here).
    # Those players' points are final-ish; everyone else still has their projection to come.
    played_teams = {nfl_team.get(pid) for _, _, _, m in rows_this_week
                    for pid, p in (m.get("players_points") or {}).items() if p}
    played_teams.discard(None)
    has_played = lambda pid: nfl_team.get(pid) in played_teams
    injury = {pid: st for pid, st in db.execute(
        "SELECT player_id, json_extract(raw, '$.injury_status') FROM players") if st}
    BAD_STATUS = {"Out", "IR", "Sus", "Suspended", "PUP", "NA", "DNR", "COV"}   # won't play
    RISKY_STATUS = {"Doubtful", "Questionable"}                         # might not play
    start_slots = [p for p in positions if p in SLOT_OK]   # lineup slots in Sleeper's order

    ps = cur_lg["playoff_start"]
    # the playoff bracket (Sleeper fills in teams as the season goes)
    bracket = defaultdict(list)
    if has_table("brackets"):
        for kind, rnd, mno, raw in db.execute(
                "SELECT bracket, round, match_id, raw FROM brackets WHERE league_id=? ORDER BY round, match_id",
                (cur_lg["id"],)):
            bracket[kind].append(json.loads(raw))
    n_rounds = max((b["r"] for b in bracket["winners"]), default=0)

    teams_by_rid = {}
    for rid, mid, pts, m in rows_this_week:
        uid = owner[cur_lg["id"]].get(rid)
        starters = [p for p in (m.get("starters") or []) if p and p != "0"]
        pp = m.get("players_points") or {}
        live = sum(pp.get(p, 0) or 0 for p in starters if has_played(p))
        to_come = sum(proj.get((this_week, p), 0) for p in starters if not has_played(p))
        pregame = sum(proj.get((this_week, p), 0) for p in starters)
        teams_by_rid[rid] = {"uid": uid, "rid": rid, "mid": mid, "pregame": pregame, "live": live,
                             "to_come": to_come, "expected": live + to_come, "starters": m.get("starters") or [],
                             "empty_slots": sum(1 for p in (m.get("starters") or []) if not p or p == "0"),
                             # remaining score swing shrinks as fewer projected points are left to play
                             "sd": team_sd[uid] * math.sqrt(to_come / pregame) if pregame else 0.0}
    # pair teams up: regular season by matchup id; playoff weeks by the bracket
    pairs = []   # (label, team_a, team_b)
    if this_week >= ps and bracket["winners"]:
        rnd = this_week - ps + 1
        for kind in ("winners", "losers"):
            for b in bracket[kind]:
                if b["r"] == rnd and b.get("t1") in teams_by_rid and b.get("t2") in teams_by_rid:
                    if kind == "winners":
                        label = ("Championship" if b.get("p") == 1 else f"{b['p']}rd place game" if b.get("p") == 3
                                 else f"{b['p']}th place game" if b.get("p") else
                                 "Semifinal" if rnd == n_rounds - 1 else f"Playoffs round {rnd}")
                    else:
                        label = "Consolation"
                    pairs.append((label, teams_by_rid[b["t1"]], teams_by_rid[b["t2"]]))
    else:
        by_mid = defaultdict(list)
        for t in teams_by_rid.values():
            by_mid[t["mid"]].append(t)
        pairs = [("Regular season", *ts) for mid, ts in sorted(by_mid.items(), key=lambda x: x[0] or 0)
                 if mid is not None and len(ts) == 2]
    by_m = {i: [a, b] for i, (_, a, b) in enumerate(pairs)}
    for i, (label, a, b) in enumerate(pairs):
        mid = i + 1
        if a["sd"] or b["sd"]:
            pa = win_prob(a["expected"], b["expected"], a["sd"], b["sd"])
        else:
            pa = 1.0 if a["expected"] > b["expected"] else 0.0 if a["expected"] < b["expected"] else 0.5
        matchup_rows.append({"week": this_week, "matchup": mid, "game": label,
                             "team_a": manager_name.get(a["uid"]), "team_a_projected": round(a["expected"], 1),
                             "team_a_live_points": round(a["live"], 2), "team_a_still_to_play": round(a["to_come"], 1),
                             "team_a_pregame_projection": round(a["pregame"], 1), "team_a_win_pct": round(pa * 100, 1),
                             "team_b": manager_name.get(b["uid"]), "team_b_projected": round(b["expected"], 1),
                             "team_b_live_points": round(b["live"], 2), "team_b_still_to_play": round(b["to_come"], 1),
                             "team_b_pregame_projection": round(b["pregame"], 1), "team_b_win_pct": round((1 - pa) * 100, 1)})
        # lineup help: only players who haven't played yet can be moved
        for t in (a, b):
            lineup = list(t["starters"])
            # warnings: empty slots, injured/out starters, starters with no projection (bye week or inactive)
            warn = []
            if t["empty_slots"]:
                warn.append(f"{t['empty_slots']} empty starting slot" + ("s" if t["empty_slots"] > 1 else ""))
            for p in lineup:
                if not p or p == "0" or has_played(p):
                    continue
                st = injury.get(p)
                if st in BAD_STATUS:
                    warn.append(f"{player(p)} is {st}")
                elif st in RISKY_STATUS:
                    warn.append(f"{player(p)} is {st}")
                elif (this_week, p) not in proj:
                    warn.append(f"{player(p)} has no projection (bye week or not playing)")
            bench = [p for p in roster_pool[t["uid"]] if p not in lineup and not has_played(p)
                     and injury.get(p) not in BAD_STATUS]
            swaps, gain = [], 0.0
            for i, p in enumerate(lineup):
                if i >= len(start_slots) or (p and p != "0" and has_played(p)):
                    continue
                cur_pts = proj.get((this_week, p), 0) if p and p != "0" and injury.get(p) not in BAD_STATUS else 0
                options_ = [q for q in bench if pos_of.get(q) in SLOT_OK[start_slots[i]]
                            and proj.get((this_week, q), 0) > cur_pts + 0.5]
                if options_:
                    q = max(options_, key=lambda x: proj.get((this_week, x), 0))
                    bench.remove(q)
                    if p and p != "0" and injury.get(p) not in BAD_STATUS:   # an Out player can't fill another slot
                        bench.append(p)
                    gain += proj.get((this_week, q), 0) - cur_pts
                    swaps.append(f"Start {player(q)} ({proj.get((this_week, q), 0):.1f}) over "
                                 + (f"{player(p)} ({cur_pts:.1f})" if p and p != "0" else "an empty slot"))
                    lineup[i] = q
            lineup_rows.append({"week": this_week, "manager": manager_name.get(t["uid"]),
                                "current_lineup_projected": round(t["expected"], 1),
                                "best_lineup_projected": round(t["expected"] + gain, 1),
                                "possible_gain": round(gain, 1),
                                "warnings": "; ".join(warn),
                                "suggested_changes": "; ".join(swaps) or "lineup is already optimal"})
    write_csv("matchups_this_week.csv", matchup_rows)
    write_csv("lineup_help.csv", lineup_rows)

    # ---- playoff & title odds: simulate the rest of the season 10,000 times
    n_playoff = (lg_settings.get("playoff_teams") or 4)
    remaining = defaultdict(list)
    for week, rid, mid in db.execute(
            "SELECT week, roster_id, matchup_id FROM matchups WHERE league_id=? AND week>? AND week<?",
            (cur_lg["id"], cur_lg["last_week"], ps)):
        remaining[(week, mid)].append(owner[cur_lg["id"]].get(rid))
    avg_pts = {u: season_rec[(cur_lg["season"], u)]["PF"] / max(season_rec[(cur_lg["season"], u)]["G"], 1)
               for u in current_uids}
    exp = {}
    for u in current_uids:
        for w in range(cur_lg["last_week"] + 1, ps + max(n_rounds, 3)):
            exp[(u, w)] = lineup_pts(best_lineup(u, w), w) if w in proj_weeks else avg_pts[u]
    # for this week: points already scored + projections still to come, with a smaller swing
    week_sd = {}
    for m in by_m.values():
        for t in m:
            exp[(t["uid"], this_week)] = t["expected"]
            week_sd[(t["uid"], this_week)] = t["sd"]
    rng = random.Random(42)
    sims = 10000
    score = lambda u, w: rng.gauss(exp.get((u, w), avg_pts.get(u, 100)), week_sd.get((u, w), team_sd.get(u, 25.0)))
    regular_done = cur_lg["last_week"] >= ps - 1
    if regular_done and bracket["winners"]:
        # Regular season is over: play out Sleeper's actual bracket (finished games keep their real winner)
        rid2uid = owner[cur_lg["id"]]
        uid2rid = {u: r for r, u in rid2uid.items()}
        final_m = next((b["m"] for b in bracket["winners"] if b.get("p") == 1), None)
        in_bracket = {b[k] for b in bracket["winners"] for k in ("t1", "t2") if b.get(k)}
        made_final, title = Counter(), Counter()
        for _ in range(sims):
            res = {}
            for b in sorted(bracket["winners"], key=lambda b: (b["r"], b["m"])):
                sides = []
                for k in ("t1", "t2"):
                    src = b.get(k + "_from") or {}
                    sides.append(b.get(k) or (res.get(src["w"], (None, None))[0] if "w" in src else
                                              res.get(src["l"], (None, None))[1] if "l" in src else None))
                t1, t2 = sides
                if t1 is None or t2 is None:
                    continue
                if b.get("w"):
                    w_ = b["w"]
                else:
                    wk = ps + b["r"] - 1
                    w_ = t1 if score(rid2uid.get(t1), wk) > score(rid2uid.get(t2), wk) else t2
                res[b["m"]] = (w_, t2 if w_ == t1 else t1)
                if b["m"] == final_m:
                    made_final[t1] += 1
                    made_final[t2] += 1
            if final_m in res:
                title[res[final_m][0]] += 1
        for u in current_uids:
            rec, rid = season_rec[(cur_lg["season"], u)], uid2rid.get(u)
            t_pct = round(title[rid] / sims * 100, 1)
            odds_rows.append({"manager": manager_name.get(u),
                              "record": f"{rec['W']}-{rec['L']}" + (f"-{rec['T']}" if rec["T"] else ""),
                              "status": ("in the hunt" if t_pct > 0 else "eliminated") if rid in in_bracket else "missed playoffs",
                              "playoff_pct": 100.0 if rid in in_bracket else 0.0,
                              "final_pct": round(made_final[rid] / sims * 100, 1), "title_pct": t_pct})
        odds_rows.sort(key=lambda r: (r["title_pct"], r["final_pct"], r["playoff_pct"]), reverse=True)
    elif cur_lg["last_week"] < ps and n_playoff in (4, 6, 8):
        made, title, top_seed, bye, wins_total = Counter(), Counter(), Counter(), Counter(), Counter()
        for _ in range(sims):
            W = {u: season_rec[(cur_lg["season"], u)]["W"] + season_rec[(cur_lg["season"], u)]["T"] / 2 for u in current_uids}
            PF = {u: season_rec[(cur_lg["season"], u)]["PF"] for u in current_uids}
            for (w, _), pair in remaining.items():
                if len(pair) != 2:
                    continue
                sa, sb = score(pair[0], w), score(pair[1], w)
                PF[pair[0]] += sa; PF[pair[1]] += sb
                W[pair[0] if sa > sb else pair[1]] += 1
            seeds = sorted(current_uids, key=lambda u: (W[u], PF[u]), reverse=True)[:n_playoff]
            for u in current_uids:
                wins_total[u] += W[u]
            for u in seeds:
                made[u] += 1
            top_seed[seeds[0]] += 1
            game = lambda x, y, w: x if score(x, w) > score(y, w) else y
            if n_playoff == 4:
                f1, f2 = game(seeds[0], seeds[3], ps), game(seeds[1], seeds[2], ps)
                title[game(f1, f2, ps + 1)] += 1
            elif n_playoff == 8:
                r1 = [game(seeds[i], seeds[7 - i], ps) for i in range(4)]
                r2 = [game(r1[0], r1[3], ps + 1), game(r1[1], r1[2], ps + 1)]
                title[game(r2[0], r2[1], ps + 2)] += 1
            else:   # 6 teams: top 2 get byes
                bye[seeds[0]] += 1; bye[seeds[1]] += 1
                w3, w4 = game(seeds[2], seeds[5], ps), game(seeds[3], seeds[4], ps)
                low, high = sorted([w3, w4], key=lambda u: seeds.index(u), reverse=True)
                s1, s2 = game(seeds[0], low, ps + 1), game(seeds[1], high, ps + 1)
                title[game(s1, s2, ps + 2)] += 1
        for u in current_uids:
            rec = season_rec[(cur_lg["season"], u)]
            row = {"manager": manager_name.get(u), "record": f"{rec['W']}-{rec['L']}" + (f"-{rec['T']}" if rec["T"] else ""),
                   "projected_wins": round(wins_total[u] / sims, 1), "playoff_pct": round(made[u] / sims * 100, 1),
                   "top_seed_pct": round(top_seed[u] / sims * 100, 1)}
            if n_playoff == 6:
                row["bye_pct"] = round(bye[u] / sims * 100, 1)
            row["title_pct"] = round(title[u] / sims * 100, 1)
            odds_rows.append(row)
        odds_rows.sort(key=lambda r: (r["title_pct"], r["playoff_pct"]), reverse=True)
write_csv("playoff_odds.csv", odds_rows)

# ---- waiver tips from trending players
tips, drops = [], []
if has_table("trending"):
    tdate = (db.execute("SELECT MAX(date) FROM trending").fetchone() or [None])[0]
    rostered = {r["player_id"]: r["manager"] for r in roster_rows}
    nxt = proj_weeks[0] if proj_weeks else None
    for kind, pid, cnt in db.execute("SELECT kind, player_id, count FROM trending WHERE date=? ORDER BY count DESC", (tdate,)):
        name, pos = player_info.get(pid, (pid, ""))
        row = {"player": name, "position": pos, "nfl_team": "", "times_" + ("added" if kind == "add" else "dropped"): cnt,
               "projected_this_week": proj.get((nxt, pid), "") if nxt else "", "dynasty_value": values.get(pid, "")}
        info = db.execute("SELECT team FROM players WHERE player_id=?", (pid,)).fetchone()
        row["nfl_team"] = (info[0] if info else "") or "FA"
        usable = set().union(*(SLOT_OK[s] for s in slots)) if slots else {"QB", "RB", "WR", "TE"}
        if pos not in usable:
            continue   # e.g. kickers/defenses in a league that doesn't start them
        if kind == "add" and pid not in rostered:
            tips.append(row)
        elif kind == "drop" and pid in rostered:
            drops.append({"manager": rostered[pid], **row})
write_csv("waiver_tips.csv", tips)
write_csv("trending_drops_on_rosters.csv", drops)

# ================================================================ 14. market vs experts
# Market = FantasyCalc (real trades). Experts = FantasyPros dynasty consensus rankings (via DynastyProcess).
# To compare them on one scale, an expert rank is turned into the market value of the player AT THAT RANK:
# if experts rank someone 15th overall, his expert value = the market's 15th-highest player value.
expert_value, expert_date, signals = {}, None, []
if values and has_table("expert_values"):
    expert_date = (db.execute("SELECT MAX(date) FROM expert_values").fetchone() or [None])[0]
    curve = sorted(values.values(), reverse=True)

    def value_at_rank(rank):
        i = max(rank - 1, 0)
        lo = int(i)
        if lo >= len(curve) - 1:
            return curve[-1] if curve else 0
        return round(curve[lo] + (curve[lo + 1] - curve[lo]) * (i - lo))

    for pid, ecr in db.execute("SELECT player_id, ecr FROM expert_values WHERE date=?", (expert_date,)):
        expert_value[pid] = value_at_rank(ecr)
    pick_ecr = dict(db.execute("SELECT name, ecr FROM expert_pick_values WHERE date=?", (expert_date,)))
    dp_years = sorted({int(n.split()[0]) for n in pick_ecr if n[:4].isdigit()})

    def expert_pick(season, rnd, orig_rid):
        if not dp_years:
            return 0
        # DynastyProcess labels its upcoming draft one year differently, so line years up in order
        dy = dp_years[0] + (int(season) - (last_drafted + 1))
        if dy == dp_years[0] and orig_rid in standing:
            slot = n_teams - standing[orig_rid] + 1               # worst record picks first
            s12 = round(1 + (slot - 1) * 11 / max(n_teams - 1, 1))   # their slots are for 12 teams
            ecr = pick_ecr.get(f"{dy} Pick {rnd}.{s12:02d}")
        else:
            ecr = pick_ecr.get(f"{dy} {ordinal(rnd)}")
        return value_at_rank(ecr) if ecr else 0

    blend = lambda m, e: round((m + e) / 2) if m and e else (m or e or 0)
    for r in roster_rows:
        m, e = r.get("dynasty_value", 0), expert_value.get(r["player_id"], 0)
        r["expert_value"], r["blend_value"] = e, blend(m, e)
        r["market_vs_expert_pct"] = round((e - m) / m * 100) if m and e else ""
    write_csv("rosters.csv", roster_rows)
    for r in future_rows:
        r["expert_value"] = expert_pick(r["season"], r["round"], rid_of_name.get(r["original_owner"]))
        r["blend_value"] = blend(r.get("value", 0), r["expert_value"])
    write_csv("future_picks.csv", future_rows)
    for tv in team_values:
        mine = [r for r in roster_rows if r["manager"] == tv["manager"]]
        picks_ = [r for r in future_rows if r["current_owner"] == tv["manager"]]
        tv["expert_total"] = sum(r["expert_value"] for r in mine) + sum(r["expert_value"] for r in picks_)
        tv["blend_total"] = sum(r["blend_value"] for r in mine) + sum(r["blend_value"] for r in picks_)
        tv["expert_player_value"] = sum(r["expert_value"] for r in mine)
        tv["expert_pick_value"] = sum(r["expert_value"] for r in picks_)
        tv["blend_player_value"] = sum(r["blend_value"] for r in mine)
        tv["blend_pick_value"] = sum(r["blend_value"] for r in picks_)
    for key in ("expert_total", "blend_total"):
        for i, tv in enumerate(sorted(team_values, key=lambda r: r[key], reverse=True), 1):
            tv[key.replace("_total", "_rank")] = i
    write_csv("team_values.csv", team_values)

    # buy-low / sell-high: rostered players where experts and the market disagree a lot
    for r in roster_rows:
        m, e = r.get("dynasty_value", 0), r["expert_value"]
        if not m or not e or max(m, e) < 1500:
            continue
        gap = (e - m) / m
        if abs(gap) >= 0.2:
            signals.append({"manager": r["manager"], "player": r["player"], "position": r["position"],
                            "injury_status": r["injury_status"], "player_id": r["player_id"], "age": r["age"], "market_value": m, "expert_value": e, "gap_pct": round(gap * 100),
                            "signal": "buy low (experts higher)" if gap > 0 else "sell high (market higher)"})
    signals.sort(key=lambda s: abs(s["gap_pct"]), reverse=True)
write_csv("market_vs_experts.csv", signals)

# ================================================================ 15. value trends
# Movers: FantasyCalc's own 30-day change for every rostered player (available right away).
# History: each team's player value on every day we've saved values (builds up a day at a time;
# uses today's rosters, so it shows how the players a team has NOW have risen or fallen).
movers, value_history = [], []
if values:
    for r in roster_rows:
        t = r.get("value_trend_30_day")
        if t in ("", None) or not r.get("dynasty_value"):
            continue
        t = int(t)
        before = r["dynasty_value"] - t
        if abs(t) >= 150:
            movers.append({"manager": r["manager"], "player": r["player"], "position": r["position"], "age": r["age"],
                           "value_now": r["dynasty_value"], "change_30_days": t,
                           "change_pct": round(t / before * 100) if before > 0 else ""})
    movers.sort(key=lambda m: m["change_30_days"], reverse=True)
    roster_of = defaultdict(set)
    for r in roster_rows:
        roster_of[r["manager"]].add(r["player_id"])
    for d, in db.execute("SELECT DISTINCT date FROM player_values ORDER BY date"):
        day = dict(db.execute("SELECT player_id, value FROM player_values WHERE date=?", (d,)))
        row = {"date": d}
        for m, pids in roster_of.items():
            row[m] = sum(day.get(p, 0) for p in pids)
        value_history.append(row)
write_csv("value_movers.csv", movers)
write_csv("team_value_history.csv", value_history)

# ================================================================ 16. trade finder
# For each team: where it's deep and where it's thin (starter-quality value vs the rest of the league),
# then 1-for-1 and 2-for-1 deals that send depth from a deep spot to a team that's thin there, and back,
# with values within 12% of each other.
STAR = 1.25   # the best player in a deal counts extra; keep it equal to STAR in dashboard.py
trade_ideas = []
if values and roster_rows:
    vkey = "blend_value" if expert_value else "dynasty_value"
    need = Counter(p for p in positions if p in ("QB", "RB", "WR", "TE"))
    flex_n = sum(1 for p in positions if p in ("FLEX", "WRRB_FLEX", "REC_FLEX", "SUPER_FLEX"))
    by_team = defaultdict(lambda: defaultdict(list))
    for r in roster_rows:
        if r["position"] in need and r[vkey]:
            by_team[r["manager"]][r["position"]].append(r)
    for t in by_team.values():
        for lst in t.values():
            lst.sort(key=lambda r: r[vkey], reverse=True)
    teams_ = list(by_team)
    # starter strength per position: top N players (+ half the flex slots for RB/WR)
    def starters_n(pos):
        return need[pos] + (flex_n // 2 if pos in ("RB", "WR") else 0)
    strength = {m: {pos: sum(r[vkey] for r in by_team[m][pos][:starters_n(pos)]) for pos in need} for m in teams_}
    rank = {pos: {m: i for i, m in enumerate(sorted(teams_, key=lambda m: strength[m][pos], reverse=True), 1)} for pos in need}
    # "a is deeper than b at pos": a ranks at least 3 spots better than b at that position
    better = lambda a, b, pos: rank[pos][a] + 3 <= rank[pos][b]

    def spare(m, pos):
        """players a team could move without hurting its starting lineup much: beyond its starters"""
        return [r for r in by_team[m][pos][starters_n(pos) - 1:] if r[vkey] >= 1000]

    seen = set()
    for a in teams_:
        for b in teams_:
            if a == b:
                continue
            for pa in need:      # a sends pa (a deep, b thin)
                if not better(a, b, pa):
                    continue
                for pb in need:  # b sends pb (b deep, a thin)
                    if pb == pa or not better(b, a, pb):
                        continue
                    for ga in spare(a, pa):
                        for gb in spare(b, pb):
                            va, vb = ga[vkey], gb[vkey]
                            gap = abs(va - vb) / max(va, vb)
                            if gap <= 0.12:
                                key = (a, b, ga["player_id"], gb["player_id"])
                                if key not in seen:
                                    seen.add(key)
                                    trade_ideas.append({
                                        "manager": a, "partner": b, "you_give": f"{ga['player']} ({pa})",
                                        "you_get": f"{gb['player']} ({pb})", "give_value": va, "get_value": vb,
                                        "give_ids": ga["player_id"], "get_ids": gb["player_id"], "gap_pct": round(gap * 100),
                                        "why": f"You're {ordinal(rank[pa][a])} at {pa} and {ordinal(rank[pb][a])} at {pb}; "
                                               f"{b} is {ordinal(rank[pa][b])} at {pa} and {ordinal(rank[pb][b])} at {pb}."})
                    # 2-for-1: two depth pieces for one better player
                    sp = spare(a, pa)
                    for i in range(len(sp)):
                        for j in range(i + 1, len(sp)):
                            v2 = sp[i][vkey] + sp[j][vkey]
                            star2 = (sp[i][vkey] ** STAR + sp[j][vkey] ** STAR) ** (1 / STAR)   # what the pair really counts for
                            for gb in by_team[b][pb][:starters_n(pb) + 1]:
                                vb = gb[vkey]
                                if vb <= max(sp[i][vkey], sp[j][vkey]) * 1.3:
                                    continue
                                gap = abs(star2 - vb) / max(star2, vb)
                                if gap <= 0.12:
                                    trade_ideas.append({
                                        "manager": a, "partner": b,
                                        "you_give": f"{sp[i]['player']} + {sp[j]['player']} ({pa})",
                                        "you_get": f"{gb['player']} ({pb})", "give_value": v2, "get_value": vb,
                                        "give_ids": f"{sp[i]['player_id']} {sp[j]['player_id']}", "get_ids": gb["player_id"], "gap_pct": round(gap * 100),
                                        "why": f"Consolidate {pa} depth into a better {pb}: you're {ordinal(rank[pb][a])} at {pb}, "
                                               f"{b} is {ordinal(rank[pa][b])} at {pa}."})
    # keep it readable: best few per manager-partner pair, closest values first
    trade_ideas.sort(key=lambda t: (t["manager"], t["gap_pct"], -t["get_value"]))
    per_pair, kept = Counter(), []
    for t in trade_ideas:
        if per_pair[(t["manager"], t["partner"])] < 3:
            per_pair[(t["manager"], t["partner"])] += 1
            kept.append(t)
    trade_ideas = kept
write_csv("trade_ideas.csv", trade_ideas)

# ================================================================ 17. weekly recap (last finished week)
recap_rows, recap_week = [], None
rl = played_lg
fin_week = min(rl["last_week"], 18)
if fin_week:
    recap_week = fin_week
    ppos = dict(db.execute("SELECT player_id, position FROM players"))
    lg_pos = json.loads(db.execute("SELECT raw FROM leagues WHERE league_id=?", (rl["id"],)).fetchone()[0]).get("roster_positions") or []
    lg_slots = sorted([p for p in lg_pos if p in SLOT_OK], key=lambda s: len(SLOT_OK[s]))
    wk = []
    for rid, mid, pts, raw in db.execute("SELECT roster_id, matchup_id, points, raw FROM matchups WHERE league_id=? AND week=?",
                                         (rl["id"], fin_week)):
        m = json.loads(raw)
        pp = m.get("players_points") or {}
        starters = [p for p in (m.get("starters") or []) if p and p != "0"]
        pool = sorted((m.get("players") or []), key=lambda p: pp.get(p, 0) or 0, reverse=True)
        used, best = set(), 0.0
        for s in lg_slots:   # best possible lineup with hindsight
            pick = next((p for p in pool if p not in used and ppos.get(p) in SLOT_OK[s]), None)
            if pick:
                used.add(pick)
                best += pp.get(pick, 0) or 0
        top_p = max(starters, key=lambda p: pp.get(p, 0) or 0, default=None)
        bench_best = max((p for p in (m.get("players") or []) if p not in starters), key=lambda p: pp.get(p, 0) or 0, default=None)
        wk.append({"uid": owner[rl["id"]].get(rid), "mid": mid, "pts": pts or 0, "best": best,
                   "top": top_p, "top_pts": pp.get(top_p, 0) if top_p else 0,
                   "bench": bench_best, "bench_pts": pp.get(bench_best, 0) if bench_best else 0})
    if wk and any(t["pts"] for t in wk):
        nm = lambda t: manager_name.get(t["uid"], "?")
        median = sorted(t["pts"] for t in wk)[len(wk) // 2]
        games_ = defaultdict(list)
        for t in wk:
            if t["mid"] is not None:
                games_[t["mid"]].append(t)
        games_ = [sorted(g, key=lambda t: t["pts"], reverse=True) for g in games_.values() if len(g) == 2]
        add = lambda award, who, detail: recap_rows.append({"week": fin_week, "season": rl["season"],
                                                            "award": award, "manager": who, "detail": detail})
        hi, lo = max(wk, key=lambda t: t["pts"]), min(wk, key=lambda t: t["pts"])
        add("Top score", nm(hi), f"{hi['pts']:.2f} points")
        add("Lowest score", nm(lo), f"{lo['pts']:.2f} points")
        if games_:
            blow = max(games_, key=lambda g: g[0]["pts"] - g[1]["pts"])
            close = min(games_, key=lambda g: g[0]["pts"] - g[1]["pts"])
            add("Biggest blowout", nm(blow[0]), f"beat {nm(blow[1])} by {blow[0]['pts'] - blow[1]['pts']:.2f}")
            add("Closest game", nm(close[0]), f"edged {nm(close[1])} by {close[0]['pts'] - close[1]['pts']:.2f}")
            lucky = min((g for g in games_), key=lambda g: g[0]["pts"])
            if lucky[0]["pts"] < median:
                add("Luckiest win", nm(lucky[0]), f"won with just {lucky[0]['pts']:.2f} (league median {median:.2f})")
            unlucky = max((g for g in games_), key=lambda g: g[1]["pts"])
            if unlucky[1]["pts"] > median:
                add("Unluckiest loss", nm(unlucky[1]), f"lost with {unlucky[1]['pts']:.2f} - would have beaten most teams")
        star = max(wk, key=lambda t: t["top_pts"])
        if star["top"]:
            add("Player of the week", nm(star), f"{player(star['top'])} scored {star['top_pts']:.2f}")
        benchy = max(wk, key=lambda t: t["best"] - t["pts"])
        add("Points left on the bench", nm(benchy),
            f"{benchy['best'] - benchy['pts']:.2f} points short of their best lineup"
            + (f" ({player(benchy['bench'])} sat with {benchy['bench_pts']:.2f})" if benchy["bench"] else ""))
        perfect = [t for t in wk if t["best"] and t["best"] - t["pts"] < 0.01]
        if perfect:
            add("Perfect lineup", ", ".join(nm(t) for t in perfect), "started the best possible lineup")
        # best pickup: a waiver/free agent add in the last 3 weeks with the most points this week
        recent = {}
        for tid, raw in db.execute("SELECT transaction_id, raw FROM transactions WHERE league_id=? AND type IN ('waiver','free_agent') "
                                   "AND status='complete'", (rl["id"],)):
            t = json.loads(raw)
            if fin_week - 2 <= (t.get("leg") or 0) <= fin_week:
                for pid, to in (t.get("adds") or {}).items():
                    recent[pid] = owner[rl["id"]].get(to)
        pts_of = {}
        for raw, in db.execute("SELECT raw FROM matchups WHERE league_id=? AND week=?", (rl["id"], fin_week)):
            m = json.loads(raw)
            for p in m.get("starters") or []:
                pts_of[p] = (m.get("players_points") or {}).get(p, 0) or 0
        best_add = max((p for p in recent if p in pts_of), key=lambda p: pts_of[p], default=None)
        if best_add and pts_of[best_add] > 0:
            add("Best pickup", manager_name.get(recent[best_add], "?"),
                f"{player(best_add)} scored {pts_of[best_add]:.2f} as a starter after being added")
write_csv("weekly_recap.csv", recap_rows)

# ================================================================ 18. free agents
# Everyone unclaimed in the league who is worth a look, compared with YOUR roster (MY_USER_ID).
fa_rows, drop_rows, faab_rows = [], [], []
if roster_rows and cur_lg["id"] == latest["id"]:
    lg_raw = json.loads(db.execute("SELECT raw FROM leagues WHERE league_id=?", (cur_lg["id"],)).fetchone()[0])
    fa_week = proj_weeks[0] if proj_weeks else None
    fa_next = fa_week + 1 if fa_week and fa_week + 1 in proj_weeks else None
    fa_pos = set().union(*(SLOT_OK[s] for s in slots)) & {"QB", "RB", "WR", "TE"} if slots else {"QB", "RB", "WR", "TE"}
    NO_PLAY = {"Out", "IR", "Suspended", "PUP", "NA", "DNR", "COV"}
    adds_24h = dict(db.execute("SELECT player_id, count FROM trending WHERE kind='add' AND date=(SELECT MAX(date) FROM trending)")) \
        if has_table("trending") else {}
    opponent_of = dict(db.execute("SELECT player_id, opponent FROM projections WHERE season=? AND week=?",
                                  (cur_lg["season"], fa_week))) if fa_week else {}
    stat_weeks, games_of = [], defaultdict(dict)
    if has_table("weekly_stats"):
        for w, pid, pts, sn, tsn, tg, car in db.execute(
                "SELECT week, player_id, points, snaps, team_snaps, targets, carries FROM weekly_stats WHERE season=?",
                (cur_lg["season"],)):
            games_of[pid][w] = (pts, sn, tsn, tg, car)
        stat_weeks = sorted({w for g in games_of.values() for w in g})[-5:]

    def form(pid):
        """last 3 games actually played, looking back 5 weeks at most"""
        g = [games_of[pid][w] for w in stat_weeks if w in games_of.get(pid, {})][-3:]
        if not g:
            return {"last_games": "", "recent_avg": "", "snap_pct": "", "touches": ""}
        team = sum(x[2] for x in g)
        return {"last_games": ", ".join(f"{x[0]:.1f}" for x in g), "recent_avg": round(sum(x[0] for x in g) / len(g), 1),
                "snap_pct": min(round(sum(x[1] for x in g) / team * 100), 100) if team else "",
                "touches": round(sum(x[3] + x[4] for x in g) / len(g), 1)}

    val_of = lambda pid: (lambda m, e: round((m + e) / 2) if m and e else (m or e or 0))(
        values.get(pid, 0), expert_value.get(pid, 0))
    status_of, nfl_of, age_of = {}, {}, {}
    for pid, team_, st, ag in db.execute("SELECT player_id, team, json_extract(raw,'$.injury_status'), "
                                         "json_extract(raw,'$.age') FROM players"):
        nfl_of[pid], status_of[pid], age_of[pid] = team_, st or "", ag or ""
    # teams whose game this week has already started: their players can't help this week any more
    started = set()
    if fa_week:
        for raw, in db.execute("SELECT raw FROM matchups WHERE league_id=? AND week=?", (cur_lg["id"], fa_week)):
            started |= {nfl_of.get(p) for p, v in (json.loads(raw).get("players_points") or {}).items() if v}
        started.discard(None)
    pj = lambda pid, w: (proj.get((w, pid), 0) or 0) if w and status_of.get(pid) not in NO_PLAY else 0

    my_name = manager_name.get(MY_USER_ID)
    my_active = [r for r in roster_rows if r["manager"] == my_name and r["slot"] not in ("taxi", "IR")]
    all_owned = {r["player_id"] for r in roster_rows}

    def lineup_of(extra=None):
        """best lineup this week from my active players, plus one extra player if given"""
        pool = [(r["player_id"], r["position"]) for r in my_active] + ([extra] if extra else [])
        pool.sort(key=lambda x: pj(x[0], fa_week), reverse=True)
        used, total = set(), 0.0
        for s in slots:
            p = next((p for p, pos in pool if p not in used and pos in SLOT_OK[s]), None)
            if p:
                used.add(p)
                total += pj(p, fa_week)
        return used, total

    my_best, my_total = lineup_of() if fa_week else (set(), 0.0)
    my_bench = [r for r in my_active if r["player_id"] not in my_best]
    # easiest drops: bench players with the least dynasty value (projection breaks ties)
    for r in sorted(my_bench, key=lambda r: (val_of(r["player_id"]), pj(r["player_id"], fa_week)))[:8]:
        pid = r["player_id"]
        drop_rows.append({"player": r["player"], "position": r["position"], "nfl_team": nfl_of.get(pid) or "FA", "age": r["age"],
                          "injury_status": status_of.get(pid, ""), "projected_this_week": round(pj(pid, fa_week), 1) if fa_week else "",
                          **form(pid), "value": val_of(pid), "times_added": adds_24h.get(pid, "")})
    # "worth a stash" = clearly more valuable than your third-easiest drop (so one oddball doesn't set the bar)
    bar = drop_rows[min(2, len(drop_rows) - 1)]["value"] if drop_rows else 0

    for pid, (name, pos) in player_info.items():
        if pos not in fa_pos or pid in all_owned:
            continue
        f, v, p1 = form(pid), val_of(pid), pj(pid, fa_week)
        if not (nfl_of.get(pid) or v >= 200):
            continue
        if not (p1 >= 3 or v >= 200 or (f["recent_avg"] or 0) >= 5 or pid in adds_24h):
            continue
        fit, gain, why = "", "", ""
        locked = nfl_of.get(pid) in started
        if fa_week and p1 and not locked:
            used, total = lineup_of((pid, pos))
            if pid in used and total - my_total >= 0.1:
                gain = round(total - my_total, 1)
                out = [r["player"] for r in my_active if r["player_id"] in my_best - used]
                fit, why = "Could start", f"+{gain} projected over {out[0]}" if out else f"+{gain} projected"
            else:
                mates = [r for r in my_bench if r["position"] == pos]
                top = max(mates, key=lambda r: pj(r["player_id"], fa_week), default=None)
                if p1 >= 5 and (top is None or p1 > pj(top["player_id"], fa_week) + 0.5):
                    fit = "Better backup"
                    why = f"projects above {top['player']}, your best bench {pos}" if top else f"you have no bench {pos}"
        if not fit and v >= bar + 150:
            fit, why = "Stash", f"worth more than several of your bench players ({v:,} value)"
        if locked and not fit:
            why = "already played this week"
        fa_rows.append({"player": name, "position": pos, "nfl_team": nfl_of.get(pid) or "FA", "age": age_of.get(pid, ""),
                        "injury_status": status_of.get(pid, ""), "week": fa_week or "",
                        "opponent": opponent_of.get(pid) or "", "projected_this_week": round(p1, 1) if fa_week else "",
                        "projected_next_week": round(pj(pid, fa_next), 1) if fa_next else "", **f,
                        "market_value": values.get(pid, 0), "expert_value": expert_value.get(pid, 0), "value": v,
                        "times_added": adds_24h.get(pid, ""), "fit": fit, "gain": gain, "why": why, "player_id": pid})
    order_ = {"Could start": 0, "Better backup": 1, "Stash": 2, "": 3}
    fa_rows.sort(key=lambda r: (order_[r["fit"]], -(r["gain"] or 0), -(r["projected_this_week"] or 0) if r["fit"] != "Stash" else -r["value"],
                                -r["value"]))

    # what everyone has left to bid, and open roster spots
    budget = (lg_raw.get("settings") or {}).get("waiver_budget") or 0
    active_slots = len([p for p in lg_raw.get("roster_positions") or [] if p not in ("IR", "TAXI")])
    for rid, raw in db.execute("SELECT roster_id, raw FROM rosters WHERE league_id=?", (cur_lg["id"],)):
        ro = json.loads(raw)
        active_n = len(set(ro.get("players") or []) - set(ro.get("reserve") or []) - set(ro.get("taxi") or []))
        faab_rows.append({"manager": manager_name.get(owner[cur_lg["id"]].get(rid), "?"),
                          "faab_left": budget - ((ro.get("settings") or {}).get("waiver_budget_used") or 0),
                          "open_spots": max(active_slots - active_n, 0)})
    faab_rows.sort(key=lambda r: r["faab_left"], reverse=True)
write_csv("free_agents.csv", fa_rows)
write_csv("easiest_drops.csv", drop_rows)
write_csv("faab_left.csv", faab_rows)

# ================================================================ scouting report on each manager
import scouting   # noqa: E402
try:
    scouting.main()
except Exception as e:   # the rest of the dashboard still works without it
    print(f"Couldn't write the scouting reports ({type(e).__name__}: {e}).")
    (OUT / "scouting.json").write_text("[]", encoding="utf-8")

# ================================================================ 19. setup for the phone app's live scores
live_raw = json.loads(db.execute("SELECT raw FROM leagues WHERE league_id=?", (cur_lg["id"],)).fetchone()[0])
live_owned = {r["player_id"] for r in roster_rows}
live_setup = {
    "league_id": cur_lg["id"], "season": cur_lg["season"], "status": cur_lg["status"], "last_week": cur_lg["last_week"],
    "playoff_start": cur_lg["playoff_start"], "final_week": fantasy_final, "scoring": live_raw.get("scoring_settings") or {},
    "slots": [p for p in positions if p in SLOT_OK],
    "teams": {rid: {"name": manager_name.get(uid, f"Team {rid}"), "sd": round(team_sd.get(uid, 25.0), 1)}
              for rid, uid in owner[cur_lg["id"]].items()},
    "players": {pid: [name, pos, team or "", inj or ""] for pid, name, pos, team, inj in db.execute(
        "SELECT player_id, full_name, position, team, json_extract(raw,'$.injury_status') FROM players")
        if pid in live_owned or (team and pos in ("QB", "RB", "WR", "TE"))},
    "proj": {w: {pid: round(v, 1) for (wk, pid), v in proj.items() if wk == w and v} for w in proj_weeks},
}
(OUT / "live_setup.json").write_text(json.dumps(live_setup), encoding="utf-8")

# ================================================================ highlights on screen
me = manager_name.get(MY_USER_ID, "you")
print("=" * 78)
print("LEAGUE HISTORY HIGHLIGHTS")
print("=" * 78)

print("\nAll-time standings (regular season)")
print(f"  {'Manager':<20}{'Yrs':>4}{'W-L-T':>11}{'Win%':>7}{'PF/g':>8}{'Playoffs':>10}{'Titles':>8}{'Last':>6}")
for r in records:
    star = " <- you" if r["manager_user_id"] == MY_USER_ID else ""
    print(f"  {r['manager'][:19]:<20}{r['seasons']:>4}{r['wins']:>5}-{r['losses']}-{r['ties']:<3}"
          f"{r['win_pct']:>7.3f}{r['points_for_per_game']:>8.1f}{r['playoff_appearances']:>10}"
          f"{r['championships']:>8}{r['last_place_finishes']:>6}{star}")

print("\nChampions")
for ms in manager_seasons:
    if ms["final_result"] == "CHAMPION":
        print(f"  {ms['season']}: {ms['manager']} ({ms['team_name']})")
for lg in leagues:
    if lg["status"] != "complete":
        print(f"  {lg['season']}: in progress (scored through week {lg['last_week']})")

print(f"\nYour head-to-head record ({me}, regular season / playoffs)")
for r in sorted((r for r in h2h_rows if r["manager"] == me), key=lambda r: r["opponent"].lower()):
    p = f"   playoffs {r['playoff_wins']}-{r['playoff_losses']}" if r["playoff_wins"] + r["playoff_losses"] else ""
    print(f"  vs {r['opponent'][:19]:<20}{r['reg_season_wins']:>3}-{r['reg_season_losses']}"
          f"{('-' + str(r['reg_season_ties'])) if r['reg_season_ties'] else '':<3}{p}")

print("\nMost trades (all seasons)")
for r in trade_rows[:5]:
    print(f"  {r['manager'][:19]:<20}{r['total']:>4}")
print("Most frequent trade partners")
for r in partner_rows[:5]:
    print(f"  {r['manager_1']} & {r['manager_2']}: {r['trades']}")

if power_rows:
    print(f"\nPower rankings ({cur_lg['season']}, through week {power_rows[0]['through_week']})")
    print(f"  {'#':>2} {'Move':>5}  {'Manager':<20}{'Record':>8}{'All-play':>10}{'PPG':>8}{'Luck':>7}")
    for r in power_rows:
        mv = "" if r["change"] == "" else ("+" if r["change"] > 0 else "") + str(r["change"]) if r["change"] else "-"
        print(f"  {r['rank']:>2} {mv:>5}  {r['manager'][:19]:<20}{r['record']:>8}{r['all_play']:>10}"
              f"{r['points_per_game']:>8.1f}{r['luck']:>+7.1f}")

if matchup_rows:
    print(f"\nThis week (week {matchup_rows[0]['week']}) - points scored so far + projections still to play")
    for m in matchup_rows:
        print(f"  {m['team_a'][:16]:<17}{m['team_a_projected']:>6.1f} ({m['team_a_win_pct']:>4.0f}%)  vs  "
              f"{m['team_b'][:16]:<17}{m['team_b_projected']:>6.1f} ({m['team_b_win_pct']:>4.0f}%)")
mine_lineup = next((r for r in lineup_rows if r["manager"] == me), None)
if mine_lineup:
    print(f"  Your lineup: {mine_lineup['suggested_changes']}")
if odds_rows:
    print("\nPlayoff & title odds (10,000 simulations)")
    for r in odds_rows:
        print(f"  {r['manager'][:19]:<20}{r['record']:>7}  playoffs {r['playoff_pct']:>5.1f}%   title {r['title_pct']:>5.1f}%")
if team_values:
    print(f"\nDynasty team values (FantasyCalc, {values_date})")
    for r in team_values:
        print(f"  {r['rank']:>2}. {r['manager'][:19]:<20}{r['total_value']:>8,}  (players {r['player_value']:,} + picks {r['pick_value']:,})")
if team_values and expert_value:
    print(f"\nTeam value by source (market = FantasyCalc, experts = FantasyPros {expert_date})")
    print(f"  {'Manager':<20}{'Market':>9}{'Experts':>9}{'Blend':>9}")
    for r in sorted(team_values, key=lambda r: r["blend_total"], reverse=True):
        print(f"  {r['manager'][:19]:<20}{r['total_value']:>9,}{r['expert_total']:>9,}{r['blend_total']:>9,}")
    mine_sig = [s for s in signals if s["manager"] == me]
    if mine_sig:
        print("  Your roster - biggest market vs expert gaps:")
        for s in mine_sig[:5]:
            print(f"    {s['player']} ({s['position']}): market {s['market_value']:,} vs experts {s['expert_value']:,} -> {s['signal']}")
if tips:
    print("\nWaiver tips: trending adds available in your league")
    for t in tips[:5]:
        print(f"  {t['player']} ({t['position']}, {t['nfl_team']}) - added {t['times_added']:,} times in 24h")

if any(r["fit"] for r in fa_rows):
    print("\nFree agents worth a look for your roster")
    for r in [r for r in fa_rows if r["fit"]][:8]:
        print(f"  {r['player']} ({r['position']}, {r['nfl_team']}) - {r['fit']}: {r['why']}")

print("\nAll-time luck (actual wins minus expected wins from all-play record)")
for r in sorted(records, key=lambda r: r["luck"], reverse=True):
    tag = "" if r["status"] == "current" else "  (former)"
    print(f"  {r['manager'][:19]:<20}{r['luck']:>+6.1f}   all-play {r['all_play_pct']:.3f}{tag}")

print("\nLeague records")
for r in record_rows:
    if r["rank"] == 1:
        when = f"{r['season']}" + (f" wk {r['week']}" if r["week"] != "" else "")
        vs = f" vs {r['opponent']}" if r["opponent"] else ""
        extra = f" - {r['details']}" if r["details"] else ""
        print(f"  {r['category']:<42}{r['value']:>10}  {r['manager']}{vs} ({when}){extra}")

print("\nTrade results (won = 25+ more started points from what you got)")
print(f"  {'Manager':<20}{'Trades':>7}{'Won':>5}{'Lost':>6}{'Net pts':>10}")
for r in trade_summary:
    print(f"  {r['manager'][:19]:<20}{r['trades']:>7}{r['won']:>5}{r['lost']:>6}{r['net_started_points']:>10.0f}")
print("Most lopsided trades")
for r in sorted(trade_results, key=lambda r: r["margin_started_points"], reverse=True)[:3]:
    print(f"  {r['date']}  {r['verdict']} by {r['margin_started_points']:.0f} started points "
          f"({r['manager_1']} vs {r['manager_2']})")

print("\nRookie draft picks made (2022 onward)")
for uid, n in rookie_picks.most_common():
    print(f"  {manager_name.get(uid, uid)[:19]:<20}{n:>4}")

print("\nBiggest FAAB bids")
for b in bids[:5]:
    print(f"  ${b['bid']:<4} {b['season']} wk {b['week']:<3} {b['manager'][:18]:<19} {b['added']}")

if warnings:
    print("\nCheck these - our win/loss count differs from Sleeper's standings:")
    for w in warnings:
        print("  " + w)
else:
    print("\nCross-check: every finished season's win-loss records match Sleeper's standings.")

print(f"\nFull reports saved in the 'reports' folder ({len(list(OUT.glob('*.csv')))} CSV files).")
