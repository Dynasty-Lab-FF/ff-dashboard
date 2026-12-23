"""
dashboard.py - builds dashboard.html, a page you open in your web browser.

Run it with:   python dashboard.py        (after reports.py has made the CSV files)
Add --open to open the page when it's done.

The page is a single file with all the data inside it: no internet or server
needed. It's rebuilt by the daily update, so just refresh the page in your browser.
"""

import csv
import json
import sqlite3
import sys
import webbrowser
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).parent
REPORTS = HERE / "reports"

from sleeper_sync import MY_USER_ID  # noqa: E402


def load(name):
    path = REPORTS / name
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


db = sqlite3.connect(HERE / "sleeper.db")
me = (db.execute("SELECT display_name FROM managers WHERE user_id=?", (MY_USER_ID,)).fetchone() or ["you"])[0]
league = db.execute("SELECT name, season, status, raw FROM leagues ORDER BY season DESC LIMIT 1").fetchone()
last_week = (json.loads(league[3]).get("settings") or {}).get("last_scored_leg")

data = {
    "me": me,
    "league": league[0].strip(),
    "built": datetime.now().strftime("%b %d, %Y %I:%M %p"),
    "last_sync": (db.execute("SELECT value FROM meta WHERE key='last_sync_ok'").fetchone() or [None])[0],
    "current": {"season": league[1], "status": league[2], "last_week": last_week},
    "managers": load("managers.csv"),
    "records": load("manager_records_all_time.csv"),
    "seasons": load("manager_seasons.csv"),
    "h2h": load("head_to_head.csv"),
    "trades": load("trade_results.csv"),
    "trade_summary": load("trade_results_by_manager.csv"),
    "partners": load("trade_partners.csv"),
    "picks": load("traded_picks.csv"),
    "drafts": load("draft_picks_by_manager.csv"),
    "waivers": load("waivers_by_manager_season.csv"),
    "bids": load("biggest_faab_bids.csv"),
    "league_records": load("league_records.csv"),
    "power": load("power_rankings.csv"),
    "rosters": load("rosters.csv"),
    "ages": load("roster_ages.csv"),
    "future": load("future_picks.csv"),
    "matchups": load("matchups_this_week.csv"),
    "lineups": load("lineup_help.csv"),
    "odds": load("playoff_odds.csv"),
    "team_values": load("team_values.csv"),
    "tips": load("waiver_tips.csv"),
    "drops": load("trending_drops_on_rosters.csv"),
    "free_agents": load("free_agents.csv"),
    "easy_drops": load("easiest_drops.csv"),
    "faab_left": load("faab_left.csv"),
    "signals": load("market_vs_experts.csv"),
    "movers": load("value_movers.csv"),
    "value_history": load("team_value_history.csv"),
    "trade_ideas": load("trade_ideas.csv"),
    "recap": load("weekly_recap.csv"),
    "slots": [p for p in json.loads(league[3]).get("roster_positions") or [] if p in ("QB", "RB", "WR", "TE", "FLEX", "WRRB_FLEX", "REC_FLEX", "SUPER_FLEX")],
    "scouting": json.loads((REPORTS / "scouting.json").read_text(encoding="utf-8")) if (REPORTS / "scouting.json").exists() else [],
    "expert_date": (db.execute("SELECT MAX(date) FROM expert_values").fetchone() or [None])[0]
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='expert_values'").fetchone() else None,
    "values_date": (db.execute("SELECT MAX(date) FROM player_values").fetchone() or [None])[0]
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='player_values'").fetchone() else None,
}
WEB = "--web" in sys.argv   # build the phone app (site folder) instead of dashboard.html
if WEB:
    import web_app
    data = web_app.prepare(data, REPORTS)
payload = json.dumps(data).replace("</", "<\\/")

HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<meta name="claude:search" content="A fantasy football league dashboard for a 10-team dynasty league on Sleeper. Tabs cover this week's matchups and win chances, lineup help, free agents, playoff odds, dynasty values, a trade finder and calculator, manager profiles, rosters, a record book, standings, head-to-head, trades, drafts and waivers. Clean light or dark layout with tables and bar charts.">
<style>
:root{--bg:#f6f6f4;--surface:#ffffff;--text:#191919;--text2:#666666;--line:#e4e4e0;--grid:#efefef;
 --s1:#257de0;--s2:#f47230;--accent-bg:#eaf2fc}
@media (prefers-color-scheme: dark){:root{--bg:#111111;--surface:#191919;--text:#efefef;--text2:#9c9c9c;
 --line:#2e2e2e;--grid:#383838;--s1:#338ced;--s2:#e76624;--accent-bg:#1a2a3d}}
*{box-sizing:border-box}
body{margin:0;font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--text)}
header{padding:20px 28px 0;display:flex;justify-content:space-between;align-items:flex-end;gap:16px;flex-wrap:wrap}
h1{font-size:22px;margin:0}
.sub{color:var(--text2);font-size:13px;margin-top:2px}
.switch{font-size:13px;color:var(--text2);display:flex;gap:6px;align-items:center;cursor:pointer}
nav{display:flex;gap:4px;padding:14px 28px 0;border-bottom:1px solid var(--line);flex-wrap:wrap}
nav button{background:none;border:0;border-bottom:2px solid transparent;padding:8px 12px;font:inherit;color:var(--text2);cursor:pointer}
nav button.on{color:var(--text);border-bottom-color:var(--s1);font-weight:600}
main{padding:20px 28px 40px;max-width:1300px}
section{display:none} section.on{display:block}
.card{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin-bottom:18px}
.card h2{font-size:15px;margin:0 0 4px} .card h3{font-size:13.5px;margin:14px 0 6px}
.card .note{color:var(--text2);font-size:12.5px;margin:0 0 12px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:14px;margin-bottom:18px}
.tile{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.tile .k{color:var(--text2);font-size:12.5px} .tile .v{font-size:24px;font-weight:650;margin-top:2px}
.tile .d{color:var(--text2);font-size:12px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:18px} @media(max-width:900px){.grid2{grid-template-columns:1fr}}
.grid2 > .card{margin-bottom:0} .grid2{margin-bottom:18px}
.controls{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:12px;align-items:center}
select,input{font:inherit;padding:6px 9px;border:1px solid var(--line);border-radius:7px;background:var(--surface);color:var(--text)}
input[type=checkbox]{padding:0}
input[type=search]{min-width:240px}
.tablewrap{overflow:auto;max-height:70vh}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:6px 9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{position:sticky;top:0;background:var(--surface);color:var(--text2);font-weight:600;cursor:pointer;white-space:nowrap;user-select:none}
th:hover{color:var(--text)} td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
tr.me td{background:var(--accent-bg)}
.count{color:var(--text2);font-size:12.5px}
.pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;border:1px solid var(--line);white-space:nowrap}
.pill.champ{border-color:var(--s1);font-weight:600}
.pill.former{font-size:11px;color:var(--text2);padding:0 6px;margin-left:4px;font-weight:400}
ul.scout{margin:0 0 6px;padding-left:20px} ul.scout li{margin:5px 0} .scout-tags{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:4px}
.scout-dl{display:grid;grid-template-columns:150px 1fr;gap:8px 14px;margin:0} .scout-dl dt{color:var(--text2)} .scout-dl dd{margin:0}
.scout-more{margin:6px 0} .scout-more summary{cursor:pointer;color:var(--text2)}
.tchips{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 8px} .tchips:empty{display:none} .tchip{border-radius:999px;font-size:13px} #calc-verdict .small{font-weight:400}
.tcalc{width:100%} .tcalc td,.tcalc th{vertical-align:top;white-space:normal} ul.fix{list-style:none;margin:0;padding:0} ul.fix li{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:6px 0;border-top:1px solid var(--line)} ul.fix li:first-child{border-top:0} ul.fix button{flex:none}
#calc-more h3{margin:18px 0 6px} .lead2{margin:8px 0 2px} #calc-clear{margin-top:12px} #calc-clear[hidden]{display:none}
a.mgr{color:inherit;text-decoration:none;border-bottom:1px dotted var(--text2);cursor:pointer}
a.mgr:hover{color:var(--s1);border-bottom-color:var(--s1)}
.bars{display:grid;grid-template-columns:150px 1fr 64px;gap:6px 10px;align-items:center;font-size:13px}
.bars .lab{white-space:nowrap;overflow:hidden;text-overflow:ellipsis} .bars .lab.me{font-weight:650}
.track{position:relative;height:16px}
.bar{position:absolute;top:2px;height:12px;background:var(--s1);border-radius:0 4px 4px 0}
.bar.neg{background:var(--s2);border-radius:4px 0 0 4px}
.zero{position:absolute;top:-3px;bottom:-3px;width:1px;background:var(--text2)}
.bars .val{text-align:right;font-variant-numeric:tabular-nums;color:var(--text2)}
.legend{display:flex;gap:16px;font-size:12.5px;color:var(--text2);margin-bottom:10px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px;vertical-align:-1px}
#tip{position:fixed;pointer-events:none;background:var(--surface);color:var(--text);border:1px solid var(--line);
 border-radius:8px;padding:8px 10px;font-size:12.5px;box-shadow:0 4px 14px rgba(0,0,0,.15);display:none;max-width:320px;z-index:9}
.h2h td.c{text-align:center;font-variant-numeric:tabular-nums}
.h2h td.w{color:var(--s1);font-weight:600} .h2h td.l{color:var(--s2)}
.small{font-size:12px;color:var(--text2)}
.up{color:var(--s1);font-weight:600} .down{color:var(--s2);font-weight:600}
.recgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(340px,100%),1fr));gap:16px;margin-bottom:12px}
.recgrid .card{margin:0}
.rec1{display:flex;justify-content:space-between;gap:10px;align-items:baseline;margin:6px 0 8px}
.rec1 .big{font-size:24px;font-weight:650;font-variant-numeric:tabular-nums;white-space:nowrap}
.rec1 .who{text-align:right}
.reclist{width:100%;font-size:12.5px} .reclist td{padding:4px 6px} .reclist td.r{color:var(--text2);width:22px}
.posgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(280px,100%),1fr));gap:14px}
.posgrid h3{margin:0 0 4px}
.profile-head{display:flex;gap:12px;align-items:baseline;flex-wrap:wrap;margin-bottom:12px}
.profile-head h2{font-size:20px;margin:0}
.mgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(360px,100%),1fr));gap:12px}
/* phones */
*{min-width:0} body{overflow-x:clip}
@media(max-width:640px){header,nav,main{padding-left:12px;padding-right:12px} .bars{grid-template-columns:96px 1fr 56px}
 nav{overflow-x:auto;flex-wrap:nowrap} nav button{white-space:nowrap;flex:none} input[type=search]{min-width:0;width:100%}
 .card{padding:12px}}
