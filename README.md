# Dynasty dashboard

A phone-friendly dashboard for a fantasy football league. Not affiliated with Sleeper, ESPN, FantasyCalc or FantasyPros.

## How it works
- `.github/workflows/update.yml` runs every morning. It downloads the league's data, builds the page and puts it online.
- `live.js` runs on the phone. It gets live scores, lineups and rosters directly while the app is open.

## Files
| File | What it does |
|---|---|
| `sleeper_sync.py` | Downloads the league from Sleeper |
| `outside_sources.py` | Downloads player values, projections and weekly stats |
| `reports.py` | Works out standings, odds, records, free agents and so on |
| `dashboard.py` | Builds the page |
| `web_app.py` | Turns the page into the phone app and swaps usernames for team names |
| `mobile.js`, `mobile.css` | The phone layout |
| `live.js` | Live scores |
| `scouting.py` | Works out how each manager trades, with the evidence |
| `ask.js` | Writes the briefing you can paste into an AI chat |
| `history/` | Each day's player values, for the value-over-time chart |

## Settings
Two repository secrets are needed: `SLEEPER_USER_ID` and `SLEEPER_LEAGUE_NAME`.
