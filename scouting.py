"""
scouting.py - writes a scouting report on each current manager (reports/scouting.json).

reports.py runs this for you. To run it alone:   python scouting.py

It only uses what Sleeper records: finished trades, bids, adds, drafts and lineups.
Sleeper does NOT record offers that were turned down, so "who starts trades" and "how fast they
accept" describe deals that happened. A pattern is only written down when there's enough behind it
(the limits are next to each one below), and every pattern carries its evidence.
"""

import csv
import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from math import comb
from pathlib import Path
from statistics import mean, median

from sleeper_sync import MY_USER_ID

HERE = Path(__file__).parent
OUT = HERE / "reports"
POS = ("QB", "RB", "WR", "TE")
ROUND = {1: '1st', 2: '2nd', 3: '3rd'}
PHASES = {"spring": (1, 2, 3, 4), "summer": (5, 6, 7, 8), "early season": (9, 10), "stretch run": (11, 12)}
PHASE_TEXT = {"spring": "January to April", "summer": "May to August", "early season": "September and October",
              "stretch run": "November and December"}


def load(name):
    path = OUT / name
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def many(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def duration(hours):
    if hours < 1:
        return many(max(1, round(hours * 60)), "minute")
    return many(round(hours), "hour") if hours < 36 else many(round(hours / 24), "day")


def best_possible(points, slots, pos_of):
    """Highest score a team could have had that week: fixed spots first, then FLEX from what's left."""
    pool = defaultdict(list)
    for pid, p in points.items():
        pool[pos_of.get(pid, "")].append(p or 0)
    for v in pool.values():
        v.sort(reverse=True)
    total = 0
    for s in slots:
        if s != "FLEX" and pool.get(s):
            total += pool[s].pop(0)
    flex = sorted(pool["RB"] + pool["WR"] + pool["TE"], reverse=True)
    return total + sum(flex[:slots.count("FLEX")])


def chance(a, n, b, m):
    """How likely a gap this big between a-of-n and b-of-m is by luck alone (Fisher's exact test)."""
    k = a + b
    p = lambda i: comb(n, i) * comb(m, k - i) / comb(n + m, k)
    return sum(p(i) for i in range(max(0, k - m), min(n, k) + 1) if p(i) <= p(a) * 1.0000001)


# habits checked for a recent change: words for it, which trades count, what each trade says (None = doesn't count)
HABITS = [
    ("sent the offer", "trades", lambda t: t["sent"] if t["known"] else None),
    ("got more pieces than they gave", "uneven trades", lambda t: None if t["pieces"][0] == t["pieces"][1] else t["pieces"][0] > t["pieces"][1]),
    ("gained draft picks", "trades that shifted picks", lambda t: None if len(t["pg"]) == len(t["ps"]) else len(t["pg"]) > len(t["ps"])),
]


def whats_changed(ts, first_seen, moves, name, now):
    """Recent moves, plus the last 12 months compared with everything before."""
    cut = now - timedelta(days=365)
    day = lambda d: f"{d:%b} {d.day}, {d.year}"
    shifts = []
    for words, kind, rule in HABITS:
        new = [v for t in ts if t["date"] >= cut and (v := rule(t)) is not None]
        old = [v for t in ts if t["date"] < cut and (v := rule(t)) is not None]
        if len(new) < 5 or len(old) < 5 or abs(mean(new) - mean(old)) < 0.3:
            continue
        clear = chance(sum(new), len(new), sum(old), len(old)) < 0.05
        shifts.append(f"{'Clear change' if clear else 'Early sign, could be chance'}: they {words} in {sum(new)} of {len(new)} {kind} in the last 12 months, {sum(old)} of {len(old)} before.")
    recent = sum(t["date"] >= cut for t in ts)
    years_before = (cut - first_seen).days / 365.25
    pace = f"{many(recent, 'trade')} in the last 12 months"
    pace += f", after averaging {(len(ts) - recent) / years_before:.1f} a year before that." if years_before >= 1 else "."
    trades = [f"{day(t['date'])}, with {' and '.join(name.get(u, 'someone') for u in t['with'])}: got {', '.join(t['got_names']) or 'nothing'} for {', '.join(t['gave_names']) or 'nothing'}"
              for t in ts[::-1][:3]]
    month = [x for x in moves if x[0] >= now - timedelta(days=30)]
    pickups = [f"{day(d)}: added {a}" + (f" (${b} bid)" if b else "") + (f", dropped {x}" if x else "") for d, a, x, b in month[::-1][:5]]
    return {"shifts": shifts, "pace": pace, "trades": trades, "pickups": pickups, "month": len(month)}


def build():
    db = sqlite3.connect(HERE / "sleeper.db")
    name = dict(db.execute("SELECT user_id, display_name FROM managers"))
    leagues = [(lid, s, json.loads(raw)) for lid, s, raw in db.execute("SELECT league_id, season, raw FROM leagues ORDER BY season")]
    season_of = {lid: s for lid, s, _ in leagues}
    owner = {(l, r): u for l, r, u in db.execute("SELECT league_id, roster_id, user_id FROM roster_owners WHERE role='owner'")}
    latest = leagues[-1][0]
    current = {u for (l, _), u in owner.items() if l == latest}
    seasons_in = Counter(u for u in owner.values())
    startup = min(season_of.values())            # picks from this year were startup picks, not rookie picks
    pinfo = {pid: (n or pid, p or "", b) for pid, n, p, b in db.execute(
        "SELECT player_id, full_name, position, json_extract(raw,'$.birth_date') FROM players")}
    pos_of = {pid: v[1] for pid, v in pinfo.items()}
    recent_seasons = {s for _, s, _ in leagues[-2:]}

    # ---- wins and losses by week, and how close each lineup came to its best possible score
    won, results, eff = {}, defaultdict(list), defaultdict(lambda: [0.0, 0.0])
    for lid, s, raw in leagues:
        st = raw.get("settings") or {}
        slots = [x for x in raw.get("roster_positions") or [] if x in POS or x == "FLEX"]
        games = defaultdict(list)
        for wk, rid, mid, pts, mraw in db.execute(
                "SELECT week, roster_id, matchup_id, points, raw FROM matchups WHERE league_id=? AND week<=?",
                (lid, st.get("last_scored_leg") or 0)):
            u = owner.get((lid, rid))
            games[(wk, mid)].append((u, pts or 0))
            if wk < (st.get("playoff_week_start") or 15) and pts:
                m = json.loads(mraw)
                have = {p: v for p, v in (m.get("players_points") or {}).items() if pos_of.get(p) in POS}
                started = sum(v or 0 for p, v in have.items() if p in set(m.get("starters") or []))
                best = best_possible(have, slots, pos_of)
                if best:
                    eff[u][0] += started; eff[u][1] += best
        for (wk, mid), g in games.items():
            if mid is not None and len(g) == 2 and g[0][1] != g[1][1]:
                for (u, p), (_, q) in (g, g[::-1]):
                    won[(lid, wk, u)] = p > q
                    results[u].append(p > q)

    # ---- every finished trade, from each manager's side
    T = defaultdict(list)
    acquired = defaultdict(lambda: defaultdict(list))   # manager -> player -> dates they got him
    for did, lid, start in db.execute("SELECT draft_id, league_id, start_time FROM drafts"):
        for rid, pid in db.execute("SELECT roster_id, player_id FROM draft_picks WHERE draft_id=?", (did,)):
            acquired[owner.get((lid, rid))][pid].append(start or 0)
    adds, bids, lost_bids = Counter(), defaultdict(list), Counter()
    moves = defaultdict(list)                           # manager -> (date, added, dropped, bid)
    label = lambda pid: pinfo.get(pid, (pid,))[0]
    for lid, wk, kind, status, raw in db.execute("SELECT league_id, week, type, status, raw FROM transactions ORDER BY created"):
        t = json.loads(raw)
        rids = t.get("roster_ids") or []
        when = t.get("status_updated") or t["created"]
        if status == "complete":
            for pid, rid in (t.get("adds") or {}).items():
                acquired[owner.get((lid, rid))][pid].append(when)
        if kind in ("waiver", "free_agent"):
            u = owner.get((lid, rids[0])) if rids else None
            if status == "complete":
                adds[u] += 1
                if t.get("adds"):
                    moves[u].append((datetime.fromtimestamp(when / 1000), ", ".join(map(label, t["adds"])), ", ".join(map(label, t.get("drops") or {})),
                                     (t.get("settings") or {}).get("waiver_bid") or 0))
                if kind == "waiver":
                    bids[u].append(((t.get("settings") or {}).get("waiver_bid") or 0, list(t.get("adds") or {})))
            elif kind == "waiver" and "claimed by another" in str((t.get("metadata") or {}).get("notes")):
                lost_bids[u] += 1
            continue
        if kind != "trade" or status != "complete":
            continue
        date = datetime.fromtimestamp(when / 1000)
        for rid in rids:
            u = owner.get((lid, rid))
            got = [p for p, r in (t.get("adds") or {}).items() if r == rid]
            gave = [p for p, r in (t.get("drops") or {}).items() if r == rid and p in (t.get("adds") or {})]   # not players cut to make room
            pk = [d for d in t.get("draft_picks") or [] if str(d["season"]) != startup]
            T[u].append({"season": season_of[lid], "date": date, "sent": t.get("creator") == u,
                         "known": t.get("creator") in [owner.get((lid, r)) for r in rids],
                         "hours": (when - t["created"]) / 3.6e6, "with": [owner.get((lid, r)) for r in rids if r != rid],
                         "got": got, "gave": gave,
                         "got_names": [*map(label, got), *(f"{d['season']} {ROUND.get(d['round'], str(d['round']) + 'th')}" for d in t.get("draft_picks") or [] if d.get("owner_id") == rid),
                                       *(f"${b['amount']} of bidding money" for b in t.get("waiver_budget") or [] if b["receiver"] == rid)],
                         "gave_names": [*map(label, gave), *(f"{d['season']} {ROUND.get(d['round'], str(d['round']) + 'th')}" for d in t.get("draft_picks") or [] if d.get("previous_owner_id") == rid),
                                        *(f"${b['amount']} of bidding money" for b in t.get("waiver_budget") or [] if b["sender"] == rid)],
                         "pg": [d["round"] for d in pk if d.get("owner_id") == rid],
                         "ps": [d["round"] for d in pk if d.get("previous_owner_id") == rid],
                         "pieces": (len(got) + sum(d.get("owner_id") == rid for d in t.get("draft_picks") or []),
                                    len(gave) + sum(d.get("previous_owner_id") == rid for d in t.get("draft_picks") or [])),
                         "after_loss": None if date.month < 9 else (None if (lid, (wk or 0) - 1, u) not in won
                                                                    else not won[(lid, (wk or 0) - 1, u)])})

    # ---- league-wide yardsticks (current managers only)
    rate = {u: len(T[u]) / seasons_in[u] for u in current}
    mid_rate = median(rate.values())
    add_rate = {u: adds[u] / seasons_in[u] for u in current}
    mid_adds = median(add_rate.values())
    everyone = [t for u in current for t in T[u]]
    phase_of = lambda t: next(p for p, m in PHASES.items() if t["date"].month in m)
    base_phase = Counter(map(phase_of, everyone))
    eff_pct = {u: 100 * eff[u][0] / eff[u][1] for u in current if eff[u][1]}
    eff_order = sorted(eff_pct, key=eff_pct.get, reverse=True)
    spent = {u: sum(b for b, _ in bids[u]) / seasons_in[u] for u in current}
    mid_spent = median(spent.values())

    by = lambda rows, key="manager": {r[key]: r for r in rows}
    power, odds, tv, ages, faab = (by(load(f)) for f in (
        "power_rankings.csv", "playoff_odds.csv", "team_values.csv", "roster_ages.csv", "faab_left.csv"))
    summary = by(load("trade_results_by_manager.csv"))
    results_csv, ideas, rosters, future = load("trade_results.csv"), load("trade_ideas.csv"), load("rosters.csv"), load("future_picks.csv")
    me = name.get(MY_USER_ID)
    val = lambda r: num(r.get("blend_value")) or num(r.get("dynasty_value"))
    rank_pos = {p: {r["manager"]: i for i, r in enumerate(sorted(tv.values(), key=lambda r: -num(r[f"{p}_value"])), 1)} for p in POS}
    n_teams = len(current)
    years = lambda pid, d: (d - datetime.strptime(pinfo[pid][2], "%Y-%m-%d")).days / 365.25 if pinfo.get(pid, (0, 0, None))[2] else None

    out, now = [], datetime.now()
    for u in current:
        m, ts, n = name.get(u, u), T[u], len(T[u])
        mine = u == MY_USER_ID
        traits, approach, tags = [], [], []
        trait = lambda k, text, proof: traits.append({"k": k, "t": text, "e": proof})
        confidence = "high" if n >= 25 else "medium" if n >= 12 else "low"

        # how often they trade
        per, recent = rate[u], [t for t in ts if t["season"] in recent_seasons]
        level = "Trades often" if per >= 1.4 * mid_rate else "Rarely trades" if per <= 0.65 * mid_rate else "Trades a normal amount"
        tags.append(level)
        trait("Activity", level, f"{many(n, 'trade')} in {many(seasons_in[u], 'season')} ({per:.1f} a season; the typical manager makes {mid_rate:.1f}). "
              f"{len(recent)} since the start of {min(recent_seasons)}.")

        # who starts the trade (needs 8 trades). A trade counts half as much every two years: tested on this league's
        # history, that predicts the next offer slightly better. It didn't help the other habits, so they count every trade equally.
        known = [t for t in ts if t["known"]]
        sent = sum(t["sent"] for t in known)
        if len(known) >= 8:
            weights = [0.5 ** ((now - t["date"]).days / 730.5) for t in known]
            share = sum(w for w, t in zip(weights, known) if t["sent"]) / sum(weights)
            note = f" Counting recent trades more, they send {100 * share:.0f}%."
            if share >= 0.65:
                trait("First move", "Usually makes the offer", f"Sent the offer in {sent} of {len(known)} finished trades." + note)
                approach.append("Tell them who you'd move and let them build the offer. They like to start deals, so you get to counter.")
            elif share <= 0.35:
                trait("First move", "Usually waits for an offer", f"The other side sent the offer in {len(known) - sent} of {len(known)} finished trades." + note)
                approach.append("Make the first move. Most of their trades began with someone else's offer.")
            else:
                trait("First move", "Goes both ways", f"Sent the offer in {sent} of {len(known)} finished trades." + note)

        # how fast they accept (needs 6 accepted offers)
        waits = [t["hours"] for t in known if not t["sent"]]
        if len(waits) >= 6:
            w = median(waits)
            quick = sum(h <= 1 for h in waits)
            trait("Reply speed", "Accepts quickly" if w < 1 else "Takes some time" if w < 12 else "Slow to decide",
                  f"Typical time to accept an offer: {duration(w)} ({quick} of {len(waits)} within an hour). Quick ones were probably agreed in chat first.")
            if w < 1:
                approach.append("Talk it through first, then send the offer once you both agree. That's how most of their deals seem to close.")
            elif w >= 4:
                approach.append("Give your offer at least a day before changing it. They take their time, so silence isn't a no.")

        # draft picks (needs 6 picks moved)
        g1, s1 = sum(r == 1 for t in ts for r in t["pg"]), sum(r == 1 for t in ts for r in t["ps"])
        g, s = sum(len(t["pg"]) for t in ts), sum(len(t["ps"]) for t in ts)
        rg, rs = sum(len(t["pg"]) for t in recent), sum(len(t["ps"]) for t in recent)
        if g + s >= 6:
            net, proof = g - s, f"Got {many(g, 'pick')} and gave up {s} in trades (first-rounders: got {g1}, gave {s1}). Since {min(recent_seasons)}: got {rg}, gave {rs}."
            strong = abs(net) >= 4 and max(g, s) >= 1.35 * max(1, min(g, s))
            flipped = strong and (rg - rs) * net < 0 and abs(rg - rs) >= 3
            if flipped:
                now_buys = rg > rs
                trait("Draft picks", "Used to " + ("sell" if now_buys else "collect") + " picks, now " + ("collects" if now_buys else "sells") + " them", proof)
                net = rg - rs
            elif strong:
                faded = rg + rs >= 6 and (rg - rs) * net <= 0
                trait("Draft picks", ("Collects picks" if net > 0 else "Trades picks away") + (", but not lately" if faded else ""), proof)
                strong = not faded
            else:
                trait("Draft picks", "No strong lean", proof)
            if strong:
                tags.append("Collects picks" if net > 0 else "Sells picks")
                approach.append("Offer picks when you want one of their players. They've been a buyer." if net > 0 else
                                "Ask for a pick to be added. They've been willing to give them up.")

        # positions (needs a net of 4 players and at least a third more one way than the other)
        pg, ps = Counter(pos_of.get(p) for t in ts for p in t["got"]), Counter(pos_of.get(p) for t in ts for p in t["gave"])
        lean = sorted(((pg[p] - ps[p], p) for p in POS if max(pg[p], ps[p]) >= 1.35 * min(pg[p], ps[p])), reverse=True)
        plus, minus = [x for x in lean if x[0] >= 4], [x for x in reversed(lean) if x[0] <= -4]
        if n >= 8:
            proof = "Got and gave: " + ", ".join(f"{p} {pg[p]}-{ps[p]}" for p in POS) + "."
            if plus or minus:
                trait("Positions", "; ".join(filter(None, [plus and "Adds " + " and ".join(p for _, p in plus), minus and "Gives up " + " and ".join(p for _, p in minus)])), proof)
            else:
                trait("Positions", "No strong lean", proof)

        # age of players in their trades (needs 8 each way and a gap of a year)
        a_got = [a for t in ts for p in t["got"] if pos_of.get(p) in POS and (a := years(p, t["date"]))]
        a_gave = [a for t in ts for p in t["gave"] if pos_of.get(p) in POS and (a := years(p, t["date"]))]
        if len(a_got) >= 8 and len(a_gave) >= 8:
            gap = mean(a_got) - mean(a_gave)
            proof = f"Players they got averaged {mean(a_got):.1f} years old; players they gave up averaged {mean(a_gave):.1f}."
            if abs(gap) >= 1:
                trait("Age", "Trades for older players" if gap > 0 else "Trades for younger players", proof)
                tags.append("Buys veterans" if gap > 0 else "Buys youth")
                approach.append("Offer proven veterans. They usually end up with the older side." if gap > 0 else
                                "Offer young players. They usually end up with the younger side.")
            else:
                trait("Age", "No strong lean", proof)

        # size of deals
        more, fewer = sum(t["pieces"][0] > t["pieces"][1] for t in ts), sum(t["pieces"][0] < t["pieces"][1] for t in ts)
        if more + fewer >= 8:
            if fewer >= 1.6 * max(1, more):
                trait("Deal shape", "Packages several pieces for fewer", f"Got fewer pieces than they gave in {fewer} uneven trades, more in {more}.")
                approach.append("Two-for-one deals work here: they'll often give extra pieces to get the best player.")
            elif more >= 1.6 * max(1, fewer):
                trait("Deal shape", "Likes getting more pieces back", f"Got more pieces than they gave in {more} uneven trades, fewer in {fewer}.")
                approach.append("Try offering two or three good pieces for one star. They often take the side with more players and picks.")
            else:
                trait("Deal shape", "No strong lean", f"Got more pieces in {more} trades and fewer in {fewer}.")

        # time of year (needs 10 trades over 3 seasons, and clearly above the league's normal share)
        if n >= 10 and seasons_in[u] >= 3:
            ph = Counter(map(phase_of, ts))
            top = max(PHASES, key=lambda p: ph[p] / n - base_phase[p] / len(everyone))
            extra = ph[top] / n - base_phase[top] / len(everyone)
            if extra >= 0.12 and ph[top] >= 5:
                trait("Timing", f"Most active in {PHASE_TEXT[top]}, compared with the league",
                      f"{ph[top]} of {n} trades ({100 * ph[top] / n:.0f}%, league {100 * base_phase[top] / len(everyone):.0f}%).")
                approach.append(f"{PHASE_TEXT[top]} is the best window to reach them.")

        # trades right after a loss (needs 15 in-season trades and a 20-point gap)
        react = [t["after_loss"] for t in ts if t["after_loss"] is not None]
        if len(react) >= 15 and results[u]:
            after, usual = sum(react) / len(react), 1 - sum(results[u]) / len(results[u])
            if after - usual >= 0.2:
                trait("After a loss", "May deal more after losing", f"{sum(react)} of {len(react)} in-season trades came the week after a loss; they lose {100 * usual:.0f}% of games. Could be chance.")
                approach.append("Try them the week after a loss. More of their trades have come then, though it's a small sample.")

        # waivers and lineups
        won_b = [b for b, _ in bids[u]]
        top_bid = max(bids[u], key=lambda x: x[0], default=None)
        proof = f"{add_rate[u]:.0f} adds a season (typical {mid_adds:.0f}); spends about ${spent[u]:.0f} of bidding money (typical ${mid_spent:.0f})."
        if top_bid and top_bid[0]:
            proof += f" Biggest winning bid: ${top_bid[0]}" + (f" for {pinfo.get(top_bid[1][0], ('a player',))[0]}".rstrip(".") + "." if top_bid[1] else ".")
        if len(won_b) >= 5:
            proof += f" Typical winning bid: ${median(won_b):.0f}. Outbid {many(lost_bids[u], 'time')}."
        trait("Waivers", "Works the waiver wire hard" if add_rate[u] >= 1.4 * mid_adds else "Quiet on waivers" if add_rate[u] <= 0.65 * mid_adds else "Average on waivers", proof)
        if u in eff_pct:
            r = eff_order.index(u) + 1
            trait("Lineups", "Sets strong lineups" if eff_pct[u] >= 84 else "Leaves points on the bench" if eff_pct[u] < 80 else "Average lineup setter",
                  f"Started {eff_pct[u]:.0f}% of the points they could have ({r} of {n_teams} in the league).")

        # who they hang on to and go back for
        roster = [r for r in rosters if r["manager"] == m]
        kept = []
        for r in sorted(roster, key=lambda r: -val(r)):
            got = acquired[u].get(r["player_id"])
            if got and val(r) >= 1500 and (now - datetime.fromtimestamp(max(got) / 1000)).days >= 730:
                kept.append(f"{r['player']} (since {datetime.fromtimestamp(max(got) / 1000).year})")
        again = [pinfo[p][0] for p, d in sorted(acquired[u].items(), key=lambda x: -len(x[1])) if len(d) >= 3 and pos_of.get(p) in POS][:4]
        if kept:
            trait("Long-time favorites", "Has kept these for two years or more", ", ".join(kept[:5]) + ". Expect to pay extra.")
        if again:
            trait("Keeps going back for", "Has added these players three or more times", ", ".join(again).rstrip(".") + ".")

        # results, overall and against you
        sm = summary.get(m, {})
        if sm:
            net = num(sm["net_started_points"])
            trait("Track record", "Comes out ahead in trades" if net >= 300 else "Comes out behind in trades" if net <= -300 else "About even in trades",
                  f"Won {sm['won']}, lost {sm['lost']}, {sm['even_or_too_early']} even or too early. {'+' if net > 0 else ''}{net:,.0f} started points overall.")
        rec = {"n": sum(MY_USER_ID in t["with"] for t in ts), "won": 0, "lost": 0, "even": 0, "net": 0, "sent": sum(MY_USER_ID in t["with"] and t["sent"] for t in ts)}
        if not mine:
            for r in results_csv:
                a, b = r["manager_1"], r["manager_2"]
                if {a, b} != {me, m} or r.get("manager_3"):
                    continue
                d = (num(r["manager_1_started_points"]) - num(r["manager_2_started_points"])) * (1 if a == me else -1)
                rec["net"] += round(d)
                rec["even" if r["verdict"] in ("even", "too early to tell") else "won" if d > 0 else "lost"] += 1

        # warnings: people who usually win their trades, or who have beaten you
        care = []
        if not mine:
            w, l = num(sm.get("won")), num(sm.get("lost"))
            if w >= 8 and w >= 1.5 * l:
                care.append(f"They usually win their trades ({w:.0f} won, {l:.0f} lost). Check the values twice before you accept.")
            if rec["lost"] >= 3 and rec["lost"] > rec["won"] + 1:
                care.append(f"You've lost {rec['lost']} of {rec['n']} trades with them and won {rec['won']}.")
            if n < 12:
                care.append("They have few trades, so treat this report as a rough guide.")
            if seasons_in[u] < 3:
                care.append(f"They've only been in the league {many(seasons_in[u], 'season')}, so their habits could still change.")

        # where they stand now, and where your teams fit together
        pw, od, t_, ag = power.get(m, {}), odds.get(m, {}), tv.get(m, {}), ages.get(m, {})
        title, prank = num(od.get("title_pct")), int(num(pw.get("rank")))
        state = "Contending" if title >= 3 or 0 < prank <= 3 else "Struggling" if prank > n_teams - 3 else "Middle of the pack"
        firsts = sum(r["current_owner"] == m and str(r["round"]) == "1" for r in future)
        weak = [p for p in POS if rank_pos[p].get(m, 0) >= n_teams - 2]
        deep = [p for p in POS if 0 < rank_pos[p].get(m, 99) <= 3]
        fit = []
        if not mine and me in tv:
            for p in weak:
                if rank_pos[p][me] <= 4:
                    fit.append(f"They're {rank_pos[p][m]} of {n_teams} in {p} value and you're {rank_pos[p][me]}: offer {'an' if p == 'RB' else 'a'} {p}.")
            for p in deep:
                if rank_pos[p][me] >= n_teams / 2 + 1:
                    fit.append(f"They're {rank_pos[p][m]} of {n_teams} in {p} value and you're {rank_pos[p][me]}: ask about their {p}s.")
        if not mine:
            if state == "Contending":
                approach.append("They can win now, so points this season should matter to them more than future picks.")
            elif state == "Struggling":
                approach.append("They're near the bottom this season, so youth and picks should appeal more than older starters.")
        # leave out the current-season advice when it argues with a pattern already listed
        if any(x.startswith("Offer proven veterans") for x in approach):
            approach = [x for x in approach if not x.startswith("They're near the bottom")]
        if any(x.startswith("Offer picks") for x in approach):
            approach = [x for x in approach if not x.startswith("They can win now")]
        offers = [f"Give {i['you_give']}, get {i['you_get']} ({num(i['give_value']):,.0f} for {num(i['get_value']):,.0f})"
                  for i in ideas if i["manager"] == me and i["partner"] == m][:3]

        out.append({"manager": m, "me": mine, "confidence": confidence, "trades": n, "per_season": round(per, 1), "tags": tags,
                    "state": state, "traits": traits, "approach": [] if mine else approach[:7], "care": care, "fit": fit, "offers": offers, "with_me": rec,
                    "changed": whats_changed(ts, datetime.fromtimestamp(min(d for ds in acquired[u].values() for d in ds if d) / 1000), moves[u], name, now),
                    "now": {"record": pw.get("record", ""), "title": title, "value_rank": t_.get("blend_rank") or t_.get("rank", ""),
                            "age": ag.get("avg_age", ""), "firsts": firsts, "faab": faab.get(m, {}).get("faab_left", ""),
                            "weak": weak, "deep": deep}})
    out.sort(key=lambda r: (r["me"], -r["per_season"]))
    return out


def main():
    rows = build()
    (OUT / "scouting.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return rows


if __name__ == "__main__":
    print(f"Wrote scouting reports for {len(main())} managers.")
