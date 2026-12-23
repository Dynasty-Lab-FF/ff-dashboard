"""
web_app.py - turns the dashboard into the phone app (the "site" folder).

Run it with:   python dashboard.py --web        (after reports.py)

It's the same page as dashboard.html, with four differences:
  - mobile.js and mobile.css rearrange it into five phone screens
  - managers are shown by team name, and Sleeper usernames and user IDs are removed
  - live.js is added, which gets live scores, lineups and rosters straight from your phone
  - a few small files are added so it can be put on a phone's home screen
"""

import json
import math
import re
import shutil
import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
SITE = HERE / "site"
APP_NAME = "Dynasty Dashboard"


# ---------------------------------------------------------------- names
def public_names(managers):
    """username -> the name shown in the public app"""
    names, used, former = {}, set(), 0
    for m in managers:
        user, team = m["manager"], (m.get("current_team_name") or "").strip()
        if m["status"] == "former":
            former += 1
            name = f"Former manager {former}"
        elif team and team.lower() != user.lower():
            name = team
        else:
            name = re.sub(r"\d+$", "", user) or "Team"   # no team name set: the username without its number
        base, n = name, 2
        while name in used:
            name, n = f"{base} {n}", n + 1
        used.add(name)
        names[user] = name
    return names


def prepare(data, reports):
    for need in ("managers", "records", "seasons", "rosters", "team_values"):
        if not data[need]:   # a download failed: stop here, so yesterday's app stays up
            raise SystemExit(f"Not building the app: no {need} data.")
    data["live"] = json.loads((reports / "live_setup.json").read_text(encoding="utf-8"))
    data["lineups"] = [r for r in data["lineups"] if r["manager"] == data["me"]]   # don't show rivals how to fix their lineups
    names = public_names(data["managers"])
    pattern = re.compile("|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)))
    swap = lambda s: pattern.sub(lambda m: names[m.group()], s)

    def clean(x):
        if isinstance(x, dict):
            return {swap(k): clean(v) for k, v in x.items() if not k.endswith("user_id")}
        if isinstance(x, list):
            return [clean(v) for v in x]
        return swap(x) if isinstance(x, str) else x

    data = clean(data)
    data["league"] = APP_NAME
    data["web"] = True
    data["version"] = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    left = [n for n in names if n not in names.values() and n in json.dumps(data, ensure_ascii=False)]
    if left:
        raise SystemExit(f"Not building the app: {len(left)} username(s) would still be visible.")
    return data


# ---------------------------------------------------------------- icons (drawn here, so there are no images to copy)
GOLD, NAVY = (255, 197, 61), (20, 31, 57)


def png(size, paint):
    """paint(x, y) gives a color or None (see-through) for a spot, where the middle is 0,0 and the edges are +-0.5."""
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            r, hits = [0, 0, 0], 0
            for dx, dy in ((.25, .25), (.75, .25), (.25, .75), (.75, .75)):   # 4 samples a pixel for smooth edges
                c = paint((x + dx) / size - .5, (y + dy) / size - .5)
                if c:
                    hits += 1
                    r = [p + q for p, q in zip(r, c)]
            row += bytes(p // max(1, hits) for p in r) + bytes([hits * 255 // 4])
        rows.append(bytes(row))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def football(u, v):
    """A gold football on navy, lighter in the middle. It stays inside the center circle that Android never crops."""
    a, b = (u + v) * .7071, abs(u - v) * .7071      # along the ball, and out from its middle line
    long, wide = .36, .21
    arc = (long ** 2 + wide ** 2) / (2 * wide)
    if a * a + (b + arc - wide) ** 2 <= arc * arc:
        a = abs(a)
        laces = b < .012 and a < .125 or b < .05 and min(abs(a - t) for t in (.034, .102)) < .0105
        if not (.215 < a < .25 or laces):
            return GOLD
    glow = max(0, 1 - math.hypot(u, v) / .62)
    return tuple(round(p + (q - p) * glow) for p, q in zip((14, 22, 42), (40, 62, 110)))


def rounded(u, v):
    """The same picture with rounded corners, for places that don't crop it."""
    x, y = max(0, abs(u) - .39), max(0, abs(v) - .39)
    return football(u, v) if math.hypot(x, y) <= .11 else None


def on_disc(shape):
    return lambda u, v: None if math.hypot(u, v) > .5 else GOLD if shape(u, v) else NAVY


def live_shape(u, v):
    d = math.hypot(u, v)
    return d < .07 or abs(u) > abs(v) and (.15 < d < .2 or .27 < d < .32)


def scout_shape(u, v):
    d, along, off = math.hypot(u + .05, v + .05), (u + v) * .7071, abs(u - v) * .7071
    return .13 < d < .185 or .11 < along < .31 and off < .032


def ask_shape(u, v):
    x, y = max(0, abs(u) - .17), max(0, abs(v + .04) - .1)
    bubble = math.hypot(x, y) < .08 or -.16 < u < -.02 and .1 < v < .27 and v - .1 < (u + .16) * -1.2 + .17
    return bubble and min(math.hypot(u - t, v + .04) for t in (-.11, 0, .11)) > .032


# press and hold the app's icon to jump to these; the "open-" part is handled at the end of mobile.js
SHORTCUTS = [("Live scores", "Live", "live", live_shape), ("Scouting reports", "Scouting", "trades-scouting", scout_shape), ("Ask AI", "Ask AI", "ask", ask_shape)]


# ---------------------------------------------------------------- the site folder
HEAD = """<meta name="robots" content="noindex, nofollow">
<meta name="referrer" content="no-referrer">
<link rel="manifest" href="manifest.webmanifest">
<link rel="apple-touch-icon" href="icon-180.png"><link rel="icon" href="icon-192.png">
<meta name="apple-mobile-web-app-title" content="Dynasty">
<meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-capable" content="yes">
<meta name="theme-color" content="#0b1220">
<script>window.startHash = location.hash.slice(1); window.startState = history.state;</script>
"""

SW = """// Keeps the last copy of the app so it still opens with no signal. Live scores are never stored.
const CACHE = "dynasty-app";
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.endsWith("version.json")) return;
  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    try {
      const fresh = await fetch(e.request, {cache: "no-cache", signal: AbortSignal.timeout(8000)});
      if (fresh.ok) cache.put(e.request, fresh.clone());
      return fresh;
    } catch (err) {
      const saved = await cache.match(e.request, {ignoreSearch: true});
      if (saved) return saved;
      throw err;
    }
  })());
});
"""


def write_site(html, data, payload):
    if SITE.exists():
        shutil.rmtree(SITE)   # only ever holds files this script makes
    SITE.mkdir()
    page = re.sub(r'<meta name="claude:search".*?>\n', "", html)
    page = page.replace("width=device-width, initial-scale=1", "width=device-width, initial-scale=1, viewport-fit=cover")
    page = page.replace("<style>", HEAD + "<style>", 1)
    page = page.replace("renderAll();\n</script></body>", 'renderAll();\n</script>\n<script src="ask.js"></script>\n<script src="mobile.js"></script>\n<script src="live.js"></script></body>')
    page = page.replace("</style></head>", '</style><link rel="stylesheet" href="mobile.css"></head>', 1)
    if not all(f in page for f in ("live.js", "ask.js", "mobile.js", "mobile.css", "manifest")):
        raise SystemExit("Not building the app: the page layout changed, so the phone files couldn't be added.")
    page = page.replace("__TITLE__", APP_NAME).replace("__DATA__", payload)
    (SITE / "index.html").write_text(page, encoding="utf-8")
    for f in ("live.js", "ask.js", "mobile.js", "mobile.css"):
        shutil.copy(HERE / f, SITE / f)
    (SITE / "sw.js").write_text(SW, encoding="utf-8")
    (SITE / "version.json").write_text(json.dumps({"version": data["version"]}), encoding="utf-8")
    (SITE / "manifest.webmanifest").write_text(json.dumps({
        "name": APP_NAME, "short_name": "Dynasty", "id": "./#week", "start_url": "./#team", "scope": "./", "display": "standalone",
        "background_color": "#0b1220", "theme_color": "#0b1220",
        "icons": [{"src": f"{f}-{s}.png", "sizes": f"{s}x{s}", "type": "image/png", "purpose": p} for f, p in (("icon", "any"), ("icon-full", "maskable")) for s in (192, 512)],
        "shortcuts": [{"name": name, "short_name": short, "url": f"./#open-{screen}", "icons": [{"src": f"go-{screen}.png", "sizes": "192x192", "type": "image/png"}]}
                      for name, short, screen, _ in SHORTCUTS]}), encoding="utf-8")
    for s in (192, 512):
        (SITE / f"icon-{s}.png").write_bytes(png(s, rounded))
        (SITE / f"icon-full-{s}.png").write_bytes(png(s, football))
    (SITE / "icon-180.png").write_bytes(png(180, football))
    for _, _, screen, shape in SHORTCUTS:
        (SITE / f"go-{screen}.png").write_bytes(png(192, on_disc(shape)))
    print("Phone app saved to the site folder.")