.mcard{display:grid;grid-template-columns:1fr auto 1fr;gap:10px;align-items:center;border:1px solid var(--line);border-radius:10px;padding:12px}
.mside{min-width:0} .mside.meside{font-weight:600} .mproj{font-size:20px;font-weight:650;font-variant-numeric:tabular-nums}
.vs{color:var(--text2);font-size:12px}
:root{--warn-bg:#fff4e0;--warn-line:#e9b45a;--warn-text:#7a4a00}
@media (prefers-color-scheme: dark){:root{--warn-bg:#33270f;--warn-line:#8a6420;--warn-text:#f2c97a}}
/* an explicit light/dark choice from the viewer (e.g. the Claude app) wins over the system setting */
:root[data-theme=light]{--bg:#f6f6f4;--surface:#ffffff;--text:#191919;--text2:#666666;--line:#e4e4e0;--grid:#efefef;
 --s1:#257de0;--s2:#f47230;--accent-bg:#eaf2fc;--warn-bg:#fff4e0;--warn-line:#e9b45a;--warn-text:#7a4a00}
:root[data-theme=dark]{--bg:#111111;--surface:#191919;--text:#efefef;--text2:#9c9c9c;--line:#2e2e2e;--grid:#383838;
 --s1:#338ced;--s2:#e76624;--accent-bg:#1a2a3d;--warn-bg:#33270f;--warn-line:#8a6420;--warn-text:#f2c97a}
.banner{border-radius:10px;padding:10px 14px;margin-bottom:16px;font-size:13.5px;border:1px solid var(--line);background:var(--surface)}
.warnbanner{background:var(--warn-bg);border-color:var(--warn-line);color:var(--warn-text)}
.warn{color:var(--warn-text);font-size:12.5px}
.chip{display:inline-block;font-size:11.5px;color:var(--text2);border:1px solid var(--line);border-radius:999px;padding:0 8px;margin-bottom:6px}
.spark{display:block}
.lineup{margin-top:6px} .lineup summary{cursor:pointer;color:var(--text2);font-size:13px;padding:6px 0}
.lrow{display:grid;grid-template-columns:minmax(0,1fr) 46px minmax(0,1fr);gap:6px;align-items:center;padding:5px 0;border-top:1px solid var(--line);font-size:13px}
.lrow .chip{margin:0;padding:0;text-align:center} .lp{display:flex;justify-content:space-between;gap:6px} .lp .small{display:block} .lp b{font-variant-numeric:tabular-nums;white-space:nowrap;flex:none}
button{font:inherit;padding:6px 12px;border:1px solid var(--line);border-radius:7px;background:var(--surface);color:var(--text);cursor:pointer}
button:hover{border-color:var(--s1)}
nav button{background:none;border:0;border-bottom:2px solid transparent;border-radius:0;padding:8px 12px;color:var(--text2)}
nav button:not(.on):hover{border-bottom-color:transparent;color:var(--text)}
nav button.on{color:var(--text);border-bottom-color:var(--s1)}
</style></head><body>
<header><div><h1 id="title"></h1><div class="sub" id="sub"></div></div>
<label class="switch"><input type="checkbox" id="show-former"> Show former managers</label></header>
<nav id="nav"></nav>
<main>
<div id="stale"></div>
<section id="overview">
  <div class="tiles" id="tiles"></div>
  <div class="card"><h2 id="power-title">Power rankings</h2>
    <p class="note">Ranked by all-play record (60%), points per game (25%) and the last 3 weeks (15%). All-play = your record if you played every team every week. Luck = actual wins minus the wins your all-play record says you "should" have.</p>
    <div class="tablewrap" id="t-power"></div></div>
  <div class="grid2">
    <div class="card"><h2>All-time win percentage</h2><p class="note">Regular season games only. Hover a bar for details.</p><div class="bars" id="winbars"></div></div>
    <div class="card"><h2>All-time luck</h2><p class="note">Wins above or below what each manager's all-play record predicts. Hover for details.</p>
      <div class="legend"><span><i style="background:var(--s1)"></i>Luckier than expected</span><span><i style="background:var(--s2)"></i>Unluckier</span></div>
      <div class="bars" id="luckbars"></div></div>
  </div>
  <div class="card"><h2>Champions</h2><p class="note">Winners bracket results.</p><div id="champs"></div></div>
</section>
<section id="week">
  <div id="my-warn"></div>
  <div class="card" id="recap-card"><h2 id="recap-title">Weekly recap</h2>
    <p class="note">Awards from the last finished week. "Copy for group chat" puts a text version on your clipboard.</p>
    <div class="controls"><button id="recap-copy" type="button">Copy for group chat</button><span class="small" id="recap-copied"></span></div>
    <div class="tablewrap" id="t-recap"></div></div>
  <div class="card"><h2 id="week-title">This week</h2><div id="live-status" class="small"></div>
    <p class="note" id="week-note">Expected = points already scored by players whose games have started + Sleeper projections (scored with your league's settings) for starters still to play. Win chances account for how much each team's score can still swing. As of the last update - run the updater for fresh numbers.</p>
    <div id="matchups"></div></div>
  <div class="card"><h2>Lineup help</h2><p class="note">Swaps that would raise each team's projected score, using only players whose games haven't started (taxi and IR excluded).</p>
    <div class="tablewrap" id="t-lineups"></div></div>
  <div class="card"><h2>Playoff &amp; title odds</h2><p class="note" id="odds-note">The rest of the season simulated 10,000 times using projections and each team's score swings. Seeds go by record, then points for.</p>
    <div class="tablewrap" id="t-odds"></div></div>
  <div class="grid2">
    <div class="card"><h2>Waiver tips</h2><p class="note">Players being added most across all Sleeper leagues in the last 24 hours who are free agents in your league.</p><div class="tablewrap" id="t-tips"></div></div>
    <div class="card"><h2>Being dropped elsewhere</h2><p class="note">Players on rosters in your league that other Sleeper leagues are dropping most - worth a second look.</p><div class="tablewrap" id="t-drops"></div></div>
  </div>
</section>
<section id="freeagents">
  <div class="card"><h2>Best free agents for your team</h2><p class="note" id="fa-top-note"></p><div class="tablewrap" id="t-fa-top"></div></div>
  <div class="card"><h2>All free agents</h2>
    <p class="note">Unclaimed players worth a look. Projections and scores use your league's scoring. Recent average = last 3 games played in the past 5 weeks. Snap % = share of his team's offensive plays he was on the field for. Value = average of market and expert dynasty value.</p>
    <div class="controls"><select id="fa-pos"><option value="">All positions</option><option>QB</option><option>RB</option><option>WR</option><option>TE</option></select>
      <label><input type="checkbox" id="fa-healthy"> Hide injured</label>
      <input type="search" id="fa-q" placeholder="Search players or teams..."><span class="count" id="fa-count"></span></div>
    <div class="tablewrap" id="t-fa"></div></div>
  <div class="grid2">
    <div class="card"><h2>Your easiest drops</h2><p class="note">Your bench players with the least dynasty value, leaving out anyone in your best lineup, on IR or on the taxi squad. Check the news before you cut someone.</p><div class="tablewrap" id="t-fa-drops"></div></div>
    <div class="card"><h2>FAAB left</h2><p class="note">What each team can still bid, and open active roster spots.</p><div class="tablewrap" id="t-faab"></div></div>
  </div>
</section>
<section id="values">
  <div class="controls"><label>Value source <select id="value-src">
    <option value="blend">Blend (market + experts)</option><option value="market">Market – FantasyCalc trades</option>
    <option value="expert">Experts – FantasyPros consensus</option></select></label><span class="small" id="src-note"></span></div>
  <div class="card"><h2>Dynasty team value</h2><p class="note" id="values-note"></p>
    <div class="legend"><span><i style="background:var(--s1)"></i>Players</span><span><i style="background:var(--s2)"></i>Future picks</span></div>
    <div class="bars" id="valuebars"></div></div>
  <div class="card"><h2>Trade calculator</h2><p class="note">Pick two teams and tick the players and picks each one gives. The best player in a deal counts extra, so several smaller pieces don't simply add up to a star. A gap under 10% is fair.</p>
    <div class="grid2" style="margin-bottom:0">
      <div><div class="controls"><select id="calc-a"></select><b id="calc-a-total"></b></div><div class="tchips" id="calc-a-picked"></div><div class="tablewrap" style="max-height:420px" id="calc-a-list"></div></div>
      <div><div class="controls"><select id="calc-b"></select><b id="calc-b-total"></b></div><div class="tchips" id="calc-b-picked"></div><div class="tablewrap" style="max-height:420px" id="calc-b-list"></div></div>
    </div><p class="small" id="calc-checked" style="margin:8px 0 0" hidden></p><div id="calc-verdict" style="font-weight:600;margin:12px 0 0"></div><div id="calc-more"></div><button type="button" id="calc-clear" hidden>Clear trade</button></div>
  <div class="grid2">
    <div class="card"><h2>Buy low</h2><p class="note">Players on other teams that experts value at least 20% above their market (trade) price. Market price is what you'd likely pay. If a player is hurt, the gap may only mean the expert rankings haven't caught up with the news yet.</p><div class="tablewrap" id="t-buy"></div></div>
    <div class="card"><h2>Sell high</h2><p class="note">Rostered players the market values at least 20% above the experts. Others may pay more than experts think they're worth.</p><div class="tablewrap" id="t-sell"></div></div>
  </div>
  <div class="card"><h2>Trade finder</h2><p class="note">Deals where each side sends depth from a position they're strong at to a team that's weaker there, with values within 12%. When two players go for one, the gap includes the calculator's star adjustment. Ranks compare each team's starting-lineup value at that position. Ideas to start a conversation, not guarantees.</p>
    <div class="controls"><label>Ideas for <select id="ti-mgr"></select></label></div>
    <div class="tablewrap" id="t-ideas"></div></div>
  <div class="grid2">
    <div class="card"><h2>Rising (last 30 days)</h2><p class="note">Rostered players whose market value (FantasyCalc) rose most.</p><div class="tablewrap" id="t-risers"></div></div>
    <div class="card"><h2>Falling (last 30 days)</h2><p class="note">Rostered players whose market value fell most.</p><div class="tablewrap" id="t-fallers"></div></div>
  </div>
  <div class="card"><h2>Team value over time</h2><p class="note" id="hist-note"></p>
    <div class="controls"><label>Team <select id="hist-mgr"></select></label></div>
    <div id="hist-legend" class="legend"></div><div id="hist-chart"></div></div>
  <div class="card"><h2>Team value by position</h2><p class="note">Market values (FantasyCalc).</p><div class="tablewrap" id="t-teamvalues"></div></div>
</section>
<section id="managers">
  <div class="controls"><label>Manager <select id="prof-mgr"></select></label></div>
  <div id="profile"></div>
</section>
<section id="rosters">
  <div class="card"><h2>Team roster</h2><p class="note">Started points = points scored in this manager's lineup this season.</p>
    <div class="controls"><select id="roster-mgr"></select></div><div class="posgrid" id="roster-view"></div></div>
  <div class="card"><h2>Roster age</h2><p class="note">Production-weighted age = average age of the players who scored this season's started points, so it reflects who's actually carrying the team. Click a column to sort.</p>
    <div class="tablewrap" id="t-ages"></div></div>
  <div class="card"><h2>Future draft picks</h2><p class="note">Which team owns each upcoming rookie pick, after every trade. Picks a team got from someone else show who they came from.</p>
    <div class="tablewrap" id="t-future"></div></div>
</section>
<section id="records">
  <div class="card"><h2>Records you hold</h2><p class="note" id="my-records-note"></p><div id="my-records"></div></div>
  <div class="controls"><label><input type="checkbox" id="rec-mine"> Only show lists I'm on</label>
    <label>Show <select id="rec-n"><option value="5">top 5</option><option value="10">top 10</option></select></label></div>
  <div class="recgrid" id="rec-grid"></div>
  <p class="small">Game records count regular season and playoff games (not consolation games) in weeks Sleeper has finished scoring.
  Season records use finished regular seasons. Streaks count regular season games and can carry over between seasons.</p>
</section>
<section id="standings"><div class="card"><h2>All-time standings</h2><p class="note">Click a column to sort. Your row is highlighted.</p><div class="tablewrap" id="t-standings"></div></div></section>
<section id="seasons"><div class="card"><h2>Season by season</h2>
  <div class="controls"><label>Season <select id="season-pick"></select></label><label>or manager <select id="season-mgr"></select></label></div>
  <div class="tablewrap" id="t-seasons"></div></div></section>
<section id="h2h"><div class="card"><h2>Head-to-head</h2><p class="note">Each row is that manager's regular season record against the column's manager. Hover a cell for points and playoff games.</p>
  <div class="tablewrap" id="t-h2h"></div></div></section>
<section id="trades">
  <div class="card"><h2>Who's winning their trades</h2>
  <p class="note">Net started points from trades: what a manager's incoming players scored in their lineup, minus what the players they sent away scored for the other side. Hover a bar for their record.</p>
  <div class="legend"><span><i style="background:var(--s1)"></i>Gained points</span><span><i style="background:var(--s2)"></i>Gave up points</span></div>
  <div class="bars" id="tradebars"></div></div>
  <div class="card"><h2>Every trade</h2>
  <p class="note">[numbers] are started points each asset scored for its new manager. A side "won" by 25+ started points. Dynasty trades can still swing while players remain on rosters.</p>
  <div class="controls"><select id="trade-mgr"></select><select id="trade-season"></select><input type="search" id="trade-q" placeholder="Search players or picks..."><span class="count" id="trade-count"></span></div>
  <div class="tablewrap" id="t-trades"></div></div>
  <div class="card"><h2>Traded draft picks</h2><div class="controls"><select id="pick-mgr"></select></div><div class="tablewrap" id="t-picks"></div></div>
</section>
<section id="drafts"><div class="card"><h2>Draft picks</h2>
  <p class="note">Started points = what the player scored in the lineup of the manager who drafted him.</p>
  <div class="controls"><select id="draft-mgr"></select><select id="draft-season"></select><input type="search" id="draft-q" placeholder="Search players..."><span class="count" id="draft-count"></span></div>
  <div class="tablewrap" id="t-drafts"></div></div></section>
<section id="waivers">
  <div class="card"><h2>Waivers and free agents by season</h2><div class="controls"><select id="wv-season"></select></div><div class="tablewrap" id="t-waivers"></div></div>
  <div class="card"><h2>Biggest FAAB bids</h2><div class="tablewrap" id="t-bids"></div></div>
</section>
</main>
<div id="tip"></div>
<script>
const D = __DATA__;
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const num = v => v !== "" && v !== null && v !== undefined && !isNaN(v);
const signed = (v, d = 1) => (v > 0 ? "+" : "") + (+v).toFixed(d);
const tip = $("tip");
function showTip(e, html){ tip.innerHTML = html; tip.style.display = "block";
  const x = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8), y = Math.min(e.clientY + 14, innerHeight - tip.offsetHeight - 8);
  tip.style.left = x + "px"; tip.style.top = y + "px"; }
function hideTip(){ tip.style.display = "none"; }

// ---- current vs former managers
const statusOf = {}; D.managers.forEach(m => statusOf[m.manager] = m.status);
const store = {get: k => { try { return localStorage.getItem(k); } catch (e) { return null; } },
               set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) {} }};
let showFormer = store.get("showFormer") === "1";
$("show-former").checked = showFormer;
const visible = name => showFormer || statusOf[name] !== "former";
const tag = name => statusOf[name] === "former" ? '<span class="pill former">former</span>' : "";
const mlink = name => name ? `<a class="mgr" data-m="${esc(name)}">${esc(name)}</a>${tag(name)}` : "";
const isMe = r => r.manager === D.me;
const allManagers = D.managers.map(m => m.manager).sort((a, b) => a.localeCompare(b, undefined, {sensitivity:"base"}));
const visibleManagers = () => allManagers.filter(visible);
const seasonList = [...new Set(D.seasons.map(r => r.season))].sort().reverse();
function options(sel, values, allLabel, keep = true){
  const prev = sel.value;
  sel.innerHTML = (allLabel ? `<option value="">${allLabel}</option>` : "") + values.map(v => `<option>${esc(v)}</option>`).join("");
  if (keep && values.includes(prev)) sel.value = prev;
}

$("title").textContent = D.league;
const cur = D.current;
const syncTime = D.last_sync ? new Date(D.last_sync) : null;
const fmtTime = d => d.toLocaleString(undefined, {month:"short", day:"numeric", hour:"numeric", minute:"2-digit"});
$("sub").textContent = `Sleeper data downloaded ${syncTime ? fmtTime(syncTime) : "(unknown)"} · ${cur.season} season ${cur.status === "complete" ? "complete" : cur.last_week ? "scored through week " + cur.last_week : "not started yet"}`;
// warn when the data is old: checked when the page is opened, so it also catches a page left open for days
(function staleCheck(){
  const hours = syncTime ? (Date.now() - syncTime) / 36e5 : 999;
  const limit = cur.status === "complete" ? 24 * 8 : 30;   // offseason: weekly is fine
  const online = location.protocol !== "file:";            // the copy published to claude.ai for your phone
  const age = hours > 48 ? Math.round(hours / 24) + " days" : Math.round(hours) + " hours";
  $("stale").innerHTML = hours > limit
    ? `<div class="banner warnbanner"><b>⚠ This data is ${age} old.</b> ` + (online
        ? "This online copy is a snapshot - the dashboard on your computer updates daily. Ask Claude to republish it for fresh numbers."
        : "The daily update may not have run (computer off or no internet). Double-click <b>Update Sleeper data.bat</b> for fresh numbers.") + "</div>" : "";
})();

// ---- tabs
const TABS = [["overview","Overview"],["week","This week"],["freeagents","Free agents"],["values","Values"],["managers","Managers"],["rosters","Rosters"],["records","Record book"],["standings","All-time standings"],
  ["seasons","Seasons"],["h2h","Head-to-head"],["trades","Trades"],["drafts","Drafts"],["waivers","Waivers"]];
function openTab(id){ document.querySelectorAll("nav button").forEach(x => x.classList.toggle("on", x.dataset.id === id));
  document.querySelectorAll("section").forEach(s => s.classList.toggle("on", s.id === id)); history.replaceState(null, "", "#" + id); }
TABS.forEach(([id, label]) => { const b = document.createElement("button"); b.textContent = label; b.dataset.id = id;
  b.onclick = () => openTab(id); $("nav").appendChild(b); });
openTab(TABS.some(t => t[0] === location.hash.slice(1)) ? location.hash.slice(1) : D.web ? "week" : "overview");

// clicking any manager name opens their profile
document.addEventListener("click", e => { const a = e.target.closest("a.mgr"); if (!a) return; e.preventDefault();
  const m = a.dataset.m;
  if (!visible(m)) { showFormer = true; $("show-former").checked = true; store.set("showFormer", "1"); renderAll(); }
  $("prof-mgr").value = m; renderProfile(); openTab("managers"); scrollTo(0, 0); });

// ---- sortable table
function table(el, rows, cols, opts = {}){
  let sortKey = opts.sort, dir = opts.dir || -1;
  function draw(){
    const r = [...rows];
    if (sortKey) r.sort((a, b) => { const x = a[sortKey], y = b[sortKey];
      return (num(x) && num(y) ? (x - y) : String(x ?? "").localeCompare(String(y ?? ""), undefined, {numeric:true})) * dir; });
    el.innerHTML = `<table><thead><tr>${cols.map(c => `<th class="${c.num ? "num" : ""}" data-k="${c.k}">${esc(c.l)}${sortKey === c.k ? (dir > 0 ? " ▲" : " ▼") : ""}</th>`).join("")}</tr></thead>
      <tbody>${r.map(row => `<tr class="${opts.me && opts.me(row) ? "me" : ""}">${cols.map(c => `<td class="${c.num ? "num" : ""}">${c.f ? c.f(row) : esc(row[c.k])}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
    el.querySelectorAll("th").forEach(th => th.onclick = () => { const k = th.dataset.k; dir = sortKey === k ? -dir : -1; sortKey = k; draw(); });
  }
  draw();
}
const M = r => mlink(r.manager);

function bars(el, rows, value, fmt, tipHtml, diverging){
  const vals = rows.map(value), max = Math.max(...vals.map(Math.abs)) || 1;
  el.innerHTML = rows.map((r, i) => {
    const v = vals[i], w = Math.abs(v) / max * (diverging ? 50 : 100);
    const pos = diverging ? (v >= 0 ? `left:50%;width:${w}%` : `left:${50 - w}%;width:${w}%`) : `left:0;width:${w}%`;
    return `<div class="lab ${isMe(r) ? "me" : ""}">${mlink(r.manager)}</div>
      <div class="track" data-i="${i}">${diverging ? '<div class="zero" style="left:50%"></div>' : ""}<div class="bar ${v < 0 ? "neg" : ""}" style="${pos}"></div></div>
      <div class="val">${fmt(v)}</div>`; }).join("");
  el.querySelectorAll(".track").forEach(t => { const r = rows[t.dataset.i];
    t.onmousemove = e => showTip(e, tipHtml(r)); t.onmouseleave = hideTip; });
}
const recStr = r => `${r.wins}-${r.losses}${+r.ties ? "-" + r.ties : ""}`;

// ================= overview
function renderOverview(){
  const mine = D.records.find(isMe) || {};
  const mySeasons = D.seasons.filter(isMe);
  const myTrades = D.trade_summary.find(isMe) || {};
  const myPower = D.power.find(isMe);
  $("tiles").innerHTML = [
    ["Your championships", mine.championships ?? 0, mySeasons.filter(s => s.final_result === "CHAMPION").map(s => s.season).join(", ") || "none yet"],
    ["Your all-time record", recStr(mine), `${(+mine.win_pct * 100).toFixed(1)}% · ${mine.playoff_appearances} playoff trips`],
    ["Your power ranking", myPower ? "#" + myPower.rank : "–", myPower ? `${cur.season}, through week ${myPower.through_week}` : ""],
    ["Your all-time luck", signed(+mine.luck || 0) + " wins", `all-play ${(+mine.all_play_pct * 100).toFixed(1)}%`],
    ["Your trades", myTrades.trades ?? 0, `${myTrades.won ?? 0} won · ${myTrades.lost ?? 0} lost · net ${Math.round(myTrades.net_started_points ?? 0)} pts`],
  ].map(([k, v, d]) => `<div class="tile"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div><div class="d">${esc(d)}</div></div>`).join("");

  if (D.power.length) {
    $("power-title").textContent = `Power rankings – ${cur.season}, through week ${D.power[0].through_week}`;
    table($("t-power"), D.power, [
      {k:"rank", l:"#", num:1},
      {k:"change", l:"Move", f:r => r.change === "" ? "" : +r.change > 0 ? `<span class="up">▲ ${r.change}</span>` : +r.change < 0 ? `<span class="down">▼ ${-r.change}</span>` : '<span class="small">–</span>'},
      {k:"manager", l:"Manager", f:r => mlink(r.manager) + (r.team_name !== r.manager ? `<div class="small">${esc(r.team_name)}</div>` : "")},
      {k:"record", l:"Record"}, {k:"all_play", l:"All-play"}, {k:"points_per_game", l:"PPG", num:1}, {k:"last_3_avg", l:"Last 3 avg", num:1},
      {k:"luck", l:"Luck", num:1, f:r => signed(+r.luck)}, {k:"toughest_loss", l:"Toughest loss", f:r => `<span class="small">${esc(r.toughest_loss)}</span>`},
    ], {sort:"rank", dir:1, me:isMe});
  } else { $("t-power").innerHTML = '<p class="small">No games scored yet this season.</p>'; }

  const recs = D.records.filter(r => visible(r.manager));
  bars($("winbars"), [...recs].sort((a, b) => b.win_pct - a.win_pct), r => +r.win_pct, v => (v * 100).toFixed(1) + "%",
    r => `<b>${esc(r.manager)}</b><br>${recStr(r)} over ${r.seasons} seasons<br>${r.points_for_per_game} points per game<br>${r.championships} titles · ${r.playoff_appearances} playoff trips`);
  bars($("luckbars"), [...recs].sort((a, b) => b.luck - a.luck), r => +r.luck, v => signed(v),
    r => `<b>${esc(r.manager)}</b><br>Actual wins: ${r.wins}<br>Expected from all-play: ${r.expected_wins}<br>All-play record ${r.all_play_wins}-${r.all_play_losses} (${(r.all_play_pct * 100).toFixed(1)}%)`, true);

  const champs = D.seasons.filter(s => s.final_result === "CHAMPION").sort((a, b) => b.season - a.season);
  $("champs").innerHTML = `<table><tbody>${cur.status !== "complete" ? `<tr><td>${cur.season}</td><td colspan="2" class="small">In progress</td></tr>` : ""}
    ${champs.map(c => { const ru = D.seasons.find(s => s.season === c.season && s.final_result === "2nd place");
      return `<tr class="${isMe(c) ? "me" : ""}"><td>${c.season}</td><td><b>${mlink(c.manager)}</b><div class="small">${esc(c.team_name)} · ${c.wins}-${c.losses}</div></td>
      <td class="small">beat ${ru ? mlink(ru.manager) : "?"} in the final</td></tr>`; }).join("")}</tbody></table>`;
}

// ================= manager profiles
function renderProfileOptions(){
  const sel = $("prof-mgr"), prev = sel.value || D.me;
  options(sel, visibleManagers(), "", false);
  sel.value = visibleManagers().includes(prev) ? prev : D.me;
}
// the scouting report: patterns worked out by scouting.py, each with its evidence
const STRONG = {high: "Based on plenty of trades", medium: "Based on a fair number of trades", low: "Based on few trades"};
function scoutCard(m){
  const s = (D.scouting || []).find(x => x.manager === m); if (!s) return "";
  const list = (title, items, cls = "") => items.length ? `<h3>${title}</h3><ul class="scout ${cls}">${items.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
  const w = s.with_me, clear = s.traits.filter(t => t.t !== "No strong lean"), none = s.traits.filter(t => t.t === "No strong lean").map(t => t.k.toLowerCase());
  return `<div class="card" id="scout-card"><h2>${s.me ? "What rivals can see in you" : "Scouting report"}</h2>
    <p class="note">${STRONG[s.confidence]} (${s.trades}). Only finished trades are on record: Sleeper doesn't show offers that were turned down. "Won" means at least 25 more started points since the trade, which favors teams playing for this season.</p>
    <div class="scout-tags">${[s.state, ...s.tags].map(t => `<span class="pill">${esc(t)}</span>`).join(" ")}</div>
    ${list("How to approach them", s.approach)}<h3>What's changed</h3><ul class="scout">${[...s.changed.shifts, s.changed.pace].map(x => `<li>${esc(x)}</li>`).join("")}</ul>
    ${s.changed.trades.length ? `<details class="scout-more"><summary>Latest trades</summary><ul class="scout">${s.changed.trades.map(x => `<li>${esc(x)}</li>`).join("")}</ul></details>` : ""}
    ${s.changed.month ? `<details class="scout-more"><summary>Pickups in the last 30 days (${s.changed.month})</summary><ul class="scout">${s.changed.pickups.map(x => `<li>${esc(x)}</li>`).join("")}</ul>${s.changed.month > s.changed.pickups.length ? `<p class="small">Showing the latest ${s.changed.pickups.length}.</p>` : ""}</details>` : `<p class="small">No pickups in the last 30 days.</p>`}${list("Be careful", s.care, "care")}${list("Where your teams fit", s.fit)}${list("Similar-value trades to try", s.offers)}
    ${s.me ? "" : `<h3>You and them</h3><p>${w.n ? `${w.n} trade${w.n === 1 ? "" : "s"}: you won ${w.won}, lost ${w.lost}, ${w.even} even or too early. Net ${signed(w.net, 0)} started points for you. They sent the offer in ${w.sent}.` : "You haven't traded with each other yet."}</p>`}
    <h3>Patterns and evidence</h3><dl class="scout-dl">${clear.map(t => `<dt>${esc(t.k)}</dt><dd><b>${esc(t.t)}</b><div class="small">${esc(t.e)}</div></dd>`).join("")}</dl>
    ${none.length ? `<p class="small">No clear pattern in: ${esc(none.join(", "))}.</p>` : ""}</div>`;
}
function sideOf(t, m){ for (const i of [1, 2, 3]) if (t["manager_" + i] === m) return i; return 0; }
function renderProfile(){
  const m = $("prof-mgr").value; if (!m) return;
  const info = D.managers.find(x => x.manager === m) || {};
  const rec = D.records.find(r => r.manager === m) || {};
  const seasons = D.seasons.filter(r => r.manager === m).sort((a, b) => b.season - a.season);
  const ts = D.trade_summary.find(r => r.manager === m) || {};
  const pw = D.power.find(r => r.manager === m);
  const h2h = D.h2h.filter(r => r.manager === m && (+r.reg_season_wins + +r.reg_season_losses) >= 3)
    .map(r => ({...r, pct: (+r.reg_season_wins + r.reg_season_ties / 2) / (+r.reg_season_wins + +r.reg_season_losses + +r.reg_season_ties)}));
  const bestVs = [...h2h].sort((a, b) => b.pct - a.pct).slice(0, 3), worstVs = [...h2h].sort((a, b) => a.pct - b.pct).slice(0, 3);
  const partners = D.partners.filter(p => p.manager_1 === m || p.manager_2 === m).slice(0, 3)
    .map(p => ({who: p.manager_1 === m ? p.manager_2 : p.manager_1, n: p.trades}));
  const trades = D.trades.map(t => { const i = sideOf(t, m); if (!i) return null;
      const mineP = +t["manager_" + i + "_started_points"];
      const other = Math.max(...[1, 2, 3].filter(j => j !== i && t["manager_" + j]).map(j => +t["manager_" + j + "_started_points"]));
      return {t, i, net: mineP - other}; }).filter(x => x && x.t.verdict !== "too early to tell");
  const bestT = [...trades].sort((a, b) => b.net - a.net).slice(0, 3), worstT = [...trades].sort((a, b) => a.net - b.net).slice(0, 3);
  const picks = D.drafts.filter(r => r.manager === m);
  const bestP = [...picks].sort((a, b) => b.started_points_for_drafter - a.started_points_for_drafter).slice(0, 5);
  const earlyRound = r => r.draft === "startup" ? +r.round <= 3 : +r.round === 1;
  const misses = picks.filter(r => earlyRound(r) && r.season !== cur.season).sort((a, b) => a.started_points_for_drafter - b.started_points_for_drafter).slice(0, 5);
  const held = D.league_records.filter(r => r.manager === m && r.rank === "1");
  const listed = D.league_records.filter(r => r.manager === m).length;
  const tradeLine = x => { const t = x.t, i = x.i;
    const others = [1, 2, 3].filter(j => j !== i && t["manager_" + j]);
    return `<tr><td class="small">${esc(t.date)}</td><td class="num"><b>${signed(x.net, 0)}</b></td>
      <td>Got: ${esc(t["manager_" + i + "_received"])}<div class="small">Sent to ${others.map(j => mlink(t["manager_" + j])).join(", ")}: ${others.map(j => esc(t["manager_" + j + "_received"])).join(" / ")}</div></td></tr>`; };
  const pickLine = r => `<tr><td class="small">${r.season} ${esc(r.draft)} ${esc(r.pick)}</td><td>${esc(r.player)} <span class="small">${esc(r.position)}</span></td>
    <td class="num">${(+r.started_points_for_drafter).toFixed(0)}</td><td class="small">${r.still_on_drafting_team === "yes" ? "still on team" : "now: " + esc(r.currently_rostered_by)}</td></tr>`;
  const vsLine = r => `<tr><td>${mlink(r.opponent)}</td><td class="num">${r.reg_season_wins}-${r.reg_season_losses}${+r.reg_season_ties ? "-" + r.reg_season_ties : ""}</td><td class="small">avg ${r.avg_points_for}–${r.avg_points_against}</td></tr>`;

  $("profile").innerHTML = `
  <div class="profile-head"><h2>${esc(m)}</h2>${tag(m)}<span class="small">${info.current_team_name ? esc(info.current_team_name) + " · " : ""}in the league ${info.first_season}–${info.last_season === cur.season && info.status === "current" ? "now" : info.last_season}</span></div>
  <div class="tiles">
    <div class="tile"><div class="k">Record</div><div class="v">${recStr(rec)}</div><div class="d">${(+rec.win_pct * 100).toFixed(1)}% over ${rec.seasons} seasons</div></div>
    <div class="tile"><div class="k">Championships</div><div class="v">${rec.championships}</div><div class="d">${rec.finals} finals · ${rec.playoff_appearances} playoff trips</div></div>
    <div class="tile"><div class="k">Points per game</div><div class="v">${rec.points_for_per_game}</div><div class="d">best week ${esc(rec.best_week)}</div></div>
    <div class="tile"><div class="k">Luck</div><div class="v">${signed(+rec.luck)}</div><div class="d">all-play ${(+rec.all_play_pct * 100).toFixed(1)}%</div></div>
    <div class="tile"><div class="k">Trades</div><div class="v">${ts.trades ?? 0}</div><div class="d">${ts.won ?? 0} won · ${ts.lost ?? 0} lost · net ${Math.round(ts.net_started_points ?? 0)} pts</div></div>
    ${pw ? `<div class="tile"><div class="k">Power ranking</div><div class="v">#${pw.rank}</div><div class="d">${cur.season} · ${pw.record}</div></div>` : ""}
  </div>
  ${scoutCard(m)}
  <div class="card"><h2>Season by season</h2><div class="tablewrap" id="prof-seasons"></div></div>
  <div class="grid2">
    <div class="card"><h2>Rivals</h2><p class="note">Regular season, opponents faced 3+ times.</p>
      <h3>Best against</h3><table class="reclist"><tbody>${bestVs.map(vsLine).join("")}</tbody></table>
      <h3>Worst against</h3><table class="reclist"><tbody>${worstVs.map(vsLine).join("")}</tbody></table>
      <h3>Favorite trade partners</h3><table class="reclist"><tbody>${partners.map(p => `<tr><td>${mlink(p.who)}</td><td class="num">${p.n} trades</td></tr>`).join("") || '<tr><td class="small">none</td></tr>'}</tbody></table></div>
    <div class="card"><h2>Records held</h2><p class="note">${held.length} league record${held.length === 1 ? "" : "s"} · on the top-10 lists ${listed} times.</p>
      <table class="reclist"><tbody>${held.map(r => `<tr><td>${esc(r.category)}</td><td class="num"><b>${esc(r.value)}</b></td><td class="small">${r.season}${r.week !== "" ? " wk " + r.week : ""}${r.opponent ? " vs " + esc(r.opponent) : ""}</td></tr>`).join("") || '<tr><td class="small">none yet</td></tr>'}</tbody></table></div>
  </div>
  <div class="grid2">
    <div class="card"><h2>Best trades</h2><p class="note">Net started points gained (excludes trades too recent to judge).</p><table class="reclist"><tbody>${bestT.map(tradeLine).join("") || '<tr><td class="small">none</td></tr>'}</tbody></table></div>
    <div class="card"><h2>Worst trades</h2><p class="note">Net started points given up.</p><table class="reclist"><tbody>${worstT.map(tradeLine).join("") || '<tr><td class="small">none</td></tr>'}</tbody></table></div>
  </div>
  <div class="grid2">
    <div class="card"><h2>Best draft picks</h2><p class="note">Most started points for this manager.</p><table class="reclist"><tbody>${bestP.map(pickLine).join("") || '<tr><td class="small">none</td></tr>'}</tbody></table></div>
    <div class="card"><h2>Biggest draft misses</h2><p class="note">Early picks (startup rounds 1–3, rookie round 1) that scored the least for this manager. This season's rookies aren't judged yet.</p><table class="reclist"><tbody>${misses.map(pickLine).join("") || '<tr><td class="small">none</td></tr>'}</tbody></table></div>
  </div>`;
  table($("prof-seasons"), seasons, [
    {k:"season", l:"Season"}, {k:"team_name", l:"Team name"}, {k:"wins", l:"W", num:1}, {k:"losses", l:"L", num:1},
    {k:"points_for", l:"Points for", num:1}, {k:"regular_season_rank", l:"Reg. season rank", num:1},
    {k:"final_result", l:"Result", f:r => r.final_result === "CHAMPION" ? '<span class="pill champ">Champion</span>' : esc(r.final_result)},
    {k:"all_play_pct", l:"All-play %", num:1, f:r => (r.all_play_pct * 100).toFixed(1)}, {k:"luck", l:"Luck", num:1, f:r => signed(+r.luck)},
  ], {sort:"season"});
}
$("prof-mgr").onchange = renderProfile;

// ================= rosters
const POS = ["QB", "RB", "WR", "TE"];
function renderRosters(){
  const current = allManagers.filter(m => statusOf[m] === "current");
  const sel = $("roster-mgr"), prev = sel.value || D.me;
  options(sel, current, "", false); sel.value = current.includes(prev) ? prev : D.me;
  drawRoster();
  table($("t-ages"), D.ages, [
    {k:"manager", l:"Manager", f:M}, {k:"players", l:"Players", num:1}, {k:"avg_age", l:"Avg age", num:1},
    {k:"production_weighted_age", l:"Production-weighted age", num:1}, {k:"avg_age_starters", l:"Starters", num:1},
    ...POS.map(p => ({k:"avg_age_" + p, l:p, num:1})),
  ], {sort:"avg_age", dir:1, me:isMe});

  // future picks grid: teams x seasons
  const seasons = [...new Set(D.future.map(r => r.season))].sort();
  const ord = n => ({1:"1st",2:"2nd",3:"3rd"}[n] || n + "th");
  const rows = current.map(mgr => { const row = {manager: mgr, total: 0};
    seasons.forEach(s => { const own = D.future.filter(r => r.season === s && r.current_owner === mgr).sort((a, b) => a.round - b.round);
      row[s] = own.length; row["_" + s] = own; row.total += own.length; });
    return row; });
  table($("t-future"), rows, [
    {k:"manager", l:"Manager", f:M},
    ...seasons.map(s => ({k:s, l:s, num:0, f:r => `<b>${r[s]}</b> <span class="small">picks</span><div class="small">${r["_" + s].map(p =>
      p.original_owner === r.manager ? ord(p.round) : `${ord(p.round)} (from ${esc(p.original_owner)})`).join(", ")}</div>`})),
    {k:"total", l:"Total", num:1},
  ], {sort:"total", me:isMe});
}
function drawRoster(){
  const m = $("roster-mgr").value;
  const mine = D.rosters.filter(r => r.manager === m);
  const age = D.ages.find(a => a.manager === m) || {};
  const groups = [...POS, "Other"].map(p => [p, mine.filter(r => p === "Other" ? !POS.includes(r.position) : r.position === p)]).filter(g => g[1].length);
  $("roster-view").innerHTML = `<p class="small" style="grid-column:1/-1;margin:0">${mine.length} players · average age ${age.avg_age} · production-weighted age ${age.production_weighted_age}</p>` +
    groups.map(([p, rows]) => `<div><h3>${p} <span class="small">(${rows.length})</span></h3><table class="reclist"><tbody>${rows.map(r =>
      `<tr><td>${esc(r.player)}${r.injury_status ? ` <span class="small">(${esc(r.injury_status)})</span>` : ""}<div class="small">${esc(r.nfl_team)} · age ${esc(r.age)}${+r.dynasty_value ? " · market " + (+r.dynasty_value).toLocaleString() : ""}${+r.expert_value ? " · experts " + (+r.expert_value).toLocaleString() : ""}</div></td>
       <td><span class="pill">${esc(r.slot)}</span></td><td class="num">${(+r.season_started_points).toFixed(1)}<div class="small">started pts</div></td></tr>`).join("")}</tbody></table></div>`).join("");
}
$("roster-mgr").onchange = drawRoster;

// ================= record book
function renderRecords(){
  const cats = [], byCat = {};
  D.league_records.forEach(r => { if (!byCat[r.category]) { byCat[r.category] = []; cats.push(r.category); } byCat[r.category].push(r); });
  const when = r => r.season + (r.week !== "" ? ` wk ${r.week}` : "") + (r.game_type === "playoffs" ? " (playoffs)" : "");
  const line = r => `${mlink(r.manager)}${r.opponent ? ` <span class="small">vs ${esc(r.opponent)}</span>` : ""}`;
  const held = D.league_records.filter(r => r.rank === "1" && r.manager === D.me);
  const onLists = D.league_records.filter(r => r.manager === D.me);
  $("my-records-note").textContent = `You hold ${held.length} league record${held.length === 1 ? "" : "s"} and appear ${onLists.length} times across the top-10 lists.`;
  $("my-records").innerHTML = held.length ? `<table class="reclist"><tbody>${held.map(r =>
    `<tr><td><b>${esc(r.category)}</b></td><td class="num"><b>${esc(r.value)}</b></td><td>${r.opponent ? "vs " + esc(r.opponent) + " · " : ""}${when(r)}</td><td class="small">${esc(r.details)}</td></tr>`).join("")}</tbody></table>` : "";
  const n = +$("rec-n").value, mineOnly = $("rec-mine").checked;
  $("rec-grid").innerHTML = cats.filter(c => !mineOnly || byCat[c].some(r => r.manager === D.me)).map(c => {
    const rows = byCat[c], top = rows[0];
    return `<div class="card"><h2>${esc(c)}</h2>
      <div class="rec1"><div class="big">${esc(top.value)}</div><div class="who"><b>${line(top)}</b><div class="small">${when(top)}${top.details ? " · " + esc(top.details) : ""}</div></div></div>
      <table class="reclist"><tbody>${rows.slice(1, n).map(r => `<tr class="${r.manager === D.me ? "me" : ""}"><td class="r">${r.rank}</td>
        <td class="num">${esc(r.value)}</td><td>${line(r)}</td><td class="small">${when(r)}${r.details ? " · " + esc(r.details) : ""}</td></tr>`).join("")}</tbody></table></div>`;
  }).join("");
}
$("rec-n").onchange = $("rec-mine").onchange = renderRecords;

// ================= standings
function renderStandings(){
  table($("t-standings"), D.records.filter(r => visible(r.manager)), [
    {k:"manager", l:"Manager", f:M}, {k:"seasons", l:"Seasons", num:1}, {k:"wins", l:"W", num:1}, {k:"losses", l:"L", num:1}, {k:"ties", l:"T", num:1},
    {k:"win_pct", l:"Win %", num:1, f:r => (r.win_pct * 100).toFixed(1)}, {k:"all_play_pct", l:"All-play %", num:1, f:r => (r.all_play_pct * 100).toFixed(1)},
    {k:"expected_wins", l:"Expected W", num:1}, {k:"luck", l:"Luck", num:1, f:r => signed(+r.luck)},
    {k:"points_for_per_game", l:"PF/game", num:1}, {k:"points_against_per_game", l:"PA/game", num:1},
    {k:"playoff_appearances", l:"Playoffs", num:1}, {k:"finals", l:"Finals", num:1}, {k:"championships", l:"Titles", num:1},
    {k:"last_place_finishes", l:"Last place", num:1}, {k:"best_week", l:"Best week"}, {k:"worst_week", l:"Worst week"},
  ], {sort:"win_pct", me:isMe});
}

// ================= seasons (always everyone - it's history)
options($("season-pick"), seasonList, "All seasons"); $("season-pick").value = seasonList[0] || "";
function renderSeasons(){
  options($("season-mgr"), visibleManagers(), "All managers");
  const s = $("season-pick").value, m = $("season-mgr").value;
  table($("t-seasons"), D.seasons.filter(r => (!s || r.season === s) && (!m || r.manager === m)), [
    {k:"season", l:"Season"}, {k:"manager", l:"Manager", f:M}, {k:"team_name", l:"Team name"}, {k:"wins", l:"W", num:1}, {k:"losses", l:"L", num:1},
    {k:"points_for", l:"Points for", num:1}, {k:"points_against", l:"Points against", num:1}, {k:"regular_season_rank", l:"Reg. season rank", num:1},
    {k:"final_result", l:"Result", f:r => r.final_result === "CHAMPION" ? '<span class="pill champ">Champion</span>' : esc(r.final_result)},
    {k:"all_play_pct", l:"All-play %", num:1, f:r => (r.all_play_pct * 100).toFixed(1)}, {k:"luck", l:"Luck", num:1, f:r => signed(+r.luck)},
  ], {sort: s ? "regular_season_rank" : "season", dir: s ? 1 : -1, me:isMe});
}
$("season-pick").onchange = $("season-mgr").onchange = renderSeasons;

// ================= head to head
function renderH2H(){
  const order = D.records.map(r => r.manager).filter(visible), key = {};
  D.h2h.forEach(r => key[r.manager + "|" + r.opponent] = r);
  let html = `<table class="h2h"><thead><tr><th></th>${order.map(o => `<th class="num">${esc(o)}</th>`).join("")}</tr></thead><tbody>`;
  order.forEach(m => { html += `<tr class="${m === D.me ? "me" : ""}"><td><b>${mlink(m)}</b></td>`;
    order.forEach(o => { if (m === o) { html += `<td class="c small">–</td>`; return; }
      const r = key[m + "|" + o]; if (!r) { html += `<td class="c"></td>`; return; }
      const w = +r.reg_season_wins, l = +r.reg_season_losses, t = +r.reg_season_ties;
      html += `<td class="c ${w > l ? "w" : w < l ? "l" : ""}" data-k="${esc(m + "|" + o)}">${w}-${l}${t ? "-" + t : ""}</td>`; });
    html += "</tr>"; });
  $("t-h2h").innerHTML = html + "</tbody></table>";
  $("t-h2h").querySelectorAll("td[data-k]").forEach(td => { const r = key[td.dataset.k];
    td.onmousemove = e => showTip(e, `<b>${esc(r.manager)} vs ${esc(r.opponent)}</b><br>Regular season ${r.reg_season_wins}-${r.reg_season_losses}${+r.reg_season_ties ? "-" + r.reg_season_ties : ""}<br>Avg score ${r.avg_points_for} – ${r.avg_points_against}<br>Playoffs ${r.playoff_wins}-${r.playoff_losses}`);
    td.onmouseleave = hideTip; });
}

// ================= trades
options($("trade-season"), seasonList, "All seasons");
const sideCell = i => r => r["manager_" + i] ? `<b>${mlink(r["manager_" + i])}</b> <span class="small">${r["manager_" + i + "_started_points"]} started pts</span><div class="small">${esc(r["manager_" + i + "_received"])}</div>` : "";
function renderTrades(){
  bars($("tradebars"), D.trade_summary.filter(r => visible(r.manager)).sort((a, b) => b.net_started_points - a.net_started_points), r => +r.net_started_points,
    v => (v > 0 ? "+" : "") + Math.round(v).toLocaleString(),
    r => `<b>${esc(r.manager)}</b><br>${r.trades} trades: ${r.won} won, ${r.lost} lost, ${r.even_or_too_early} even/too early<br>Net ${Math.round(r.net_started_points).toLocaleString()} started points`, true);
  options($("trade-mgr"), visibleManagers(), "All managers"); options($("pick-mgr"), visibleManagers(), "All managers");
  drawTrades(); drawPicks();
}
function drawTrades(){
  const m = $("trade-mgr").value, s = $("trade-season").value, q = $("trade-q").value.toLowerCase();
  const rows = D.trades.filter(r => (!m || [r.manager_1, r.manager_2, r.manager_3].includes(m)) && (!s || r.season === s) &&
    (!q || JSON.stringify(r).toLowerCase().includes(q)));
  $("trade-count").textContent = `${rows.length} trades`;
  table($("t-trades"), rows, [
    {k:"date", l:"Date"}, {k:"verdict", l:"Result (points so far)", f:r => `<span class="pill">${esc(r.verdict)}</span><div class="small">by ${r.margin_started_points} pts</div>`},
    ...(rows.some(r => r.value_verdict) ? [{k:"value_verdict", l:"Value today", f:r => r.value_verdict ? `<span class="pill">${esc(r.value_verdict)}</span><div class="small">gap ${(+r.value_gap_now).toLocaleString()}</div>` : ""}] : []),
    {k:"manager_1", l:"Side 1 received", f:sideCell(1)}, {k:"manager_2", l:"Side 2 received", f:sideCell(2)},
    ...(rows.some(r => r.manager_3) ? [{k:"manager_3", l:"Side 3 received", f:sideCell(3)}] : []),
    {k:"status", l:"Status", f:r => `<span class="small">${esc(r.status)}</span>`},
  ], {sort:"date", me:r => [r.manager_1, r.manager_2, r.manager_3].includes(D.me)});
}
function drawPicks(){ const m = $("pick-mgr").value;
  table($("t-picks"), D.picks.filter(r => !m || r.original_owner === m || r.final_owner === m), [
    {k:"season", l:"Season"}, {k:"round", l:"Round", num:1}, {k:"original_owner", l:"Original owner", f:r => mlink(r.original_owner)},
    {k:"final_owner", l:"Used / owned by", f:r => mlink(r.final_owner)}, {k:"status", l:"Status"}, {k:"became", l:"Became"}], {sort:"season", me:r => r.final_owner === D.me}); }
["trade-mgr","trade-season"].forEach(id => $(id).onchange = drawTrades); $("trade-q").oninput = drawTrades; $("pick-mgr").onchange = drawPicks;

// ================= drafts
options($("draft-season"), [...new Set(D.drafts.map(r => r.season))].sort().reverse(), "All drafts");
function renderDrafts(){ options($("draft-mgr"), visibleManagers(), "All managers"); drawDrafts(); }
function drawDrafts(){
  const m = $("draft-mgr").value, s = $("draft-season").value, q = $("draft-q").value.toLowerCase();
  const rows = D.drafts.filter(r => (!m || r.manager === m) && (!s || r.season === s) && (!q || r.player.toLowerCase().includes(q)));
  $("draft-count").textContent = `${rows.length} picks`;
  table($("t-drafts"), rows, [
    {k:"season", l:"Season"}, {k:"draft", l:"Draft"}, {k:"pick", l:"Pick"}, {k:"overall", l:"Overall", num:1}, {k:"manager", l:"Manager", f:M},
    {k:"player", l:"Player"}, {k:"position", l:"Pos"}, {k:"started_points_for_drafter", l:"Started pts for drafter", num:1},
    {k:"still_on_drafting_team", l:"Still on team?"}, {k:"currently_rostered_by", l:"Now with"},
  ], {sort:"overall", dir:1, me:isMe});
}
["draft-mgr","draft-season"].forEach(id => $(id).onchange = drawDrafts); $("draft-q").oninput = drawDrafts;

// ================= waivers (history - everyone)
options($("wv-season"), seasonList, "All seasons"); $("wv-season").value = seasonList[0] || "";
function renderWaivers(){ const s = $("wv-season").value;
  table($("t-waivers"), D.waivers.filter(r => !s || r.season === s), [
    {k:"season", l:"Season"}, {k:"manager", l:"Manager", f:M}, {k:"waiver_claims", l:"Waiver claims", num:1}, {k:"free_agent_adds", l:"FA adds", num:1},
    {k:"faab_spent", l:"FAAB spent", num:1, f:r => "$" + r.faab_spent}, {k:"avg_bid", l:"Avg bid", num:1, f:r => "$" + r.avg_bid}, {k:"largest_bid", l:"Largest bid", num:1, f:r => "$" + r.largest_bid},
  ], {sort:"faab_spent", me:isMe});
  table($("t-bids"), D.bids, [
    {k:"bid", l:"Bid", num:1, f:r => "$" + r.bid}, {k:"season", l:"Season"}, {k:"week", l:"Week", num:1}, {k:"manager", l:"Manager", f:M},
    {k:"added", l:"Added"}, {k:"dropped", l:"Dropped"}], {sort:"bid", me:isMe}); }
$("wv-season").onchange = renderWaivers;

// ================= this week
const pctBar = (p, me) => `<div class="track" style="height:10px"><div class="bar" style="top:1px;height:8px;left:0;width:${p}%;border-radius:0 4px 4px 0"></div></div>`;
const openLineups = new Set();   // which matchups have their lineups showing (kept when scores refresh)
function renderMatchups(){
  if (!D.matchups.length) {
    $("matchups").innerHTML = '<p class="small">No upcoming games with projections (offseason or season over).</p>';
  } else {
    $("week-title").textContent = `This week – week ${D.matchups[0].week}`;
    $("matchups").innerHTML = `<div class="mgrid">${D.matchups.map(m => {
      const side = s => { const n = m[s], w = +m[s + "_win_pct"];
        return `<div class="mside ${n === D.me ? "meside" : ""}"><div>${mlink(n)}</div>
        <div class="mproj">${(+m[s + "_projected"]).toFixed(1)} <span class="small">expected</span></div>
        <div class="small">${(+m[s + "_live_points"]).toFixed(1)} scored · ${(+m[s + "_still_to_play"]).toFixed(1)} still to play</div>
        <div class="small" style="margin-top:4px">${w.toFixed(0)}% to win</div>${pctBar(w)}</div>`; };
      const chip = m.game && m.game !== "Regular season" ? `<span class="chip">${esc(m.game)}</span>` : "";
      return `<div>${chip}<div class="mcard">${side("team_a")}<div class="vs">vs</div>${side("team_b")}</div>${m.lineups ? lineupHtml(m) : ""}</div>`; }).join("")}</div>`;
    $("matchups").querySelectorAll("details").forEach(d => d.ontoggle = () => d.open ? openLineups.add(d.dataset.k) : openLineups.delete(d.dataset.k));
  }
}
function lineupHtml(m){
  const cell = p => p ? `<div class="lp"><span>${esc(p.name)}<span class="small"> ${esc(p.note)}</span></span><b>${esc(p.pts)}</b></div>` : "";
  const k = m.team_a + "|" + m.team_b;
  return `<details class="lineup" data-k="${esc(k)}" ${openLineups.has(k) ? "open" : ""}><summary>Lineups</summary>${m.lineups.map(r =>
    `<div class="lrow">${cell(r[1])}<span class="chip">${esc(r[0])}</span>${cell(r[2])}</div>`).join("")}</details>`;
}
function drawLineupCheck(){   // the warning about your own lineup; the phone app calls this again after each live check
  const myLine = D.lineups.find(isMe);
  $("my-warn").innerHTML = myLine && myLine.warnings
    ? `<div class="banner warnbanner"><b>⚠ Your lineup:</b> ${esc(myLine.warnings)}</div>` : "";
}
function renderWeek(){
  renderMatchups();
  table($("t-lineups"), D.lineups, [
    {k:"manager", l:"Manager", f:M}, {k:"current_lineup_projected", l:"Current lineup", num:1}, {k:"best_lineup_projected", l:"Best lineup", num:1},
    {k:"possible_gain", l:"Gain", num:1, f:r => +r.possible_gain > 0 ? `<span class="up">+${r.possible_gain}</span>` : "0"},
    {k:"warnings", l:"Warnings", f:r => r.warnings ? `<span class="warn">⚠ ${esc(r.warnings)}</span>` : `<span class="small">none</span>`},
    {k:"suggested_changes", l:"Suggested changes", f:r => `<span class="small">${esc(r.suggested_changes)}</span>`},
  ], {sort:"possible_gain", me:isMe});
  drawLineupCheck();
  if (D.odds.length && "final_pct" in D.odds[0]) {   // playoffs: Sleeper's real bracket
    $("odds-note").textContent = "The playoff bracket played out 10,000 times, using projections, points already scored this week and each team's score swings. Finished games keep their real result.";
    table($("t-odds"), D.odds, [{k:"manager", l:"Manager", f:M}, {k:"record", l:"Record"}, {k:"status", l:"Status"},
      {k:"final_pct", l:"Reach final", num:1, f:r => r.final_pct + "%"}, {k:"title_pct", l:"Win title", num:1, f:r => `${r.title_pct}%`}],
      {sort:"title_pct", me:isMe});
  } else if (D.odds.length) {
    const cols = [{k:"manager", l:"Manager", f:M}, {k:"record", l:"Record"}, {k:"projected_wins", l:"Projected wins", num:1},
      {k:"playoff_pct", l:"Make playoffs", num:1, f:r => r.playoff_pct + "%"}, {k:"top_seed_pct", l:"#1 seed", num:1, f:r => r.top_seed_pct + "%"}];
    if ("bye_pct" in D.odds[0]) cols.push({k:"bye_pct", l:"Bye", num:1, f:r => r.bye_pct + "%"});
    cols.push({k:"title_pct", l:"Win title", num:1, f:r => `${r.title_pct}%`});
    table($("t-odds"), D.odds, cols, {sort:"title_pct", me:isMe});
  } else { $("t-odds").innerHTML = '<p class="small">Odds appear while the regular season is still being played.</p>'; }
  const val = v => v === "" ? "" : (+v).toLocaleString();
  table($("t-tips"), D.tips.slice(0, 25), [
    {k:"player", l:"Player"}, {k:"position", l:"Pos"}, {k:"nfl_team", l:"Team"}, {k:"times_added", l:"Adds (24h)", num:1, f:r => (+r.times_added).toLocaleString()},
    {k:"projected_this_week", l:"Proj this week", num:1}, {k:"dynasty_value", l:"Dynasty value", num:1, f:r => val(r.dynasty_value)}], {sort:"times_added"});
  table($("t-drops"), D.drops, [
    {k:"manager", l:"On team", f:M}, {k:"player", l:"Player"}, {k:"position", l:"Pos"}, {k:"times_dropped", l:"Drops (24h)", num:1, f:r => (+r.times_dropped).toLocaleString()},
    {k:"projected_this_week", l:"Proj this week", num:1}, {k:"dynasty_value", l:"Dynasty value", num:1, f:r => val(r.dynasty_value)}], {sort:"times_dropped", me:isMe});
}

// ================= free agents
const faName = r => `${esc(r.player)}${r.injury_status ? ` <span class="warn">(${esc(r.injury_status)})</span>` : ""}<div class="small">${esc(r.position)} · ${esc(r.nfl_team)}${r.age ? " · age " + esc(r.age) : ""}</div>`;
const n1 = k => r => num(r[k]) ? (+r[k]).toFixed(1) : "";
const whole = k => r => num(r[k]) ? (+r[k]).toLocaleString() : "";
const pct0 = k => r => num(r[k]) ? r[k] + "%" : "";
function renderFreeAgents(){
  const F = D.free_agents, wk = F.length ? F[0].week : "";
  const good = F.filter(r => r.fit);
  $("fa-top-note").textContent = "Compared with your own roster" + (wk ? ` for week ${wk}` : "") + '. "Could start" would raise your best projected lineup, "Better backup" projects above your bench at that position, and "Stash" is worth more than several of your bench players.';
  const wkCols = wk ? [{k:"opponent", l:"Wk " + wk + " opp"}, {k:"projected_this_week", l:"Proj wk " + wk, num:1, f:n1("projected_this_week")}] : [];
  const nextCol = F.some(r => num(r.projected_next_week)) ? [{k:"projected_next_week", l:"Proj wk " + (+wk + 1), num:1, f:n1("projected_next_week")}] : [];
  if (good.length) table($("t-fa-top"), good.slice(0, 15), [
    {k:"player", l:"Player", f:faName}, {k:"fit", l:"Fit", f:r => `<span class="pill ${r.fit === "Could start" ? "champ" : ""}">${esc(r.fit)}</span>`},
    {k:"why", l:"Why", f:r => `<span class="small">${esc(r.why)}</span>`}, ...wkCols, ...nextCol,
    {k:"last_games", l:"Last 3 games"}, {k:"value", l:"Value", num:1, f:whole("value")}]);
  else $("t-fa-top").innerHTML = '<p class="small">Nobody unclaimed beats what you already have right now.</p>';
  const pos = $("fa-pos").value, q = $("fa-q").value.toLowerCase(), healthy = $("fa-healthy").checked;
  const rows = F.filter(r => (!pos || r.position === pos) && (!healthy || !r.injury_status) && (!q || (r.player + " " + r.nfl_team).toLowerCase().includes(q)));
  $("fa-count").textContent = `${rows.length} players`;
  table($("t-fa"), rows, [
    {k:"player", l:"Player", f:faName}, ...wkCols, ...nextCol, {k:"recent_avg", l:"Recent avg", num:1, f:n1("recent_avg")}, {k:"last_games", l:"Last 3 games"},
    {k:"snap_pct", l:"Snap %", num:1, f:pct0("snap_pct")}, {k:"touches", l:"Targets + carries", num:1, f:n1("touches")},
    {k:"value", l:"Value", num:1, f:whole("value")}, {k:"times_added", l:"Adds (24h)", num:1, f:whole("times_added")},
  ], {sort: wk ? "projected_this_week" : "value"});
  table($("t-fa-drops"), D.easy_drops, [{k:"player", l:"Player", f:faName}, ...(wk ? [{k:"projected_this_week", l:"Proj wk " + wk, num:1, f:n1("projected_this_week")}] : []),
    {k:"recent_avg", l:"Recent avg", num:1, f:n1("recent_avg")}, {k:"value", l:"Value", num:1, f:whole("value")}], {sort:"value", dir:1});
  table($("t-faab"), D.faab_left, [{k:"manager", l:"Manager", f:M}, {k:"faab_left", l:"Left", num:1, f:r => "$" + r.faab_left},
    {k:"open_spots", l:"Open spots", num:1}], {sort:"faab_left", me:isMe});
}
$("fa-pos").onchange = $("fa-healthy").onchange = $("fa-q").oninput = renderFreeAgents;

// ================= values
// value source: "market" (FantasyCalc), "expert" (FantasyPros via DynastyProcess) or "blend"
const hasExperts = !!D.expert_date && D.team_values.length && D.team_values[0].expert_total !== undefined;
let valueSrc = hasExperts ? (store.get("valueSrc") || "blend") : "market";
const srcLabel = {market: "Market (FantasyCalc)", expert: "Experts (FantasyPros)", blend: "Blend"};
const teamTot = r => +(valueSrc === "market" ? r.total_value : r[valueSrc + "_total"]);
const teamPl = r => +(valueSrc === "market" ? r.player_value : r[valueSrc + "_player_value"]);
const teamPk = r => +(valueSrc === "market" ? r.pick_value : r[valueSrc + "_pick_value"]);
const rosterVal = r => +(valueSrc === "market" ? r.dynasty_value : r[valueSrc + "_value"]) || 0;
const pickVal = r => +(valueSrc === "market" ? r.value : r[valueSrc + "_value"]) || 0;
function renderSignals(){   // buy low and sell high
  const sig = (D.signals || []).filter(s => showFormer || statusOf[s.manager] !== "former");
  const sigCols = [{k:"player", l:"Player", f:r => esc(r.player) + (r.injury_status ? ` <span class="warn">${esc(r.injury_status)}</span>` : "")}, {k:"position", l:"Pos"}, {k:"manager", l:"Owner", f:M},
    {k:"market_value", l:"Market", num:1, f:r => (+r.market_value).toLocaleString()},
    {k:"expert_value", l:"Experts", num:1, f:r => (+r.expert_value).toLocaleString()},
    {k:"gap_pct", l:"Gap", num:1, f:r => (r.gap_pct > 0 ? "+" : "") + r.gap_pct + "%"}];
  table($("t-buy"), sig.filter(s => +s.gap_pct > 0 && s.manager !== D.me), sigCols, {sort:"gap_pct", me:isMe});
  table($("t-sell"), sig.filter(s => +s.gap_pct < 0), sigCols, {sort:"gap_pct", dir:1, me:isMe});
}
function renderValues(){
  if (!D.team_values.length) { $("values-note").textContent = "No dynasty values downloaded yet."; return; }
  const sel = $("value-src");
  if (!hasExperts) { sel.disabled = true; $("src-note").textContent = "Expert values not downloaded yet."; }
  else { $("src-note").textContent = `Market: FantasyCalc ${D.values_date} · Experts: FantasyPros dynasty consensus ${D.expert_date}`; }
  sel.value = valueSrc;
  sel.onchange = () => { valueSrc = sel.value; store.set("valueSrc", valueSrc); renderValues(); };
  $("values-note").textContent = {
    market: "Market values from real trades across many leagues (FantasyCalc), set to your league: 10 teams, 1 QB, half PPR.",
    expert: "FantasyPros expert consensus rankings, put on the same scale as market values: an expert rank of 15 gets the market value of the 15th-best player.",
    blend: "Average of market (FantasyCalc trades) and expert (FantasyPros consensus) values.",
  }[valueSrc] + " Next year's picks are valued by the original owner's current standing.";
  const rows = [...D.team_values].sort((a, b) => teamTot(b) - teamTot(a)), max = Math.max(...rows.map(teamTot));
  $("valuebars").innerHTML = rows.map((r, i) => `<div class="lab ${isMe(r) ? "me" : ""}">${mlink(r.manager)}</div>
    <div class="track" data-i="${i}"><div class="bar" style="left:0;width:${teamPl(r) / max * 100}%;border-radius:0"></div>
      <div class="bar neg" style="left:calc(${teamPl(r) / max * 100}% + 2px);width:calc(${teamPk(r) / max * 100}% - 2px);border-radius:0 4px 4px 0"></div></div>
    <div class="val">${teamTot(r).toLocaleString()}</div>`).join("");
  $("valuebars").querySelectorAll(".track").forEach(t => { const r = rows[t.dataset.i];
    const extra = hasExperts ? `<br><span class="small">Market ${(+r.total_value).toLocaleString()} · Experts ${(+r.expert_total).toLocaleString()}</span>` : "";
    t.onmousemove = e => showTip(e, `<b>${esc(r.manager)}</b> – #${rows.indexOf(r) + 1} (${srcLabel[valueSrc]})<br>Players ${teamPl(r).toLocaleString()}<br>Future picks ${teamPk(r).toLocaleString()}${extra}`);
    t.onmouseleave = hideTip; });
  renderSignals();
  table($("t-teamvalues"), D.team_values, [
    {k:"rank", l:"#", num:1}, {k:"manager", l:"Manager", f:M}, {k:"total_value", l:"Total", num:1, f:r => (+r.total_value).toLocaleString()},
    ...["QB","RB","WR","TE"].map(p => ({k:p + "_value", l:p, num:1, f:r => (+r[p + "_value"]).toLocaleString()})),
    {k:"pick_value", l:"Picks", num:1, f:r => (+r.pick_value).toLocaleString()}, {k:"most_valuable_player", l:"Most valuable player"},
  ], {sort:"total_value", me:isMe});
  const current = allManagers.filter(m => statusOf[m] === "current");
  const a = $("calc-a"), b = $("calc-b");
  if (!a.options.length) { options(a, current, "", false); options(b, current, "", false); a.value = D.me; b.value = current.find(m => m !== D.me); }
  drawCalc();
}
// ================= trade calculator
// STAR: how much extra the best player counts. With 1.25, two equal players need about 15% more listed value than the one star they're traded for.
// In this league's uneven trades (Dec 2025 - Dec 2026) the side giving more pieces paid a typical 23% more. Keep it equal to STAR in reports.py.
const STAR = 1.25, FAIR = 10;
const worth = vals => Math.round(vals.reduce((s, v) => s + v ** STAR, 0) ** (1 / STAR));
const calcPicked = new Set(), nf = v => Math.round(v).toLocaleString(), sum = l => l.reduce((s, v) => s + v, 0);
const signedN = (v, d = 0) => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toLocaleString(undefined, {minimumFractionDigits: d, maximumFractionDigits: d});
const inLineup = r => r.slot === "starter" || r.slot === "bench";   // injured reserve and taxi players don't use one of these spots
const activeLimit = {};   // roster spots per team, not counting injured reserve and taxi
D.faab_left.forEach(f => activeLimit[f.manager] = D.rosters.filter(r => r.manager === f.manager && inLineup(r)).length + (+f.open_spots || 0));

function assetsOf(m){
  const players = D.rosters.filter(r => r.manager === m && rosterVal(r) > 0).sort((x, y) => rosterVal(y) - rosterVal(x))
    .map(r => ({id: "p" + r.player_id, name: r.player, row: r, pos: r.position, value: rosterVal(r),
      young: num(r.age) && +r.age <= (r.position === "QB" ? 28 : 25),
      label: `<span class="pos ${esc(r.position)}">${esc(r.position)}</span> <span>${esc(r.player)} <span class="small">${esc(r.nfl_team)} · age ${esc(r.age)}${r.injury_status ? " · " + esc(r.injury_status) : ""}</span></span>`}));
  const ord = n => ({1:"1st",2:"2nd",3:"3rd"}[n] || n + "th");
  const picks = D.future.filter(r => r.current_owner === m).map(r => { const name = `${r.season} ${ord(r.round)}`, from = r.original_owner !== m ? ` (from ${r.original_owner})` : "";
    return {id: `k${r.season}-${r.round}-${r.original_owner}`, name: name + from, pick: +r.round, young: true, value: pickVal(r), label: `<span>${name}${from ? ` <span class="small">${esc(from.trim())}</span>` : ""}</span>`}; });
  return [...players, ...picks];
}

// the players a team would have to cut to fit everyone in: its least valuable ones
function forcedCuts(m, out, inc){
  const gone = new Set(out.map(x => x.id)), stay = D.rosters.filter(r => r.manager === m && inLineup(r) && !gone.has("p" + r.player_id));
  const pool = [...stay, ...inc.filter(x => x.row).map(x => x.row)], n = pool.length - (activeLimit[m] || 99);
  return n > 0 && inc.some(x => x.row) ? pool.sort((a, b) => rosterVal(a) - rosterVal(b)).slice(0, n) : [];
}
// what each side really ends up with: a gives ga, b gives gb
function weigh(a, b, ga, gb){
  const side = (m, out, inc) => { const cuts = forcedCuts(m, out, inc), listed = sum(inc.map(x => x.value)), star = worth(inc.map(x => x.value)), cost = sum(cuts.map(rosterVal));
    return {m, out, inc, cuts, listed, star, cost, net: Math.max(0, star - cost)}; };
  const A = side(a, ga, gb), B = side(b, gb, ga), top = Math.max(A.net, B.net, 1);
  return {A, B, gap: Math.abs(A.net - B.net), pct: Math.abs(A.net - B.net) / top * 100, win: A.net >= B.net ? A : B, lose: A.net >= B.net ? B : A};
}

// best weekly lineup from a list of roster rows; ready = only players with an upcoming projection
function lineupPoints(rows, ready){
  const can = rows.filter(r => +r.week_points && (!ready || r.points_from === "projection")).sort((a, b) => b.week_points - a.week_points), used = new Set();
  const OK = {FLEX: ["RB", "WR", "TE"], WRRB_FLEX: ["RB", "WR"], REC_FLEX: ["WR", "TE"], SUPER_FLEX: ["QB", "RB", "WR", "TE"]};
  return sum([...D.slots].sort((a, b) => (OK[a] || [a]).length - (OK[b] || [b]).length).map(s => { const p = can.find(r => !used.has(r) && (OK[s] || [s]).includes(r.position)); if (p) used.add(p); return p ? +p.week_points : 0; }));
}
// a team before and after the trade
function effect(s){
  const gone = new Set(s.out.map(x => x.id)), cut = new Set(s.cuts), before = D.rosters.filter(r => r.manager === s.m);
  const after = [...before.filter(r => !gone.has("p" + r.player_id)), ...s.inc.filter(x => x.row).map(x => x.row)].filter(r => !cut.has(r));
  const other = s.other, theirs = [...D.rosters.filter(r => r.manager === other.m && !other.out.some(x => x.id === "p" + r.player_id)), ...other.inc.filter(x => x.row).map(x => x.row)];
  const total = (rows, p) => sum(rows.filter(r => r.position === p).map(rosterVal)), teams = Object.keys(activeLimit);
  const rank = (p, mine, them) => 1 + teams.filter(t => t !== s.m && total(t === other.m ? them : D.rosters.filter(r => r.manager === t), p) > total(mine, p)).length;
  const theirsNow = D.rosters.filter(r => r.manager === other.m), ages = rows => { const a = rows.filter(r => num(r.age)).map(r => +r.age); return a.length ? sum(a) / a.length : 0; };
  const mk = [assetsOf(s.m).filter(x => x.pick), null]; mk[1] = [...mk[0].filter(x => !gone.has(x.id)), ...s.inc.filter(x => x.pick)];
  const season = D.rosters.some(r => r.points_from === "projection");
  return {pts: [lineupPoints(before), lineupPoints(after)], ready: season ? [lineupPoints(before, 1), lineupPoints(after, 1)] : null, age: [ages(before), ages(after)],
    pos: ["QB", "RB", "WR", "TE"].map(p => ({p, v: [total(before, p), total(after, p)], r: [rank(p, before, theirsNow), rank(p, after, theirs)]})),
    picks: mk.map(l => l.length), firsts: mk.map(l => l.filter(x => x.pick === 1).length), pickVal: mk.map(l => sum(l.map(x => x.value))),
    future: sum(s.inc.filter(x => x.young).map(x => x.value)) - sum(s.out.filter(x => x.young).map(x => x.value))};
}

// one or two pieces that would make a lopsided deal even
function evenOut(w){
  const giver = w.win, tryIt = (add, drop) => { const g = [...giver.out, ...add], l = w.lose.out.filter(x => x !== drop); return weigh(giver.m, w.lose.m, g, l).pct; };
  const spare = assetsOf(giver.m).filter(x => x.value >= 100 && !giver.out.some(y => y.id === x.id)), found = [];
  spare.forEach(x => found.push({add: [x], pct: tryIt([x])}));
  if (w.lose.out.length > 1) w.lose.out.forEach(x => found.push({add: [], drop: x, pct: tryIt([], x)}));
  let good = found.filter(f => f.pct < 6);
  if (good.length < 2) { const l = spare.slice(0, 26); for (let i = 0; i < l.length; i++) for (let j = i + 1; j < l.length; j++) { const pct = tryIt([l[i], l[j]]); if (pct < 5) good.push({add: [l[i], l[j]], pct}); } }
  const used = new Set();   // show different ideas, not the same player three times
  return good.sort((a, b) => a.add.length - b.add.length || a.pct - b.pct).filter(f => { const k = f.add.map(x => x.id); if (k.some(x => used.has(x))) return false; k.forEach(x => used.add(x)); return true; }).slice(0, 4);
}

// how the other manager may see it: reasons for and against, from the values, their roster and their scouting report
function theirView(s, e){
  const yes = [], no = [], x = (D.scouting || []).find(r => r.manager === s.m), has = t => x && x.traits.some(y => y.t.includes(t) && !y.t.includes("not lately") && !y.t.startsWith("Used to"));
  const names = l => l.map(y => y.name).join(" and "), edge = (s.net - s.other.net) / Math.max(s.net, s.other.net, 1) * 100;
  if (edge >= 5) yes.push(`They come out ahead on value by ${edge.toFixed(0)}%.`); else if (edge <= -5) no.push(`They come out behind on value by ${(-edge).toFixed(0)}%.`);
  const d = (e.ready || e.pts)[1] - (e.ready || e.pts)[0], state = x ? x.state : "";
  if (d >= 1) yes.push(`Their weekly lineup improves by ${d.toFixed(1)} points${state === "Contending" ? ", and they're contending" : ""}.`);
  if (d <= -1) (state === "Struggling" ? yes : no).push(state === "Struggling" ? `They lose ${(-d).toFixed(1)} points a week, but they're out of the race, so that matters less.` : `Their weekly lineup drops by ${(-d).toFixed(1)} points.`);
  e.pos.forEach(p => { const diff = p.v[1] - p.v[0]; if (Math.abs(diff) < 500) return;
    if (diff > 0 && p.r[0] >= 8) yes.push(`It helps a weak spot: they're ${p.r[0]} of ${Object.keys(activeLimit).length} at ${p.p}.`);
    if (diff < 0 && p.r[0] <= 3) yes.push(`They have ${p.p}s to spare: ${p.r[0]} of ${Object.keys(activeLimit).length} at the position.`);
    if (diff < 0 && p.r[0] >= 8) no.push(`They're already thin at ${p.p} (${p.r[0]} of ${Object.keys(activeLimit).length}).`); });
  const pk = sum(s.inc.filter(y => y.pick).map(y => y.value)) - sum(s.out.filter(y => y.pick).map(y => y.value));
  if (has("Collects picks") && pk) (pk > 0 ? yes : no).push(pk > 0 ? "They like collecting picks, and this gives them more." : "They like collecting picks, and this takes some away.");
  if (has("Trades picks away") && pk < 0) yes.push("They've been willing to trade picks away.");
  const age = l => { const a = l.filter(y => y.row && num(y.row.age)).map(y => +y.row.age); return a.length ? sum(a) / a.length : null; }, ai = age(s.inc), ao = age(s.out);
  if (ai !== null && ao !== null && Math.abs(ai - ao) >= 1) { const older = ai > ao;
    if (has("Trades for older players")) (older ? yes : no).push(older ? "They usually trade for older players, like here." : "They usually trade for older players, and this makes them younger.");
    if (has("Trades for younger players")) (older ? no : yes).push(older ? "They usually trade for younger players, and this makes them older." : "They usually trade for younger players, like here."); }
  const n = s.inc.length - s.out.length;
  if (n > 0 && has("Likes getting more pieces back")) yes.push("They often take the side with more pieces.");
  if (n < 0 && has("Packages several pieces for fewer")) yes.push("They often give extra pieces to get the best player.");
  const fav = x && x.traits.find(t => t.k === "Long-time favorites"), kept = fav ? s.out.filter(y => y.row && fav.e.includes(y.name + " (")) : [];
  if (kept.length) no.push(`They've held on to ${names(kept)} for years, so expect to pay extra.`);
  const score = yes.length - no.length + (edge >= 5 ? 1 : edge <= -5 ? -1 : 0);
  return {yes, no, label: edge <= -15 || score <= -3 ? "Hard sell" : score >= 2 && edge > -10 ? "Worth offering" : "Could go either way"};
}

function drawCalc(){   // the two lists; the result is drawn by judge()
  [["calc-a", "a"], ["calc-b", "b"]].forEach(([sel, k]) => { const m = $(sel).value;
    $(`calc-${k}-list`).innerHTML = `<table><tbody>${assetsOf(m).map(it => `<tr><td><label><input type="checkbox" data-id="${esc(m + "|" + it.id)}" ${calcPicked.has(m + "|" + it.id) ? "checked" : ""}> ${it.label}</label></td>
      <td class="num">${it.value.toLocaleString()}</td></tr>`).join("")}</tbody></table>`; });
  judge();
}
function judge(){
  const a = $("calc-a").value, b = $("calc-b").value, chosen = m => assetsOf(m).filter(x => calcPicked.has(m + "|" + x.id)), out = $("calc-more"), say = (t, s = "") => { $("calc-verdict").innerHTML = t + (s ? `<div class="small">${s}</div>` : ""); };
  document.querySelectorAll("#calc-a-list input,#calc-b-list input").forEach(i => { i.checked = calcPicked.has(i.dataset.id); i.closest("tr").classList.toggle("on", i.checked); });
  const ga = chosen(a), gb = a === b ? [] : chosen(b);
  [["a", a, ga], ["b", b, gb]].forEach(([k, m, g]) => { $(`calc-${k}-total`).textContent = `Gives ${nf(sum(g.map(x => x.value)))}`;
    $(`calc-${k}-picked`).innerHTML = g.map(x => `<button type="button" class="tchip" data-id="${esc(m + "|" + x.id)}" aria-label="Remove ${esc(x.name)}">${esc(x.name)} ×</button>`).join(""); });
  $("calc-clear").hidden = !ga.length && !gb.length;
  if (a === b) { say("Pick two different teams."); out.innerHTML = ""; return; }
  if (!ga.length && !gb.length) { say("Tick players or picks on each side."); out.innerHTML = ""; return; }
  const w = weigh(a, b, ga, gb), view = b === D.me ? w.B : w.A, them = view === w.A ? w.B : w.A, you = view.m === D.me;
  w.A.other = w.B; w.B.other = w.A;
  const who = s => s.m === D.me ? "you" : esc(s.m), Who = s => s.m === D.me ? "You" : esc(s.m), one = !ga.length || !gb.length;
  const ideas = w.pct >= 5 ? evenOut(w) : [];
  const ideaHtml = ideas.length ? `<ul class="fix">${ideas.map((f, i) => `<li><span>${f.drop ? `Take out <b>${esc(f.drop.name)}</b>` : `${w.win.m === D.me ? "You add" : `${esc(w.win.m)} adds`} <b>${f.add.map(x => esc(x.name)).join("</b> and <b>")}</b>`} <span class="small">${f.pct < 1 ? "even" : `within ${f.pct.toFixed(0)}%`}</span></span><button type="button" data-fix="${i}">Try it</button></li>`).join("")}</ul>`
    : `<p class="small">No one or two pieces from ${who(w.win)} would make this even.</p>`;
  const wire = () => out.querySelectorAll("[data-fix]").forEach(btn => btn.onclick = () => { const f = ideas[btn.dataset.fix];
    f.add.forEach(x => calcPicked.add(w.win.m + "|" + x.id)); if (f.drop) calcPicked.delete(w.lose.m + "|" + f.drop.id); judge(); });
  if (one) { say(`Now tick what ${who(ga.length ? w.B : w.A)} would give back.`); out.innerHTML = `<h3>What would be fair in return?</h3>${ideaHtml}`; wire(); return; }

  const e = effect(view), t = effect(them), pts = e.ready || e.pts, d = pts[1] - pts[0], now = d >= 1 ? 1 : d <= -1 ? -1 : 0, later = e.future >= 500 ? 1 : e.future <= -500 ? -1 : 0;
  const word = {1: "helps", 0: "barely changes", "-1": "hurts"}, team = you ? "you" : esc(view.m), its = you ? "your" : "their";
  const head = w.pct < 5 ? "Even trade" : w.pct < FAIR ? `Fair trade, slightly better for ${who(w.win)}` : w.pct < 20 ? `Leans toward ${who(w.win)} by ${w.pct.toFixed(0)}%` : `Lopsided: ${who(w.win)} ${w.win.m === D.me ? "win" : "wins"} by ${w.pct.toFixed(0)}%`;
  const both = now === later ? (now ? `It ${word[now]} ${team} now and later` : `It barely changes ${its} lineup or future`) : `It ${word[now]} ${team} now and ${word[later]} ${its === "your" ? "your" : "their"} future`;
  say(head, `${both}: ${signedN(d, 1)} points a week, ${signedN(e.future)} in picks and young players.`);

  const v = theirView(them, t), li = l => l.map(x => `<li>${esc(x)}</li>`).join(""), T = Object.keys(activeLimit).length;
  const row = (l, x, y, diff, good) => `<tr><td>${l}</td><td class="num">${x}</td><td class="num">${y}</td><td class="num ${good > 0 ? "up" : good < 0 ? "down" : ""}">${diff}</td></tr>`, change = (x, y, dd = 0) => Math.abs(y - x) < (dd ? .05 : .5) ? "–" : signedN(y - x, dd), sg = (x, y) => Math.abs(y - x) < .05 ? 0 : Math.sign(y - x);
  const math = s => `<tr><td>${Who(s)} ${s.m === D.me ? "get" : "gets"}</td><td class="num">${nf(s.listed)}</td><td class="num">${s.star === s.listed ? "–" : signedN(s.star - s.listed)}</td><td class="num">${s.cost ? signedN(-s.cost) : "–"}</td><td class="num"><b>${nf(s.net)}</b></td></tr>`;
  const cutLine = s => s.cuts.length ? `<p class="small">${Who(s)} would have to cut ${esc(s.cuts.map(r => r.player).join(", "))} to make room.</p>` : "";
  const hurt = view.inc.concat(view.out).filter(x => x.row && x.row.points_from === "season" && e.ready).map(x => x.name), blank = view.inc.concat(view.out).filter(x => x.row && !+x.row.week_points).map(x => x.name);
  out.innerHTML = `${w.pct >= 5 ? `<h3>Even it out</h3>${ideaHtml}` : ""}
    <h3>What it does for ${you ? "your team" : esc(view.m)}</h3><table class="tcalc"><thead><tr><th></th><th class="num">Before</th><th class="num">After</th><th class="num">Change</th></tr></thead><tbody>
      ${row(e.ready ? "Lineup points now" : "Lineup points a week", pts[0].toFixed(1), pts[1].toFixed(1), change(pts[0], pts[1], 1), sg(...pts))}
      ${e.ready && Math.abs((e.pts[1] - e.pts[0]) - d) >= .5 ? row("With everyone healthy", e.pts[0].toFixed(1), e.pts[1].toFixed(1), change(...e.pts, 1), sg(...e.pts)) : ""}
      ${e.pos.filter(p => Math.abs(p.v[1] - p.v[0]) >= 1).map(p => row(`${p.p} value`, `${nf(p.v[0])}<div class="small">${p.r[0]} of ${T}</div>`, `${nf(p.v[1])}<div class="small">${p.r[1]} of ${T}</div>`, change(...p.v), sg(...p.v))).join("")}
      ${row("Future picks", `${e.picks[0]}<div class="small">${e.firsts[0]} first${e.firsts[0] === 1 ? "" : "s"}</div>`, `${e.picks[1]}<div class="small">${e.firsts[1]} first${e.firsts[1] === 1 ? "" : "s"}</div>`, change(...e.pickVal), sg(...e.pickVal))}
      ${row("Average age", e.age[0].toFixed(1), e.age[1].toFixed(1), change(...e.age, 1), 0)}</tbody></table>
    ${hurt.length ? `<p class="small">${esc(hurt.join(", "))}: no upcoming projection, so left out of “Lineup points now”.</p>` : ""}${blank.length ? `<p class="small">No scoring numbers for ${esc(blank.join(", "))}, so lineup points don't include them.</p>` : ""}
    <h3>${them.m === D.me ? "How you may see it" : `How ${esc(them.m)} may see it`}: ${v.label}</h3>
    ${v.yes.length ? `<p class="small lead2">Reasons to say yes</p><ul class="scout">${li(v.yes)}</ul>` : ""}${v.no.length ? `<p class="small lead2">Reasons to say no</p><ul class="scout">${li(v.no)}</ul>` : ""}
    ${!v.yes.length && !v.no.length ? '<p class="small">Nothing in their roster or history points either way.</p>' : ""}
    <details class="scout-more"><summary>How the value was worked out</summary><table class="tcalc"><thead><tr><th></th><th class="num">Listed</th><th class="num">Star</th><th class="num">Cuts</th><th class="num">Counts as</th></tr></thead><tbody>${math(view)}${math(them)}</tbody></table>
      ${cutLine(view)}${cutLine(them)}<p class="small">Star: several smaller pieces count for less than one great player. Cuts: the value of players dropped to fit the roster. ${srcLabel[valueSrc]} values. “Future” counts picks, players 25 or younger and quarterbacks 28 or younger.</p></details>`;
  wire();
}
$("calc-a").onchange = $("calc-b").onchange = drawCalc;
// phone app: live.js calls this after checking Sleeper. A piece that left the team giving it comes out of the trade.
let calcMoved = [], calcTime = "";
function calcNote(){
  $("calc-checked").hidden = !calcTime;
  $("calc-checked").innerHTML = calcTime + (calcMoved.length ? ` <b>No longer on that team, so taken out of this trade: ${esc(calcMoved.join(", "))}.</b>` : "");
}
function recheckCalc(changed, time){
  calcTime = time;
  if (changed) {
    calcPicked.forEach(k => { const m = k.slice(0, k.lastIndexOf("|")), id = k.slice(m.length + 1);
      const pick = f => `k${f.season}-${f.round}-${f.original_owner}` === id, ord = {1: "1st", 2: "2nd", 3: "3rd"};
      if (id[0] === "p" ? D.rosters.some(r => r.manager === m && "p" + r.player_id === id) : D.future.some(f => f.current_owner === m && pick(f))) return;
      calcPicked.delete(k);
      const p = D.live && D.live.players[id.slice(1)], f = D.future.find(pick);
      calcMoved.push(id[0] === "p" ? (p ? p[0] : "a player") : f ? `${f.season} ${ord[f.round] || f.round + "th"} (from ${f.original_owner})` : "a pick"); });
    const at = ["calc-a-list", "calc-b-list"].map(id => [$(id), $(id).scrollTop]);
    drawCalc(); at.forEach(([box, y]) => box.scrollTop = y);
  }
  calcNote();
}
["calc-a-list", "calc-b-list"].forEach(id => $(id).onchange = e => { const i = e.target; i.checked ? calcPicked.add(i.dataset.id) : calcPicked.delete(i.dataset.id); calcMoved = []; calcNote(); judge(); });
["calc-a-picked", "calc-b-picked"].forEach(id => $(id).onclick = e => { const b = e.target.closest("button"); if (b) { calcPicked.delete(b.dataset.id); judge(); } });
$("calc-clear").onclick = () => { calcPicked.clear(); calcMoved = []; calcNote(); judge(); };

// ================= weekly recap
function renderRecap(){
  const R = D.recap || [];
  if (!R.length) { $("recap-card").style.display = "none"; return; }
  $("recap-title").textContent = `Week ${R[0].week} recap`;
  table($("t-recap"), R, [{k:"award", l:"Award"}, {k:"manager", l:"Manager", f:r => r.manager.split(", ").map(n => mlink(n)).join(", ")},
    {k:"detail", l:"Details"}], {me:isMe});
  $("recap-copy").onclick = () => {
    const text = `${D.league} – Week ${R[0].week} awards\n` + R.map(r => `• ${r.award}: ${r.manager} – ${r.detail}`).join("\n");
    const done = ok => { $("recap-copied").textContent = ok ? "Copied!" : "Couldn't copy – select the table instead."; };
    if (navigator.clipboard) navigator.clipboard.writeText(text).then(() => done(true), () => done(false));
    else done(false);
  };
}

// ================= trade finder, movers, value history
function renderTradeIdeas(){
  const sel = $("ti-mgr"), mgrs = [...new Set((D.trade_ideas || []).map(t => t.manager))].sort((a, b) => a.localeCompare(b));
  if (!mgrs.length) { $("t-ideas").innerHTML = '<p class="small">No balanced trade ideas right now.</p>'; return; }
  if (!sel.options.length) { options(sel, mgrs, "", false); sel.value = mgrs.includes(D.me) ? D.me : mgrs[0]; sel.onchange = renderTradeIdeas; }
  const has = (m, ids) => ids.split(" ").every(id => D.rosters.some(r => r.player_id === id && r.manager === m));   // skip ideas with a player who has moved since
  table($("t-ideas"), D.trade_ideas.filter(t => t.manager === sel.value && has(t.manager, t.give_ids) && has(t.partner, t.get_ids)), [
    {k:"partner", l:"With", f:r => mlink(r.partner)}, {k:"you_give", l:"You give"}, {k:"you_get", l:"You get"},
    {k:"give_value", l:"Give value", num:1, f:r => (+r.give_value).toLocaleString()}, {k:"get_value", l:"Get value", num:1, f:r => (+r.get_value).toLocaleString()},
    {k:"gap_pct", l:"Gap", num:1, f:r => r.gap_pct + "%"}, {k:"why", l:"Why it fits", f:r => `<span class="small">${esc(r.why)}</span>`},
    {k:"calc", l:"", f:r => `<button type="button" class="tocalc" data-t="${esc(JSON.stringify([r.manager, r.partner, r.give_ids, r.get_ids]))}">Open in calculator</button>`}],
    {sort:"gap_pct", dir:1});
}
$("t-ideas").addEventListener("click", e => { const b = e.target.closest(".tocalc"); if (!b) return;
  const [m, other, give, get] = JSON.parse(b.dataset.t);
  $("calc-a").value = m; $("calc-b").value = other; calcPicked.clear(); calcMoved = []; calcNote();
  give.split(" ").forEach(id => calcPicked.add(m + "|p" + id)); get.split(" ").forEach(id => calcPicked.add(other + "|p" + id));
  drawCalc();
  if (D.web) openTab("trades-calculator"); else $("calc-a").closest(".card").scrollIntoView({behavior: "smooth"}); });
function renderMovers(){
  const mv = (D.movers || []).filter(m => showFormer || statusOf[m.manager] !== "former");
  const cols = [{k:"player", l:"Player"}, {k:"position", l:"Pos"}, {k:"manager", l:"Owner", f:M},
    {k:"value_now", l:"Value", num:1, f:r => (+r.value_now).toLocaleString()},
    {k:"change_30_days", l:"30-day change", num:1, f:r => `<span class="${+r.change_30_days > 0 ? "up" : "down"}">${+r.change_30_days > 0 ? "+" : ""}${(+r.change_30_days).toLocaleString()}</span>`}];
  table($("t-risers"), mv.filter(m => +m.change_30_days > 0).slice(0, 25), cols, {sort:"change_30_days", me:isMe});
  table($("t-fallers"), mv.filter(m => +m.change_30_days < 0).slice(-25), cols, {sort:"change_30_days", dir:1, me:isMe});
}
function renderHistory(){
  const H = D.value_history || [], sel = $("hist-mgr");
  const mgrs = H.length ? Object.keys(H[0]).filter(k => k !== "date").sort((a, b) => a.localeCompare(b)) : [];
  if (!sel.options.length && mgrs.length) { options(sel, mgrs, "", false); sel.value = mgrs.includes(D.me) ? D.me : mgrs[0]; sel.onchange = renderHistory; }
  if (H.length < 2) {
    $("hist-note").textContent = `Market value of each team's current players, saved once a day. Started ${H[0] ? H[0].date : "today"} – the line appears once there are a few days saved.`;
    $("hist-chart").innerHTML = ""; $("hist-legend").innerHTML = ""; return;
  }
  $("hist-note").textContent = "Market value of each team's current players, saved once a day (today's rosters, so trades don't create jumps).";
  const m = sel.value, pts = H.map(r => ({d: r.date, v: +r[m], a: mgrs.reduce((s, k) => s + +r[k], 0) / mgrs.length}));
  const W = D.web ? 350 : 760, Ht = 220, P = {l: 56, r: 12, t: 10, b: 26};
  const lo = Math.min(...pts.flatMap(p => [p.v, p.a])) * 0.97, hi = Math.max(...pts.flatMap(p => [p.v, p.a])) * 1.03;
  const x = i => P.l + i * (W - P.l - P.r) / (pts.length - 1), y = v => P.t + (hi - v) / (hi - lo) * (Ht - P.t - P.b);
  const line = k => pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[k]).toFixed(1)}`).join("");
  const ticks = [0, 0.5, 1].map(f => lo + (hi - lo) * f);
  $("hist-legend").innerHTML = `<span><i style="background:var(--s1)"></i>${esc(m)}</span><span><i style="background:var(--text2)"></i>League average</span>`;
  $("hist-chart").innerHTML = `<svg viewBox="0 0 ${W} ${Ht}" width="100%" style="max-width:${W}px" role="img" aria-label="Team value over time">
    ${ticks.map(t => `<line x1="${P.l}" x2="${W - P.r}" y1="${y(t)}" y2="${y(t)}" stroke="var(--grid)"/><text x="${P.l - 6}" y="${y(t) + 4}" text-anchor="end" font-size="11" fill="var(--text2)">${Math.round(t).toLocaleString()}</text>`).join("")}
    <text x="${P.l}" y="${Ht - 6}" font-size="11" fill="var(--text2)">${pts[0].d}</text><text x="${W - P.r}" y="${Ht - 6}" font-size="11" fill="var(--text2)" text-anchor="end">${pts[pts.length - 1].d}</text>
    <path d="${line("a")}" fill="none" stroke="var(--text2)" stroke-width="2" stroke-dasharray="4 3"/>
    <path d="${line("v")}" fill="none" stroke="var(--s1)" stroke-width="2"/>
    ${pts.map((p, i) => `<rect class="hz" data-i="${i}" x="${x(i) - (W / pts.length) / 2}" y="0" width="${W / pts.length}" height="${Ht}" fill="transparent"/>`).join("")}
  </svg>`;
  $("hist-chart").querySelectorAll(".hz").forEach(r => { const p = pts[r.dataset.i];
    r.onmousemove = e => showTip(e, `<b>${p.d}</b><br>${esc(m)}: ${p.v.toLocaleString()}<br>League average: ${Math.round(p.a).toLocaleString()}`);
    r.onmouseleave = hideTip; });
}

function renderAll(){ renderOverview(); renderWeek(); renderFreeAgents(); renderRecap(); renderValues(); renderTradeIdeas(); renderMovers(); renderHistory();
  renderProfileOptions(); renderProfile(); renderRosters(); renderRecords();
  renderStandings(); renderSeasons(); renderH2H(); renderTrades(); renderDrafts(); renderWaivers(); }
$("show-former").onchange = e => { showFormer = e.target.checked; store.set("showFormer", showFormer ? "1" : "0"); renderAll(); };
renderAll();
</script></body></html>
"""

if WEB:
    web_app.write_site(HTML, data, payload)
    raise SystemExit

out = HERE / "dashboard.html"
out.write_text(HTML.replace("__TITLE__", f"{data['league']} - league dashboard").replace("__DATA__", payload),
               encoding="utf-8")
print(f"Dashboard saved to {out.name}")
if "--open" in sys.argv:
    webbrowser.open(out.as_uri())
