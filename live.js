// live.js - the live part of the phone app.
// Runs in the browser after the page's own script. It reads Sleeper (scores, lineups, rosters, projections)
// and ESPN's public scoreboard (game clocks), then redraws the "This week" matchups. Nothing is sent anywhere.
"use strict";
(() => {
  const L = D.live, API = "https://api.sleeper.app";
  const state = {injury: {}, week: null, sched: null, bracket: null, proj: null, projAt: 0, slowAt: 0, matchups: null, okAt: null, failed: false};
  const getJson = async url => {
    const r = await fetch(url, {cache: "no-store", signal: AbortSignal.timeout(15000)});
    if (!r.ok) throw new Error(r.status + " " + url);
    return r.json();
  };
  const round1 = v => Math.round(v * 10) / 10;

  // ---- app housekeeping: wording, offline copy, picking up the daily update
  $("week-note").textContent = "Expected = points scored so far + projections for whatever is left of each starter's game. Win chances account for how much each score can still swing. Refreshes by itself about once a minute during games.";
  const stale = document.querySelector("#stale .banner");
  if (stale) stale.innerHTML = "<b>⚠ The daily update is running late.</b> Live scores still work, but values, free agents and title odds may be old.";
  if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("sw.js").catch(() => {});
  async function checkVersion(){
    try { const v = await getJson("version.json"); if (v.version > D.version) { location.reload(); return true; } } catch (e) { /* offline */ }
    return false;
  }

  // ---- which week to show: the first one that isn't finished
  async function findWeek(){
    const s = await getJson(API + "/v1/state/nfl");
    if (String(s.season) !== String(L.season) || s.season_type !== "regular") return null;
    const w = Math.max(+s.week || 0, L.last_week + 1);
    return w <= L.final_week ? w : null;
  }

  // ---- NFL games: team -> {state: pre / in / post, left: share of the game still to play, label}
  const FIX = {WSH: "WAS", JAC: "JAX", LA: "LAR"};
  async function getGames(week){
    const d = await getJson(`https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week=${week}&dates=${L.season}`);
    if (d.week && +d.week.number !== week) throw new Error("scoreboard is showing another week");
    const games = {};
    for (const ev of d.events || []) {
      const st = ev.status || {}, phase = (st.type || {}).state || "pre";
      const left = phase === "pre" ? 1 : phase === "post" ? 0 : st.period > 4 ? 0.03 : Math.min(1, Math.max(0, ((4 - st.period) * 900 + (st.clock || 0)) / 3600));
      const when = new Date(ev.date);
      const label = phase === "post" ? "final" : phase === "in" ? (st.type.shortDetail || "live")
        : when.toLocaleString(undefined, {weekday: "short", hour: "numeric", minute: "2-digit"});
      for (const c of ((ev.competitions || [])[0] || {}).competitors || []) {
        const t = c.team.abbreviation; games[FIX[t] || t] = {phase, left, label};
      }
    }
    if (!Object.keys(games).length) throw new Error("no games in scoreboard");
    return games;
  }

  async function getProjections(week){
    const pos = ["QB", "RB", "WR", "TE"].map(p => "position[]=" + p).join("&");
    const rows = await getJson(`${API}/projections/nfl/${L.season}/${week}?season_type=regular&${pos}`), out = {};
    for (const r of rows) { let pts = 0;
      if (r.player) state.injury[r.player_id] = r.player.injury_status || "";
      for (const k in L.scoring) if (typeof (r.stats || {})[k] === "number") pts += r.stats[k] * L.scoring[k];
      out[r.player_id] = pts; }
    if (!Object.keys(out).length) throw new Error("no projections");
    return out;
  }

  // ---- rosters and future picks: move whatever changed teams since this morning's update
  const rowOf = {}; D.rosters.forEach(r => rowOf[r.player_id] = r);   // kept so a dropped player who gets picked up again keeps his numbers
  const weekPoints = id => { const p = Object.values(L.proj).map(w => w[id]).filter(Boolean); return p.length ? round1(p.reduce((s, v) => s + v, 0) / p.length) : ""; };
  function applyPicks(traded){   // Sleeper lists only picks that were traded; every other pick is still with its first owner
    if (!Array.isArray(traded) || !traded.length) return false;
    const owner = {}; let changed = false;
    for (const t of traded) { const from = L.teams[t.roster_id], to = L.teams[t.owner_id]; if (from && to) owner[`${t.season}-${t.round}-${from.name}`] = to.name; }
    for (const f of D.future) { const now = owner[`${f.season}-${f.round}-${f.original_owner}`] || f.original_owner;
      if (now !== f.current_owner) { f.current_owner = now; changed = true; } }
    return changed;
  }
  function applyRosters(rosters, traded){
    const picksMoved = applyPicks(traded), playersMoved = movePlayers(rosters);
    if (picksMoved || playersMoved) renderRosters();
    if (playersMoved) { renderFreeAgents(); renderTradeIdeas(); }
    recheckCalc(picksMoved || playersMoved, `${traded ? "Rosters and picks" : "Rosters"} checked at ${new Date().toLocaleTimeString([], {hour: "numeric", minute: "2-digit"})}.`);
  }
  function movePlayers(rosters){   // true if anyone moved
    const where = {};
    for (const r of rosters) { const team = L.teams[r.roster_id]; if (!team) continue;
      for (const p of r.players || []) where[p] = {manager: team.name, slot: (r.reserve || []).includes(p) ? "IR" : (r.taxi || []).includes(p) ? "taxi" : (r.starters || []).includes(p) ? "starter" : "bench"}; }
    if (!Object.keys(where).length) return false;
    let changed = false;
    const known = new Set(D.rosters.map(r => r.player_id));
    const kept = D.rosters.filter(r => where[r.player_id]);
    if (kept.length !== D.rosters.length) changed = true;
    for (const r of kept) { const w = where[r.player_id];
      if (r.manager !== w.manager || r.slot !== w.slot) { r.manager = w.manager; r.slot = w.slot; changed = true; } }
    for (const id in where) if (!known.has(id)) {
      changed = true;
      if (rowOf[id]) { kept.push(Object.assign(rowOf[id], where[id])); continue; }
      const p = L.players[id] || ["Player " + id, "", "", ""], f = D.free_agents.find(x => x.player_id === id) || {};
      const wp = weekPoints(id);
      kept.push(rowOf[id] = {manager: where[id].manager, slot: where[id].slot, player: p[0], position: p[1], nfl_team: p[2], injury_status: p[3], age: f.age || "",
        player_id: id, season_started_points: 0, season_total_points: 0, dynasty_value: f.market_value || 0, expert_value: f.expert_value || 0, blend_value: f.value || 0,
        week_points: wp, points_from: wp ? "projection" : ""}); }
    if (!changed) return false;
    D.rosters = kept;
    D.free_agents = D.free_agents.filter(f => !where[f.player_id]);
    D.easy_drops = D.easy_drops.filter(d => kept.some(r => r.manager === D.me && r.player === d.player));
    return true;
  }

  // ---- matchups
  function pairUp(byRid, week){
    const pairs = [];
    if (week >= L.playoff_start && state.bracket && state.bracket.winners.length) {
      const rnd = week - L.playoff_start + 1, last = Math.max(...state.bracket.winners.map(b => b.r));
      for (const kind of ["winners", "losers"]) for (const b of state.bracket[kind]) {
        if (b.r !== rnd || !byRid[b.t1] || !byRid[b.t2]) continue;
        const label = kind === "losers" ? "Consolation" : b.p === 1 ? "Championship" : b.p === 3 ? "3rd place game" : b.p ? b.p + "th place game" : rnd === last - 1 ? "Semifinal" : "Playoffs round " + rnd;
        pairs.push([label, byRid[b.t1], byRid[b.t2]]); }
    } else {
      const by = {};
      Object.values(byRid).forEach(t => { if (t.mid != null) (by[t.mid] = by[t.mid] || []).push(t); });
      Object.keys(by).sort((a, b) => a - b).forEach(k => { if (by[k].length === 2) pairs.push(["Regular season", ...by[k]]); });
    }
    return pairs;
  }
  const erf = x => { const t = 1 / (1 + 0.3275911 * Math.abs(x));   // standard approximation
    const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x);
    return x >= 0 ? y : -y; };

  function draw(){
    const week = state.week, byRid = {}, proj = state.proj || L.proj[week] || {};
    const scored = new Set();   // fallback when game clocks aren't available: teams with a player who has points
    for (const m of state.matchups) for (const p in m.players_points || {}) if (m.players_points[p]) scored.add((L.players[p] || [])[2]);
    for (const m of state.matchups) {
      const team = L.teams[m.roster_id]; if (!team) continue;
      let live = 0, toCome = 0, pre = 0;
      const rows = (m.starters || []).map((id, i) => {
        if (!id || id === "0") return [L.slots[i] || "", {name: "Empty", note: "", pts: "–"}];
        const p = L.players[id] || ["Player " + id, "", "", ""], pts = (m.players_points || {})[id] || 0, pj = proj[id] || 0;
        const g = state.games ? state.games[p[2]] : scored.has(p[2]) ? {phase: "in", left: 0, label: "played"} : {phase: "pre", left: 1, label: ""};
        const left = g ? g.left : 0;   // no game = bye week
        live += pts; toCome += pj * left; pre += pj;
        const note = [p[2], g ? g.label : "bye", g && g.phase === "pre" && p[3] ? p[3] : ""].filter(Boolean).join(" · ");
        return [L.slots[i] || "", {name: p[0], note, pts: !g || g.phase === "pre" ? `proj ${(g ? pj : 0).toFixed(1)}` : pts.toFixed(1)}];
      });
      byRid[m.roster_id] = {name: team.name, mid: m.matchup_id, live, toCome, pre, expected: live + toCome, rows, sd: pre ? team.sd * Math.sqrt(toCome / pre) : 0};
    }
    D.matchups = pairUp(byRid, week).map(([game, a, b], i) => {
      const sd = Math.hypot(a.sd, b.sd), diff = a.expected - b.expected;
      const pa = sd ? 0.5 * (1 + erf(diff / (sd * Math.SQRT2))) : diff > 0 ? 1 : diff < 0 ? 0 : 0.5;
      const side = (k, t, p) => ({[k]: t.name, [k + "_projected"]: round1(t.expected), [k + "_live_points"]: t.live, [k + "_still_to_play"]: t.toCome, [k + "_win_pct"]: p * 100});
      return {week, matchup: i + 1, game, ...side("team_a", a, pa), ...side("team_b", b, 1 - pa),
        lineups: a.rows.map((r, j) => [r[0], r[1], (b.rows[j] || [])[1]])};
    });
    renderMatchups(); checkLineup();
  }

  // ---- your lineup against the best one you could still set: players whose games have started stay put
  const BAD = new Set(["Out", "IR", "Sus", "Suspended", "PUP", "NA", "DNR", "COV"]), RISKY = new Set(["Doubtful", "Questionable"]);   // same lists as reports.py
  const FITS = {FLEX: ["RB", "WR", "TE"], WRRB_FLEX: ["RB", "WR"], REC_FLEX: ["WR", "TE"], SUPER_FLEX: ["QB", "RB", "WR", "TE"]}, fits = s => FITS[s] || [s];
  function checkLineup(){
    const mine = state.matchups.find(m => (L.teams[m.roster_id] || {}).name === D.me);
    if (!state.proj || !state.games || !mine || !(mine.starters || []).length) return;   // without game clocks we can't tell who is locked, so keep the last check
    const real = id => id && id !== "0", p = id => L.players[id] || ["Player " + id, "", "", ""], game = id => state.games[p(id)[2]];
    const locked = id => { const g = game(id); return !!g && g.phase !== "pre"; }, pts = id => !real(id) || BAD.has(p(id)[3]) || !game(id) ? 0 : state.proj[id] || 0;
    const now = mine.starters.map((id, i) => ({id, slot: L.slots[i] || ""})), open = now.filter(s => !real(s.id) || !locked(s.id));
    const bench = D.rosters.filter(r => r.manager === D.me && r.slot !== "IR" && r.slot !== "taxi" && !locked(r.player_id)).map(r => r.player_id);
    const starting = new Set(now.map(s => s.id)), used = new Set(), pool = [...new Set([...open.map(s => s.id).filter(real), ...bench])].sort((a, b) => pts(b) - pts(a) || starting.has(b) - starting.has(a));
    [...open].sort((a, b) => fits(a.slot).length - fits(b.slot).length).forEach(s => {   // strictest slots first, then flex
      const best = pool.find(id => !used.has(id) && pts(id) > 0 && fits(s.slot).includes(p(id)[1])); if (best) { used.add(best); s.best = best; } });
    const gain = open.reduce((t, s) => t + pts(s.best) - pts(s.id), 0), total = now.reduce((t, s) => t + (open.includes(s) ? pts(s.id) : 0), 0);
    const ins = open.filter(s => s.best && !starting.has(s.best)).map(s => s.best), outs = open.filter(s => !used.has(s.id)), swaps = [];
    let shuffle = false;
    if (gain >= 0.5) ins.sort((a, b) => pts(b) - pts(a)).forEach(id => {
      const at = Math.max(0, outs.findIndex(s => fits(s.slot).includes(p(id)[1]))), out = outs.splice(at, 1)[0];
      if (out && !fits(out.slot).includes(p(id)[1])) shuffle = true;
      swaps.push(`Start ${p(id)[0]} (${pts(id).toFixed(1)}) over ${out && real(out.id) ? `${p(out.id)[0]} (${pts(out.id).toFixed(1)})` : "an empty slot"}`); });
    const empty = now.filter(s => !real(s.id)).length, warn = empty ? [`${empty} empty starting slot${empty > 1 ? "s" : ""}`] : [];
    open.filter(s => real(s.id)).forEach(({id}) => { const st = p(id)[3];
      if (BAD.has(st) || RISKY.has(st)) warn.push(`${p(id)[0]} is ${st}`); else if (!pts(id)) warn.push(`${p(id)[0]} has no projection (bye week or not playing)`); });
    D.lineups = [{week: state.week, manager: D.me, current_lineup_projected: round1(total), best_lineup_projected: round1(total + gain), possible_gain: swaps.length ? gain.toFixed(1) : "0",
      warnings: warn.join("; "), suggested_changes: swaps.join("; "), shuffle, checked: new Date().toLocaleTimeString([], {hour: "numeric", minute: "2-digit"})}];
    drawLineupCheck();
  }
  // fresh projections also bring today's injury news
  function applyProjections(proj){
    state.proj = proj; state.projAt = Date.now();
    let changed = false;
    for (const id in state.injury) if (L.players[id]) L.players[id][3] = state.injury[id];
    for (const r of [...D.rosters, ...D.free_agents, ...(D.signals || [])]) { const s = state.injury[r.player_id];
      if (s !== undefined && s !== (r.injury_status || "")) { r.injury_status = s; changed = true; } }
    const old = L.proj[state.week] || {}, moved = D.rosters.some(r => r.manager === D.me && round1(old[r.player_id] || 0) !== round1(proj[r.player_id] || 0));
    L.proj[state.week] = proj;
    draw();
    if (changed || moved) renderRosters();
    if (changed) { renderFreeAgents(); renderSignals(); recheckCalc(true, calcTime); }
  }

  const playing = () => state.games && Object.values(state.games).some(g => g.phase === "in");
  function status(){
    $("live-status").classList.toggle("islive", !state.failed && !!playing());
    const t = state.okAt ? state.okAt.toLocaleTimeString([], {hour: "numeric", minute: "2-digit"}) : "";
    $("live-status").textContent = state.failed ? (t ? `Couldn't refresh. Showing scores from ${t}.` : "Live scores aren't available right now. Showing this morning's numbers.")
      : !state.week ? "" : playing() ? `● Live · updated ${t}` : `Updated ${t} · no games being played right now`;
  }

  let busy = false, timer = null;
  async function refresh(){
    if (busy || document.hidden) return;
    busy = true; clearTimeout(timer);
    try {
      const slow = Date.now() - state.slowAt > 4 * 60e3;   // things that change less often: about every 5 minutes
      if (slow) {   // all year, because trades don't stop when the season does
        const [rosters, traded] = await Promise.all([getJson(`${API}/v1/league/${L.league_id}/rosters`), getJson(`${API}/v1/league/${L.league_id}/traded_picks`).catch(() => null)]);
        applyRosters(rosters, traded);
        if (L.status === "complete") state.slowAt = Date.now();
      }
      if (L.status !== "complete") {
        if (slow) {
          state.week = await findWeek();
          if (state.week >= L.playoff_start) { const [winners, losers] = await Promise.all(["winners", "losers"].map(k => getJson(`${API}/v1/league/${L.league_id}/${k}_bracket`)));
            state.bracket = {winners: winners || [], losers: losers || []}; }
          state.slowAt = Date.now();
        }
        if (state.week) {
          const [m, g] = await Promise.all([getJson(`${API}/v1/league/${L.league_id}/matchups/${state.week}`), getGames(state.week).catch(() => null)]);
          state.matchups = m; state.games = g || state.games;
          draw();
          if (Date.now() - state.projAt > 10 * 60e3) await getProjections(state.week).then(applyProjections).catch(e => console.warn("projections:", e.message));
        }
      }
      state.okAt = new Date(); state.failed = false;
    } catch (e) { state.failed = true; console.warn("live refresh failed:", e.message); }
    status(); busy = false;
    timer = setTimeout(refresh, playing() || state.failed ? 60e3 : 5 * 60e3);
  }
  // pulling down in the app: scores, rosters and projections right away, or the new version if there is one. Gives back what to tell the viewer.
  window.refreshNow = async () => {
    if (await checkVersion()) return "Loading today's update…";
    while (busy) await new Promise(r => setTimeout(r, 100));
    state.slowAt = state.projAt = 0;
    await refresh();
    return state.failed ? "Couldn't refresh. Try again in a minute." : "Up to date · " + state.okAt.toLocaleTimeString([], {hour: "numeric", minute: "2-digit"});
  };
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { checkVersion(); refresh(); } });
  checkVersion(); refresh();
})();
