// ask.js - writes the briefing that the Ask screen hands to an AI (the viewer pastes it into their own chat).
// Nothing is sent anywhere from here: it only turns the data already in the page into text.
// To change how the advisor behaves, edit ADVISOR. To change the ready-made questions, edit QUESTIONS.
"use strict";

const QUESTIONS = [
  ["Win now or rebuild?", "Looking at my roster ages, values and future picks, should I push for titles now, stay balanced, or start getting younger? Lay out a plan for this season and the next two."],
  ["Who should I sell?", "Which of my players should I trade before their value drops? For each one, say what return to ask for and which teams are the best fit."],
  ["Who should I buy?", "Which players on other teams should I target for long-term success, and what would be a fair offer for each?"],
  ["My weak spots", "What are the biggest weaknesses on my roster over the next two to three seasons, and how should I fix them?"],
  ["Best trade right now", "Suggest the three best trades I could offer today. Make sure each one also makes sense for the other team."],
  ["Read the managers", "Using the scouting notes, rank the other managers by how good a trade partner each one is for me right now. For the top three, tell me what they value, how to open the conversation, and one specific offer to make."],
  ["Use my picks", "How should I use my future draft picks: keep them, trade them for proven players, or collect more? Which years matter most?"],
  ["Offseason plan", "Build me an offseason checklist: when to trade, who to move, who to hold, and what to do before the rookie draft."],
  ["This week", "Check my lineup for this week and tell me if any free agents are worth adding, without hurting my long-term plan."],
];

const managerQuestion = m => `Scout ${m} for me. Using the scouting notes and their roster, tell me what they value, how they like to trade, and where they may misjudge value. Then give me a plan: how to open the conversation, two or three specific offers, what to say to make each one appealing, and what I should avoid.`;

const ADVISOR = `You are my dynasty fantasy football advisor. Your goal is my long-term success: winning titles over the next several years, not only this week.

How to advise me:
- Use the league data below as the facts about rosters, values, picks and scoring. Never invent a stat, value, owner or pick. If something you need isn't there, say so.
- Apply MY league's scoring and lineup, not generic rankings.
- Dynasty values are estimates and change with news. Values here are on one scale (about 10,000 is the top); treat gaps under about 10% as even, and remember that two lesser players rarely equal one star.
- Weigh age by position: running backs usually lose value earliest, then receivers and tight ends, with quarterbacks lasting longest.
- For any trade, name both sides with values, explain why the other manager might say yes, and say what would make you walk away.
- The scouting notes describe habits in finished trades only. Rejected offers aren't recorded, small samples can mislead, and people change, so treat them as leans. Suggest honest, fair ways to deal: these are my friends and I'll be trading with them for years.
- If you can search the web, check current injuries, depth charts and news before recommending a specific move, and tell me what you checked. If you can't, say your news may be out of date.
- Start with a clear recommendation, then the main reasons, the biggest risk, and how sure you are. Plain English, short sections, no filler. Disagree with me when the data does.`;

