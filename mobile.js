// mobile.js - turns the dashboard page into the phone app.
// It runs after the page's own script. The dashboard's cards are moved into five screens (Live, My Team,
// Players, Trades, League), and its wide tables are redrawn as one tappable row per player or team.
// The calculations are untouched: this file only changes how things are laid out.
"use strict";
{
  const el = (tag, cls, html = "") => { const e = document.createElement(tag); if (cls) e.className = cls; e.innerHTML = html; return e; };
  const comma = v => num(v) ? (+v).toLocaleString() : "";
  const dec = v => num(v) ? (+v).toFixed(1) : "–";
  const dot = (...parts) => parts.filter(p => p !== "" && p != null && p !== false).join(" · ");
  // colored position tag; FLEX and anything else stay gray
  const tag = p => `<span class="pos ${POS.includes(p) ? p : ""}">${esc(p)}</span>`;
  const inj = r => r.injury_status ? `<span class="warn">${esc(r.injury_status)}</span>` : "";

  // ================= rows instead of tables
  // t = title, s = smaller line under it, r = number on the right [value, label], used = columns already shown,
  // n = how many rows to show before "Show all", sort = offer a "Sort by" list
  const LOOK = {
    "t-power": {lead: r => r.rank, t: M, s: r => dot(r.record, "all-play " + r.all_play), r: r => [r.points_per_game, "per game"], used: ["rank", "manager", "record", "all_play", "points_per_game"], n: 10, sort: 1},
    "t-recap": {t: r => esc(r.award), s: r => `${r.manager.split(", ").map(n => mlink(n)).join(", ")} – ${esc(r.detail)}`, used: ["award", "manager", "detail"], n: 20},
    "t-lineups": {t: M, s: r => r.warnings ? `<span class="warn">⚠ ${esc(r.warnings)}</span>` : "", r: r => [+r.possible_gain > 0 ? `<span class="up">+${esc(r.possible_gain)}</span>` : "0", "possible gain"], used: ["manager", "possible_gain", "warnings"], n: 10},
    "t-odds": {t: M, s: r => dot(esc(r.record), esc(r.status || "")), r: r => [r.title_pct + "%", "win title"], used: ["manager", "record", "status", "title_pct"], n: 5},
    "t-tips": {t: r => esc(r.player), s: r => dot(esc(r.nfl_team)), r: r => [comma(r.times_added), "adds"], used: ["player", "position", "nfl_team", "times_added"], n: 10},
    "t-drops": {t: r => esc(r.player), s: r => dot("on " + mlink(r.manager)), r: r => [comma(r.times_dropped), "drops"], used: ["player", "position", "manager", "times_dropped"], n: 10},
    "t-fa-top": {t: r => esc(r.player), s: r => dot(`<b>${esc(r.fit)}</b>`, esc(r.nfl_team), inj(r)), r: r => +r.projected_this_week ? [dec(r.projected_this_week), "proj"] : [comma(r.value), "value"], used: ["player", "fit"], n: 5},
    "t-fa": {t: r => esc(r.player), s: r => dot(esc(r.nfl_team), r.opponent ? "vs " + esc(r.opponent) : "", inj(r)), r: r => [dec(r.projected_this_week), "proj"], used: ["player", "opponent"], n: 10, sort: 1},
    "t-fa-drops": {t: r => esc(r.player), s: r => dot(esc(r.nfl_team), r.age && "age " + esc(r.age), inj(r)), r: r => [comma(r.value), "value"], used: ["player", "value"], n: 5},
    "t-faab": {t: M, s: r => +r.open_spots ? `${esc(r.open_spots)} open roster spot${r.open_spots === "1" ? "" : "s"}` : "roster full", r: r => ["$" + esc(r.faab_left), "left"], used: ["manager", "faab_left", "open_spots"], n: 10},
    "t-risers": {t: r => esc(r.player), s: r => dot(mlink(r.manager), "now " + comma(r.value_now)), r: r => [`<span class="up">+${comma(r.change_30_days)}</span>`, "30 days"], used: ["player", "position", "manager", "value_now", "change_30_days"], n: 15},
    "t-fallers": {t: r => esc(r.player), s: r => dot(mlink(r.manager), "now " + comma(r.value_now)), r: r => [`<span class="down">${comma(r.change_30_days)}</span>`, "30 days"], used: ["player", "position", "manager", "value_now", "change_30_days"], n: 15},
    "t-buy": {t: r => esc(r.player), s: r => dot(mlink(r.manager), inj(r)), r: r => ["+" + r.gap_pct + "%", "experts higher"], used: ["player", "position", "manager", "gap_pct"], n: 10},
    "t-sell": {t: r => esc(r.player), s: r => dot(mlink(r.manager), inj(r)), r: r => [r.gap_pct + "%", "experts lower"], used: ["player", "position", "manager", "gap_pct"], n: 10},
    "t-ideas": {t: r => "Get " + esc(r.you_get), s: r => `Give ${esc(r.you_give)}<br>with ${mlink(r.partner)}`, r: r => [r.gap_pct + "%", "gap"], used: ["you_get", "you_give", "partner", "gap_pct"], n: 10},
    "t-teamvalues": {lead: r => r.rank, t: M, s: r => esc(r.most_valuable_player), r: r => [comma(r.total_value), "total"], used: ["rank", "manager", "most_valuable_player", "total_value"], n: 10},
    "t-ages": {t: M, s: r => `production-weighted ${esc(r.production_weighted_age)}`, r: r => [r.avg_age, "avg age"], used: ["manager", "avg_age", "production_weighted_age"], n: 10},
    "t-future": {t: M, r: r => [r.total, "picks"], used: ["manager", "total"], n: 10, long: 1},
    "t-standings": {t: M, s: r => dot(recStr(r), `${r.championships} title${r.championships === "1" ? "" : "s"}`, `${r.playoff_appearances} playoffs`), r: r => [(r.win_pct * 100).toFixed(1) + "%", "wins"], used: ["manager", "wins", "losses", "ties", "win_pct", "championships", "playoff_appearances"], n: 14, sort: 1},
    "t-seasons": {t: M, s: r => dot(r.season, recStr(r), r.final_result === "CHAMPION" ? '<b class="gold">Champion</b>' : esc(r.final_result)), r: r => [Math.round(r.points_for).toLocaleString(), "points"], used: ["manager", "season", "wins", "losses", "points_for", "final_result"], n: 14, sort: 1},
    "prof-seasons": {t: r => esc(r.season), s: r => dot(esc(r.team_name), r.final_result === "CHAMPION" ? '<b class="gold">Champion</b>' : esc(r.final_result)), r: r => [recStr(r), "record"], used: ["season", "team_name", "wins", "losses", "final_result"], n: 10},
    "t-trades": {t: r => dot(esc(r.date), esc(r.verdict)), s: r => [1, 2, 3].filter(i => r["manager_" + i]).map(i => `<b>${mlink(r["manager_" + i])}</b> got ${esc(r["manager_" + i + "_received"])}`).join("<br>"), used: ["date", "manager_1", "manager_2", "manager_3"], n: 8, sort: 1},
    "t-picks": {t: r => `${esc(r.season)} round ${esc(r.round)}`, s: r => `${mlink(r.original_owner)} → ${mlink(r.final_owner)}${r.became ? "<br>" + esc(r.became) : ""}`, used: ["season", "round", "original_owner", "final_owner", "became"], n: 8},
    "t-drafts": {t: r => esc(r.player), s: r => dot(`${esc(r.season)} ${esc(r.draft)} ${esc(r.pick)}`, mlink(r.manager)), r: r => [Math.round(r.started_points_for_drafter).toLocaleString(), "started pts"], used: ["player", "position", "season", "draft", "pick", "manager", "started_points_for_drafter"], n: 15, sort: 1},
    "t-waivers": {t: M, s: r => dot(r.season, `${r.waiver_claims} claims`, `${r.free_agent_adds} free agents`), r: r => ["$" + esc(r.faab_spent), "spent"], used: ["season", "manager", "waiver_claims", "free_agent_adds", "faab_spent"], n: 10, sort: 1},
    "t-bids": {t: r => esc(r.added), s: r => dot(mlink(r.manager), `${esc(r.season)} week ${esc(r.week)}`), r: r => ["$" + esc(r.bid), "bid"], used: ["added", "manager", "season", "week", "bid"], n: 5},
  };
  const chosen = {};   // what the viewer picked for each list: sort column, direction, show all

  // one row: extra = [[label, html], ...] shown when it's tapped
  function rowHtml({lead, pos, title, sub, right, extra, me, long}){
    const inner = `${lead !== undefined ? `<span class="lead">${esc(lead)}</span>` : pos ? tag(pos) : ""}<div class="main"><div class="ttl">${title}</div>${sub ? `<div class="sb">${sub}</div>` : ""}</div>
      ${right ? `<div class="rt">${right[0]}<small>${esc(right[1])}</small></div>` : ""}`;
    const x = (extra || []).filter(e => e[1] !== "" && e[1] != null);
    if (!x.length) return `<div class="row ${me ? "mine" : ""}">${inner}</div>`;
    return `<details class="${me ? "mine" : ""}"><summary class="row">${inner}<span class="chev">›</span></summary><dl class="more">${x.map(([l, v]) =>
      long || String(v).replace(/<[^>]*>/g, "").length > 34 ? `<dt class="long">${esc(l)}</dt><dd class="long">${v}</dd>` : `<dt>${esc(l)}</dt><dd>${v}</dd>`).join("")}</dl></details>`;
  }

  table = function(box, rows, cols, opts = {}){
    const id = box.id, look = LOOK[id] || {t: r => (cols[0].f || (x => esc(x[cols[0].k])))(r), used: [cols[0].k], n: 10};
    const pick = chosen[id] = chosen[id] || {};
    const cell = (c, r) => c.f ? c.f(r) : esc(r[c.k]);
    const draw = () => {
      const key = pick.key || opts.sort, dir = pick.key ? pick.dir : opts.dir || -1, list = [...rows];
      if (key) list.sort((a, b) => { const x = a[key], y = b[key], ex = x === "" || x == null, ey = y === "" || y == null;
        if (ex || ey) return ex - ey;   // blanks always last
        return (num(x) && num(y) ? x - y : String(x).localeCompare(String(y), undefined, {numeric: true})) * dir; });
      const sortCol = pick.key && cols.find(c => c.k === pick.key && c.num);
      const shown = pick.all ? list : list.slice(0, look.n);
      const sorter = look.sort && rows.length > 5 ? `<div class="sortby"><label for="sort-${id}">Sort by</label><select id="sort-${id}">${cols.map(c => `<option value="${c.k}" ${c.k === key ? "selected" : ""}>${esc(c.l)}</option>`).join("")}</select><button type="button" aria-label="Reverse the order">${dir > 0 ? "↑" : "↓"}</button></div>` : "";
      box.innerHTML = sorter + (list.length ? `<div class="rows">${shown.map(r => rowHtml({
        lead: look.lead ? look.lead(r) : undefined, pos: r.position, title: look.t(r), sub: look.s && look.s(r), me: opts.me && opts.me(r), long: look.long,
        right: sortCol ? [cell(sortCol, r) || "–", sortCol.l] : look.r && look.r(r),
        extra: cols.filter(c => !look.used.includes(c.k)).map(c => [c.l, cell(c, r)])})).join("")}</div>` : '<p class="small">Nothing to show.</p>')
        + (list.length > shown.length ? `<button type="button" class="showall">Show all ${list.length}</button>` : "");
      const sel = box.querySelector(".sortby select");
      if (sel) { sel.onchange = () => { pick.key = sel.value; const c = cols.find(c => c.k === sel.value); pick.dir = c.num && !["rank", "overall", "regular_season_rank"].includes(c.k) || c.k === "season" || c.k === "date" ? -1 : 1; draw(); };
        box.querySelector(".sortby button").onclick = () => { pick.key = key; pick.dir = -dir; draw(); }; }
      const more = box.querySelector(".showall"); if (more) more.onclick = () => { pick.all = true; draw(); };
    };
    draw();
  };

  // ================= screens
  const main = document.querySelector("main"), card = id => $(id).closest(".card"), screens = {}, titles = {};
  function screen(name, title, ...nodes){ const s = el("div", "screen"); s.dataset.name = name; nodes.forEach(n => s.append(n)); main.append(s); screens[name] = s; titles[name] = title; return s; }
  const box = (title, id, note = "") => el("div", "card", `<h2>${title}</h2>${note ? `<p class="note">${note}</p>` : ""}<div id="${id}"></div>`);
  const srcControls = $("value-src").closest(".controls");

  screen("live", "Live", card("matchups"), card("t-odds"), $("recap-card"));
  const strip = el("button", "strip"); strip.type = "button"; strip.hidden = true;   // your matchup at a glance; opens Live
  screen("team", "My Team", $("stale"), strip, $("my-warn"), box("Lineup check", "tm-line"), box("Roster", "tm-roster", "The number on the right is this week's projection. Tap a player for values and season points."), card("t-fa-drops"), box("Your future picks", "tm-picks"));
  const search = el("div", "", `<div class="controls"><input type="search" id="pl-q" placeholder="Search every player..." aria-label="Search every player" style="width:100%"></div>`);
  const found = box("Search results", "pl-found"); found.hidden = true;
  $("fa-q").hidden = true;   // the search box at the top covers it
  screen("players-free", "Players", card("t-fa-top"), card("t-fa"), card("t-faab"));
  screen("players-rising", "Players", card("t-risers"));
  screen("players-falling", "Players", card("t-fallers"));
  screen("players-buy", "Players", card("t-buy"));
  screen("players-sell", "Players", card("t-sell"));
  screen("players-trending", "Players", card("t-tips"), card("t-drops"));
  screen("trades-finder", "Trades", card("t-ideas"));
  screen("trades-scouting", "Trades", box("Scouting reports", "sc-list", "How each manager trades, worked out from every finished trade, bid and lineup in the league's history. Tap one for the full report and how to approach them."));
  screen("trades-calculator", "Trades", card("calc-a"));
  screen("trades-values", "Trades", card("valuebars"), card("hist-chart"), card("t-teamvalues"));
  screen("trades-history", "Trades", card("tradebars"), card("t-trades"), card("t-picks"));

  const MENU = [
    ["power", "Power rankings", "This season's rankings, luck and champions", [$("tiles"), card("t-power"), card("winbars"), card("luckbars"), card("champs")]],
    ["standings", "All-time standings", "Every manager's career record", [card("t-standings")]],
    ["managers", "Manager profiles", "Rivals, best trades and draft picks", [$("prof-mgr").closest(".controls"), $("profile")]],
    ["rosters", "All rosters", "Every team, roster ages and future picks", [card("roster-view"), card("t-ages"), card("t-future")]],
    ["records", "Record book", "The league's highs and lows", [card("my-records"), $("rec-mine").closest(".controls"), $("rec-grid"), document.querySelector("#records > p.small")]],
    ["seasons", "Season by season", "Final standings for each year", [card("t-seasons")]],
    ["h2h", "Head-to-head", "One manager against everyone", [el("div", "card", `<div class="controls"><label>Manager <select id="hh-mgr"></select></label></div><div id="hh-list"></div>`)]],
    ["drafts", "Drafts", "Every pick since the startup draft", [card("t-drafts")]],
    ["waivers", "Waivers", "Spending by season and biggest bids", [card("t-waivers"), card("t-bids")]],
  ];
  const menu = el("div", "card menu", MENU.map(([id, name, about]) => `<button type="button" data-go="league-${id}"><span>${name}<small>${about}</small></span><b class="small">›</b></button>`).join(""));
  const about = el("p", "small"); about.append($("sub"));
  screen("league", "League", menu, $("show-former").closest("label"), about);
  MENU.forEach(([id, name, , nodes]) => screen("league-" + id, name, ...nodes));

  screen("ask", "Ask AI", el("div", "card", `<h2>Dynasty advisor</h2><p class="lede">Pick a question or type your own. The app adds your roster, every team, values, picks and league rules, then you paste it into Claude.</p>
    <div class="asks">${QUESTIONS.map(([name], i) => `<button type="button" data-i="${i}">${esc(name)}</button>`).join("")}</div>
    <textarea id="ask-q" rows="5" aria-label="Your question" placeholder="Example: Should I trade Jonathan Taylor for a younger back?"></textarea>
    <button type="button" class="gold-btn" id="ask-go">Copy and open Claude</button>
    <div class="ask2"><button type="button" id="ask-copy">Copy only</button><button type="button" id="ask-share">Share to an app</button></div>
    <p id="ask-msg" role="status"></p>`),
    el("div", "card", `<h2>How it works</h2><ol class="steps"><li>Tap <b id="ask-step1">Copy and open Claude</b>.</li><li>Press and hold in the message box, then tap <b>Paste</b>.</li><li>Send it. Ask follow-ups in the same chat without copying again.</li></ol>
    <p class="small">It uses your own Claude account and its normal limits. Start a new copy when you want fresh scores and values. AI can be wrong, so check big moves yourself.</p>
    <details id="ask-proj"><summary>Open in my Claude project</summary><p class="small">Open your project at claude.ai in a web browser, copy its address, and paste it here. It's saved only on this device.</p>
      <input type="url" id="ask-url" aria-label="Claude project link" placeholder="Paste your project link" autocomplete="off"><div class="ask2"><button type="button" id="ask-save">Save</button><button type="button" id="ask-clear">Use a new chat instead</button></div><p id="ask-pmsg" role="status"></p></details>
    <details id="ask-see"><summary>See what gets copied</summary><pre></pre></details>`));

  const SEGS = {
    players: [["free", "Free agents"], ["rising", "Rising"], ["falling", "Falling"], ["buy", "Buy low"], ["sell", "Sell high"], ["trending", "Trending"]],
    trades: [["finder", "Finder"], ["scouting", "Scouting"], ["calculator", "Calculator"], ["values", "Team values"], ["history", "History"]],
  };
  const segBox = el("div", "segs");
  main.prepend(search, segBox, found, srcControls);

  // ================= moving around (the phone's Back button works because each screen is a history step)
  const HOME = "team";   // the screen the app opens on
  const TABS5 = [["team", "My Team", '<path d="M8 4 3 7l2 4 2-1v10h10V10l2 1 2-4-5-3a4 4 0 0 1-8 0z"/>'],
    ["live", "Live", '<circle cx="12" cy="12" r="2.5"/><path d="M7.5 7.5a6.4 6.4 0 0 0 0 9M16.500 7.500a6.400 6.400 0 0 1 0 9M4.500 4.500a10.600 10.600 0 0 0 0 15M19.500 4.500a10.600 10.600 0 0 1 0 15"/>'],
    ["players", "Players", '<circle cx="10.500" cy="10.500" r="6.500"/><path d="m15.500 15.500 5 5"/>'],
    ["trades", "Trades", '<path d="M4 8h15l-4-4M20 16H5l4 4"/>'],
    ["league", "League", '<path d="M7 4h10v5a5 5 0 0 1-10 0zM7 6H4c0 3 1 5 3.500 5M17 6h3c0 3-1 5-3.500 5M12 14v4M8 20h8"/>']];
  const last = {players: "players-free", trades: "trades-finder"};   // which choice was open last
  const OLD = {week: "live", overview: "league-power", freeagents: "players-free", values: "trades-values", managers: "league-managers", rosters: "league-rosters",
    records: "league-records", standings: "league-standings", seasons: "league-seasons", h2h: "league-h2h", trades: "trades-history", drafts: "league-drafts", waivers: "league-waivers"};
  const bar = el("div", "", `<div><button id="back" type="button" aria-label="Back" hidden>‹</button><h1></h1><button id="ask-open" type="button">Ask AI</button></div>`); bar.id = "bar";
  const tabs = el("nav", "", `<div>${TABS5.map(([id, name, svg]) => `<button type="button" data-tab="${id}"><svg viewBox="0 0 24 24" aria-hidden="true">${svg}</svg>${name}</button>`).join("")}</div>`); tabs.id = "tabs";
  document.body.append(bar, tabs);

  let now = null, depth = 0; const scrolls = {};   // depth = how many screens deep, so Back never leaves the app by surprise
  function show(name, scroll = 0){
    if (now) scrolls[now] = scrollY;
    now = name;
    const tab = name.split("-")[0], segs = SEGS[tab];
    for (const k in screens) screens[k].classList.toggle("on", k === name);
    tabs.querySelectorAll("button").forEach(b => { b.classList.toggle("on", b.dataset.tab === tab); b.dataset.tab === tab ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"); });
    bar.querySelector("h1").textContent = titles[name];
    $("back").hidden = !name.startsWith("league-") && name !== "ask"; $("ask-open").hidden = name === "ask";
    segBox.style.display = segs ? "" : "none"; search.style.display = tab === "players" ? "" : "none";
    srcControls.style.display = name === "trades-values" || name === "trades-calculator" ? "" : "none";
    if (segs) { last[tab] = name;
      segBox.innerHTML = segs.map(([id, label]) => `<button type="button" data-seg="${tab}-${id}" class="${tab + "-" + id === name ? "on" : ""}">${label}</button>`).join("");
      const on = segBox.querySelector(".on"); segBox.scrollLeft = on.offsetLeft - 60; }
    runSearch();
    scrollTo(0, scroll);
  }
  function go(name, replace){ if (!screens[name]) name = HOME;
    if (name === now) { scrollTo({top: 0, behavior: "smooth"}); return; }
    if (now) scrolls[now] = scrollY;
    if (!replace) depth++;
    history[replace ? "replaceState" : "pushState"]({depth}, "", "#" + name); show(name); }
  addEventListener("popstate", e => { depth = (e.state && e.state.depth) || 0; let name = location.hash.slice(1);
    if (name.startsWith("open-")) { name = name.slice(5); history.replaceState({depth}, "", "#" + name); }   // an icon shortcut, used while the app was already open
    if (screens[name] && name !== now) show(name, scrolls[name] || 0); });
  history.scrollRestoration = "manual";
  tabs.onclick = e => { const b = e.target.closest("button"); if (b) go(last[b.dataset.tab] || b.dataset.tab); };
  segBox.onclick = e => { const b = e.target.closest("button"); if (b) { $("pl-q").value = ""; go(b.dataset.seg, true); } };
  menu.onclick = e => { const b = e.target.closest("button"); if (b) go(b.dataset.go); };
  $("back").onclick = () => depth > 0 ? history.back() : go(now === "ask" ? HOME : "league", true);
  openTab = id => go(OLD[id] || id);   // tapping a manager's name anywhere opens their profile

  // ================= scouting list: tap a manager for the full report on their profile
  function renderScouting(){
    $("sc-list").innerHTML = D.scouting.length ? `<div class="rows">${D.scouting.map(s => rowHtml({title: mlink(s.manager), me: s.me, sub: dot(...[s.state, ...s.tags].map(esc)),
      right: s.me ? ["You", ""] : s.with_me.n ? [`${s.with_me.won}-${s.with_me.lost}`, "you v them"] : ["–", "no trades"]})).join("")}</div>` : '<p class="small">No scouting reports in this update.</p>';
  }
  $("sc-list").onclick = e => { const r = e.target.closest(".row"); if (r && !e.target.closest("a.mgr")) r.querySelector("a.mgr").click(); };

  // ================= Ask AI (the briefing itself is written by ask.js)
  $("ask-open").onclick = () => go("ask");
  const askSay = (text, bad) => { $("ask-msg").textContent = text; $("ask-msg").className = bad ? "warn" : "up"; };
  const askShowText = () => { $("ask-see").querySelector("pre").textContent = buildBriefing($("ask-q").value); };
  document.querySelector(".asks").onclick = e => { const b = e.target.closest("button"); if (!b) return;
    $("ask-q").value = QUESTIONS[b.dataset.i][1]; $("ask-q").oninput(); };
  $("ask-q").oninput = () => { document.querySelectorAll(".asks button").forEach(b => b.classList.toggle("on", QUESTIONS[b.dataset.i][1] === $("ask-q").value)); askSay(""); if ($("ask-see").open) askShowText(); };
  $("ask-see").ontoggle = () => { if ($("ask-see").open) askShowText(); };
  async function askCopy(){
    try { await navigator.clipboard.writeText(buildBriefing($("ask-q").value)); return true; }
    catch (e) { $("ask-see").open = true; askShowText(); askSay("Your browser blocked copying. Open “See what gets copied” below and copy the text from there.", true); return false; }
  }
  $("ask-copy").onclick = async () => { if (await askCopy()) askSay("Copied. Paste it into any AI chat."); };
  $("ask-go").onclick = async () => { if (!await askCopy()) return;
    askSay("Copied. Paste it into the Claude message box and send."); window.open(askProject() || "https://claude.ai/new", "_blank", "noopener"); };
  // the viewer's own project link stays on their device; only a claude.ai project address is ever opened
  const PROJ = "ask-project";
  const cleanProject = t => { const m = /^(?:https:\/\/)?claude\.ai\/(code\/)?project\/([\w-]+)\/?(?:[?#].*)?$/i.exec(t.trim()); return m ? `https://claude.ai/${m[1] ? "code/" : ""}project/${m[2]}` : ""; };   // newer projects have /code/ in the address
  function askProject(){ try { return cleanProject(localStorage.getItem(PROJ) || ""); } catch (e) { return ""; } }
  function askLabel(){ const p = askProject(); $("ask-url").value = p; $("ask-clear").hidden = !p; $("ask-go").textContent = p ? "Copy and open my project" : "Copy and open Claude"; $("ask-step1").textContent = $("ask-go").textContent; }
  const projSay = (text, bad) => { $("ask-pmsg").textContent = text; $("ask-pmsg").className = bad ? "warn" : "up"; };
  $("ask-save").onclick = () => { const p = cleanProject($("ask-url").value);
    if (!p) return projSay("That isn't a Claude project link. It should start with https://claude.ai/project/ or https://claude.ai/code/project/", true);
    try { localStorage.setItem(PROJ, p); } catch (e) { return projSay("This browser won't let the app save the link.", true); }
    askLabel(); projSay("Saved. The gold button now opens your project."); };
  $("ask-clear").onclick = () => { try { localStorage.removeItem(PROJ); } catch (e) {} askLabel(); projSay("Removed. The gold button opens a new chat."); };
  askLabel();
  $("ask-share").hidden = !navigator.share;
  $("ask-share").onclick = () => navigator.share({text: buildBriefing($("ask-q").value)}).catch(e => { if (e.name !== "AbortError") askSay("Sharing didn't work. Try Copy only.", true); });

  // ================= My Team
  function drawLine(){
    const line = D.lineups.find(isMe);
    $("tm-line").innerHTML = !line ? '<p class="small">No upcoming game to check.</p>' : `<div class="small">${+line.possible_gain > 0 ? `Changing your lineup could add <b class="up">${esc(line.possible_gain)}</b> projected points.` : line.warnings ? "No better option on your bench right now." : "Your lineup is already your best projected one."} ${line.checked ? `Checked at ${esc(line.checked)}.` : "Checked in the last daily update."}</div>`
      + (+line.possible_gain > 0 ? line.suggested_changes.split("; ").map(s => `<div class="swap">${esc(s)}</div>`).join("") : "") + (line.shuffle ? '<p class="small">You may need to move a player to another slot to make this fit.</p>' : "");
  }
  function renderTeam(){
    drawLine();
    const mine = D.rosters.filter(isMe), wk = Object.keys(D.live.proj)[0], proj = D.live.proj[wk] || {};
    const order = {starter: 0, bench: 1, IR: 2, taxi: 3}, label = {starter: "Starters", bench: "Bench", IR: "Injured reserve", taxi: "Taxi squad"};
    const pos = p => (POS.indexOf(p) + 9) % 9;
    const open = new Set([...$("tm-roster").querySelectorAll("details[open] .ttl")].map(t => t.textContent));   // keep opened rows open
    $("tm-roster").innerHTML = Object.keys(order).map(slot => { const g = mine.filter(r => r.slot === slot).sort((a, b) => pos(a.position) - pos(b.position) || (proj[b.player_id] || 0) - (proj[a.player_id] || 0));
      return g.length ? `<div class="grp">${label[slot]} (${g.length})</div><div class="rows">${g.map(r => rowHtml({pos: r.position, title: esc(r.player), sub: dot(esc(r.nfl_team), r.age && "age " + esc(r.age), inj(r)),
        right: wk ? [dec(proj[r.player_id] || 0), "proj"] : [comma(r.blend_value), "value"],
        extra: [["Dynasty value (blend)", comma(r.blend_value)], ["Market value", comma(r.dynasty_value)], ["Expert value", comma(r.expert_value)], ["Points this season", dec(r.season_total_points)], ["Points in your lineup", dec(r.season_started_points)]]})).join("")}</div>` : ""; }).join("");
    $("tm-roster").querySelectorAll("details").forEach(d => d.open = open.has(d.querySelector(".ttl").textContent));
    const ord = n => ({1: "1st", 2: "2nd", 3: "3rd"}[n] || n + "th"), years = {};
    D.future.filter(f => f.current_owner === D.me).forEach(f => (years[f.season] = years[f.season] || []).push(f));
    $("tm-picks").innerHTML = `<div class="rows">${Object.keys(years).sort().map(y => rowHtml({title: y, right: [years[y].length, "picks"],
      sub: years[y].sort((a, b) => a.round - b.round).map(f => ord(f.round) + (f.original_owner !== D.me ? ` (from ${esc(f.original_owner)})` : "")).join(", ")})).join("")}</div>` || "";
  }

  // ================= search across every player, rostered or not
  function runSearch(){
    const q = $("pl-q").value.trim().toLowerCase(), on = now && now.startsWith("players") && q.length > 1;
    found.hidden = !on; segBox.classList.toggle("dim", !!on);
    if (now && now.startsWith("players")) screens[now].classList.toggle("on", !on);
    if (!on) return;
    const hit = r => r.player.toLowerCase().includes(q);
    const all = [...D.rosters.filter(hit).map(r => ({...r, val: +r.blend_value || 0})), ...D.free_agents.filter(hit).map(r => ({...r, manager: "", val: +r.value || 0}))].sort((a, b) => b.val - a.val);
    const have = new Set(all.map(r => r.player_id)), listed = new Set([...D.rosters, ...D.free_agents].map(r => r.player_id));
    const rest = Object.entries(D.live.players).filter(([id, p]) => !listed.has(id) && !have.has(id) && p[0].toLowerCase().includes(q))
      .map(([id, p]) => ({player_id: id, player: p[0], position: p[1], nfl_team: p[2], injury_status: p[3], manager: "", val: 0}));
    const wk = Object.keys(D.live.proj)[0], proj = D.live.proj[wk] || {}, list = [...all, ...rest];
    $("pl-found").innerHTML = list.length ? `<div class="rows">${list.slice(0, 25).map(r => rowHtml({pos: r.position, title: esc(r.player), me: r.manager === D.me,
      sub: dot(esc(r.nfl_team), r.manager ? mlink(r.manager) : '<b class="up">Free agent</b>', inj(r)), right: [r.val ? comma(r.val) : "–", "value"],
      extra: [[`Projected week ${wk}`, wk ? dec(proj[r.player_id] || 0) : ""], ["Last 3 games", esc(r.last_games || "")], ["Points this season", r.manager ? dec(r.season_total_points) : ""], ["Age", esc(r.age || "")]]})).join("")}</div>${list.length > 25 ? '<p class="small">Showing the first 25. Type more of the name.</p>' : ""}`
      : '<p class="small">No player found with that name.</p>';
  }
  $("pl-q").oninput = runSearch;

  // ================= head-to-head: one manager at a time
  function renderHeadToHead(){
    const sel = $("hh-mgr"), prev = sel.value || D.me, names = visibleManagers();
    options(sel, names, "", false); sel.value = names.includes(prev) ? prev : D.me;
    const games = r => +r.reg_season_wins + +r.reg_season_losses + +r.reg_season_ties, pct = r => (+r.reg_season_wins + r.reg_season_ties / 2) / games(r);
    const rows = D.h2h.filter(r => r.manager === sel.value && visible(r.opponent) && games(r)).sort((a, b) => pct(b) - pct(a));
    $("hh-list").innerHTML = `<div class="rows">${rows.map(r => rowHtml({title: mlink(r.opponent), sub: `average ${esc(r.avg_points_for)} – ${esc(r.avg_points_against)}${+r.playoff_wins + +r.playoff_losses ? ` · playoffs ${r.playoff_wins}-${r.playoff_losses}` : ""}`,
      right: [`<span class="${pct(r) > .5 ? "up" : pct(r) < .5 ? "down" : ""}">${r.reg_season_wins}-${r.reg_season_losses}${+r.reg_season_ties ? "-" + r.reg_season_ties : ""}</span>`, "record"]})).join("")}</div>`;
  }
  $("hh-mgr").onchange = renderHeadToHead;
  renderH2H = renderHeadToHead;

  // ================= small changes to the dashboard's own drawing
  // explanations go behind an "i" button
  function tidy(root){ root.querySelectorAll(".card").forEach(c => { const h = c.querySelector("h2"), n = c.querySelector(".note");
    if (!h || !n || h.querySelector(".info")) return;
    if (["hist-note", "my-records-note"].includes(n.id)) { n.classList.add("keep"); return; }
    const b = el("button", "info", "ⓘ"); b.type = "button"; b.setAttribute("aria-label", "What is this?"); b.setAttribute("aria-expanded", "false");
    b.onclick = () => b.setAttribute("aria-expanded", n.classList.toggle("show")); h.append(b); }); }
  const after = (fn, then) => function(...a){ fn.apply(this, a); then(); };

  // scores count up (or down) to their new value, and win bars slide, when a refresh changes them
  const still = matchMedia("(prefers-reduced-motion: reduce)"), shown = {};
  function countTo(node, from, to){
    const t0 = performance.now(), step = t => { const f = Math.min(1, (t - t0) / 700), e = 1 - (1 - f) ** 3;
      node.data = (from + (to - from) * e).toFixed(1) + " "; if (f < 1 && node.isConnected) requestAnimationFrame(step); };
    requestAnimationFrame(step);
  }
  function dressMatchups(){
    document.querySelectorAll("#matchups .mcard").forEach((c, i) => {
      const m = D.matchups[i], p = +m.team_a_win_pct, key = m.team_a + "|" + m.team_b, old = shown[key], move = old && !still.matches && !document.hidden;
      c.querySelectorAll(".track").forEach(t => t.remove());
      const who = m.team_a === D.me ? "a" : m.team_b === D.me ? "b" : "";
      const bar = el("div", "split", `<i class="${who === "a" ? "you" : !who && p >= 50 ? "fav" : ""}"></i><i class="${who === "b" ? "you" : !who && p < 50 ? "fav" : ""}"></i>`);
      const a = bar.firstChild; a.style.width = (move ? old.p : p) + "%"; c.append(bar);
      if (move && old.p !== p) { a.getBoundingClientRect(); a.style.width = p + "%"; }
      const now = [+m.team_a_projected, +m.team_b_projected];
      c.querySelectorAll(".mproj").forEach((s, j) => { if (move && old.now[j] !== now[j]) countTo(s.firstChild, old.now[j], now[j]); });
      shown[key] = {p, now};
    });
    document.querySelectorAll("#matchups .lrow .chip").forEach(x => { const p = x.textContent; x.outerHTML = tag(p); });
  }
  // the score strip on My Team: you on the left, your opponent on the right
  let stripWas = null;
  function drawStrip(){
    const m = D.matchups.find(m => m.team_a === D.me || m.team_b === D.me);
    strip.hidden = !m; if (!m) return;
    const [me, them] = m.team_a === D.me ? ["team_a", "team_b"] : ["team_b", "team_a"], n = (s, k) => +m[s + k] || 0;
    const side = s => `<span><span class="nm">${esc(m[s])}</span><b>${n(s, "_projected").toFixed(1)} </b><small>expected · ${n(s, "_live_points").toFixed(1)} scored</small></span>`;
    const win = n(me, "_win_pct"), status = $("live-status"), now = [n(me, "_projected"), n(them, "_projected")];
    strip.innerHTML = `<span class="top"><span>${esc([`Week ${m.week}`, m.game !== "Regular season" && m.game].filter(Boolean).join(" · "))}</span><span class="st ${status.classList.contains("islive") ? "islive" : ""}">${status.classList.contains("islive") ? "● Live" : ""}</span></span>
      <span class="sides">${side(me)}${side(them)}</span><span class="split"><i class="you" style="width:${win}%"></i><i></i></span>
      <span class="top"><span>${win.toFixed(0)}% to win</span><span class="go">See lineups ›</span></span>`;
    if (stripWas && !still.matches && !document.hidden) strip.querySelectorAll(".sides b").forEach((b, i) => { if (stripWas[i] !== now[i]) countTo(b.firstChild, stripWas[i], now[i]); });
    stripWas = now;
  }
  strip.onclick = () => go("live");
  new MutationObserver(drawStrip).observe($("live-status"), {childList: true, attributes: true, attributeFilter: ["class"]});   // when games start or end

  const drawMatchups = renderMatchups; let first = true;
  renderMatchups = function(){
    const mine = m => m.team_a === D.me || m.team_b === D.me;
    D.matchups.sort((a, b) => mine(b) - mine(a));
    const top = D.matchups[0];
    if (top && mine(top) && top.lineups && first) { openLineups.add(top.team_a + "|" + top.team_b); first = false; }   // your lineup starts open
    drawMatchups(); dressMatchups(); drawStrip();
    const c = document.querySelector("#matchups .mgrid > div"); if (c && top && mine(top)) c.classList.add("big");
    const h = $("week-title"), label = top ? `Week ${top.week}` : "This week";
    if (h.firstChild && h.firstChild.nodeType === 3) h.firstChild.data = label; else h.prepend(label);
  };
  const drawWeek = renderWeek;
  renderWeek = function(){ const h = $("week-title"), b = h.querySelector(".info"); drawWeek(); if (b && !h.contains(b)) h.append(b); };
  renderRosters = after(renderRosters, renderTeam);
  drawLineupCheck = after(drawLineupCheck, drawLine);
  renderFreeAgents = after(renderFreeAgents, runSearch);
  const drawProfile = renderProfile;
  renderProfile = function(){ drawProfile(); tidy($("profile"));
    const c = $("scout-card"), m = $("prof-mgr").value; if (!c || m === D.me) return;
    const b = el("button", "gold-btn", "Ask AI how to deal with them"); b.type = "button"; c.append(b);
    b.onclick = () => { $("ask-q").value = managerQuestion(m); $("ask-q").oninput(); go("ask"); }; };
  $("prof-mgr").onchange = renderProfile;
  const drawRecords = renderRecords;
  renderRecords = function(){ drawRecords();
    $("rec-grid").querySelectorAll(".card").forEach(c => { const t = c.querySelector("table"); if (!t || !t.rows.length) return;
      const d = el("details", "", `<summary>Next ${t.rows.length}</summary>`); t.replaceWith(d); d.append(t); }); };
  $("rec-n").onchange = $("rec-mine").onchange = renderRecords;

  // ================= pull down from the top to refresh (window.refreshNow is in live.js)
  const pull = el("div"); pull.id = "pull"; pull.setAttribute("role", "status"); document.body.append(pull);
  const FAR = 70; let from = null, pulled = 0, busy = false, hide = 0;
  const place = (y, text) => { pull.style.transform = `translate(-50%,${y}px)`; pull.style.opacity = Math.min(1, y / 40); if (pull.textContent !== text) pull.textContent = text; };
  const inScroller = n => { for (; n && n !== document.body; n = n.parentElement) if (n.scrollTop > 0) return true; return false; };
  const drop = () => { from = null; pulled = 0; pull.classList.remove("drag", "ready"); };
  addEventListener("touchstart", e => { drop();
    if (!busy && e.touches.length === 1 && scrollY <= 0 && !e.target.closest("#bar,#tabs,textarea,input,select") && !inScroller(e.target)) from = [e.touches[0].clientX, e.touches[0].clientY]; }, {passive: true});
  addEventListener("touchmove", e => {
    if (!from) return;
    const dx = e.touches[0].clientX - from[0], dy = e.touches[0].clientY - from[1];
    if (e.touches.length > 1 || !pulled && (dy <= 0 || Math.abs(dx) > dy)) { if (pulled) place(0, ""); drop(); return; }   // scrolling, swiping sideways or pinching
    if (e.cancelable) e.preventDefault();
    clearTimeout(hide); pulled = Math.max(1, Math.min(95, dy * .5));
    pull.classList.add("drag"); pull.classList.toggle("ready", pulled >= FAR);
    place(pulled, pulled >= FAR ? "Let go to refresh" : "Pull to refresh"); }, {passive: false});
  addEventListener("touchcancel", () => { if (pulled) place(0, ""); drop(); });
  addEventListener("touchend", async () => {
    if (!pulled) return drop();
    const go = pulled >= FAR; drop();
    if (!go) return place(0, "");
    busy = true; place(56, "Refreshing…");
    place(56, await window.refreshNow().catch(() => "Couldn't refresh. Try again in a minute."));
    busy = false; hide = setTimeout(() => place(0, ""), 1800); });

  renderAll(); renderScouting();
  tidy(document);
  // a fresh launch opens HOME, even from icons added when the app's start address was #week or #live; a reload stays put
  const start = window.startHash || "", fresh = !window.startState && ["", "week", "live"].includes(start);
  const name = start.startsWith("open-") ? start.slice(5) : fresh ? HOME : OLD[start] || start;   // open- = one of the icon's shortcuts (web_app.py)
  depth = (window.startState && window.startState.depth) || 0;   // kept when the page reloads itself
  history.replaceState({depth}, "", "#" + (screens[name] ? name : HOME));
  show(screens[name] ? name : HOME);
}