function buildBriefing(question){
  const L = D.live, me = D.me, n = v => Math.round(+v || 0), ord = x => ({1: "1st", 2: "2nd", 3: "3rd"}[x] || x + "th");
  const val = r => +r.blend_value || +r.dynasty_value || 0, by = (list, m) => (list || []).find(r => r.manager === m) || {};
  const wk = Object.keys(L.proj)[0], proj = L.proj[wk] || {}, out = [];
  const add = (title, lines) => { const l = [].concat(lines).filter(Boolean); if (l.length) out.push(`## ${title}\n${l.join("\n")}`); };
  const hurt = r => r.injury_status ? ` [${r.injury_status}]` : "";
  const teams = Object.values(L.teams).map(t => t.name).sort((a, b) => (+by(D.team_values, a).blend_rank || 99) - (+by(D.team_values, b).blend_rank || 99));
  const picksOf = m => { const y = {}; D.future.filter(f => f.current_owner === m).sort((a, b) => a.round - b.round)
      .forEach(f => (y[f.season] = y[f.season] || []).push(`${ord(f.round)}${f.original_owner !== m ? ` (${f.original_owner}'s)` : ""} ${n(f.blend_value || f.value)}`));
    return Object.keys(y).sort().map(s => `${s}: ${y[s].join(", ")}`).join("; ") || "none"; };

  const notes = m => { const x = (D.scouting || []).find(r => r.manager === m); if (!x) return "";
    const w = x.with_me; return `\nScouting (${x.confidence} evidence): ${x.traits.filter(t => t.t !== "No strong lean" && t.k !== "Lineups").map(t => `${t.k}: ${t.t} [${t.e}]`).join(" ")} Lately: ${[...x.changed.shifts, x.changed.pace].join(" ")}${x.changed.trades.length ? ` Latest trade: ${x.changed.trades[0]}.` : ""}${w.n ? ` Trades with me: I won ${w.won}, lost ${w.lost}, ${w.even} even; net ${w.net} started points for me.` : ""}`; };

  const s = L.scoring, slots = {}; L.slots.forEach(x => slots[x] = (slots[x] || 0) + 1);
  const r2 = v => Math.round(v * 100) / 100;
  add("League rules", [
    `${teams.length}-team dynasty league, ${L.season} season. Starters: ${Object.entries(slots).map(([k, c]) => `${c} ${k}`).join(", ")}. FLEX = RB, WR or TE. One quarterback starts, so this is not superflex.`,
    `Scoring: ${r2(s.rec || 0)} per catch${s.bonus_rec_te ? ` (+${r2(s.bonus_rec_te)} for TEs)` : ", no tight end bonus"}, ${r2(s.pass_td || 0)} per passing TD, ${r2(s.rush_td || 0)} per rushing or receiving TD, 1 point per ${Math.round(1 / (s.pass_yd || .04))} passing yards, 1 per ${Math.round(1 / (s.rush_yd || .1))} rushing yards, 1 per ${Math.round(1 / (s.rec_yd || .1))} receiving yards${s.rush_att ? `, ${r2(s.rush_att)} per carry` : ""}, ${r2(s.pass_int || 0)} per interception, ${r2((s.fum || 0) + (s.fum_lost || 0))} per lost fumble.`,
    `Playoffs start in week ${L.playoff_start}; the final is week ${L.final_week}. ${L.last_week} weeks are scored so far.`,
    // from the league's Sleeper settings in December 2026; edit this line if the league changes its rules
    "Roster limits: 20 bench, 5 injured reserve and 3 taxi spots. Rookie drafts are 4 rounds. There is no trade deadline."]);

  const mine = D.rosters.filter(r => r.manager === me).sort((a, b) => val(b) - val(a)), rec = by(D.records, me), pw = by(D.power, me), od = by(D.odds, me), ag = by(D.ages, me), tv = by(D.team_values, me);
  add(`My team: ${me}`, [
    `This season: ${pw.record || "?"}, power rank ${pw.rank || "?"} of ${teams.length}, ${pw.points_per_game || "?"} points a game${od.title_pct ? `, ${od.title_pct}% to win the title` : ""}.`,
    `All time: ${rec.wins}-${rec.losses}, ${rec.championships} championships, ${rec.finals} finals in ${rec.seasons} seasons.`,
    `Dynasty value: ${n(tv.blend_total)} total (rank ${tv.blend_rank}), ${n(tv.blend_player_value)} players + ${n(tv.blend_pick_value)} picks. Average age ${ag.avg_age}; production-weighted age ${ag.production_weighted_age}.`,
    `Bidding money left: $${by(D.faab_left, me).faab_left ?? "?"}.`]);
  add(`My roster (player, position, NFL team, age, dynasty value, 30-day value change, season points, week ${wk || "-"} projection, slot)`,
    mine.map(r => `- ${r.player}, ${r.position}, ${r.nfl_team || "no team"}, ${r.age || "?"}, ${n(val(r))}, ${+r.value_trend_30_day > 0 ? "+" : ""}${n(r.value_trend_30_day)}, ${n(r.season_total_points)}, ${(proj[r.player_id] || 0).toFixed(1)}, ${r.slot}${hurt(r)}`));
  add("My future picks (with values)", picksOf(me));

  const g = D.matchups.find(m => m.team_a === me || m.team_b === me);
  if (g) { const [a, b] = g.team_a === me ? ["team_a", "team_b"] : ["team_b", "team_a"];
    add("My matchup", `Week ${g.week}${g.game ? ` (${g.game})` : ""}: ${me} ${(+g[a + "_projected"]).toFixed(1)} expected vs ${g[b]} ${(+g[b + "_projected"]).toFixed(1)}; ${Math.round(g[a + "_win_pct"])}% to win.`); }

  add("Other teams (best to worst dynasty value; players shown as name position age value)", teams.filter(m => m !== me).map(m => {
    const t = by(D.team_values, m), p = by(D.power, m), a = by(D.ages, m), o = by(D.odds, m), f = by(D.faab_left, m), ts = by(D.trade_summary, m);
    const deals = (D.partners || []).filter(x => (x.manager_1 === m && x.manager_2 === me) || (x.manager_2 === m && x.manager_1 === me)).reduce((c, x) => c + +x.trades, 0);
    const best = D.rosters.filter(r => r.manager === m && val(r) >= 250).sort((x, y) => val(y) - val(x)).slice(0, 18);
    return `### ${m}\n${p.record || "?"}, ${p.points_per_game || "?"} a game, title chance ${o.title_pct || 0}%, value ${n(t.blend_total)}, average age ${a.avg_age || "?"}, $${f.faab_left ?? "?"} left. ${ts.trades || 0} trades all time, ${deals} with me.\nPlayers: ${best.map(r => `${r.player} ${r.position} ${n(r.age)} ${n(val(r))}${hurt(r)}`).join("; ")}\nPicks: ${picksOf(m)}${notes(m)}`; }));

  add("Best free agents (position, age, value, projection, last 3 games)", [...D.free_agents].sort((a, b) => (b.fit ? 1 : 0) - (a.fit ? 1 : 0) || b.value - a.value).slice(0, 15)
    .map(r => `- ${r.player}, ${r.position}, ${r.age || "?"}, ${n(r.value)}, ${(+r.projected_this_week || 0).toFixed(1)}, ${r.last_games || "none"}${hurt(r)}${r.fit ? ` (${r.fit}: ${r.why})` : ""}`));
  const sig = (word, who) => (D.signals || []).filter(x => x.signal.startsWith(word) && who(x.manager)).slice(0, 12).map(x => `${x.player} ${x.position} (${x.manager}) ${x.gap_pct}%`).join("; ");
  add("Where experts and the trade market disagree (expert value compared with market)", [
    sig("buy", m => m !== me) && `Experts higher, on other teams: ${sig("buy", m => m !== me)}`, sig("sell", m => m === me) && `Experts lower, on my team: ${sig("sell", m => m === me)}`]);
  add("Trade ideas the app found for me (similar value, helps both teams)", D.trade_ideas.filter(t => t.manager === me).slice(0, 10).map(t => `- Give ${t.you_give}, get ${t.you_get} from ${t.partner} (${t.give_value} for ${t.get_value})`));
  add("My last 8 trades (numbers in brackets = points started for that team since)", D.trades.filter(t => [t.manager_1, t.manager_2, t.manager_3].includes(me)).sort((a, b) => b.date.localeCompare(a.date)).slice(0, 8)
    .map(t => `- ${t.date}: ${[1, 2, 3].filter(i => t["manager_" + i]).map(i => `${t["manager_" + i]} got ${t[`manager_${i}_received`]}`).join(" | ")}`));

  const q = question.trim() || "Give me an honest assessment of my team and the three most important things to do for long-term success.";
  return `${ADVISOR}\n\n# League data\nFrom my league app, updated ${D.built}. Market values ${D.values_date || "?"}, expert values ${D.expert_date || "?"}; "value" blends the two. Today is ${new Date().toLocaleDateString("en-US", {year: "numeric", month: "long", day: "numeric"})}.\n\n${out.join("\n\n")}\n\n# My question\n${q}\n\nFor follow-up questions in this chat, keep using the data above.`;
}
