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


# ---------------------------------------------------------------- icon (drawn here, so there's no image to copy)
def icon_png(size):
    """A football on a blue background."""
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            r = [0, 0, 0]
            for dx, dy in ((.25, .25), (.75, .25), (.25, .75), (.75, .75)):   # 4 samples a pixel for smooth edges
                u, v = (x + dx) / size - .5, (y + dy) / size - .5
                a, b = (u - v) * .7071, (u + v) * .7071                       # tilt 45 degrees
                a, b = b, a
                c = (24, 88, 168)
                edge = .16 * (1 - (a / .34) ** 2) if abs(a) < .34 else -1
                if abs(b) < edge * 1.25:
                    c = (150, 78, 38)
                    if .20 < abs(a) < .235:
                        c = (255, 255, 255)
                    elif abs(b) < .011 and abs(a) < .12:
                        c = (255, 255, 255)
                    elif abs(b) < .045 and min(abs(a - t) for t in (-.09, -.03, .03, .09)) < .009:
                        c = (255, 255, 255)
                r = [p + q for p, q in zip(r, c)]
            row += bytes(p // 4 for p in r)
        rows.append(bytes(row))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- the site folder
HEAD = """<meta name="robots" content="noindex, nofollow">
<meta name="referrer" content="no-referrer">
<link rel="manifest" href="manifest.webmanifest">
<link rel="apple-touch-icon" href="icon-180.png"><link rel="icon" href="icon-192.png">
<meta name="apple-mobile-web-app-title" content="Dynasty">
<meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-capable" content="yes">
<meta name="theme-color" content="#f6f6f4" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#111111" media="(prefers-color-scheme: dark)">
<script>window.startHash = location.hash.slice(1);</script>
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
    page = page.replace("renderAll();\n</script></body>", 'renderAll();\n</script>\n<script src="mobile.js"></script>\n<script src="live.js"></script></body>')
    page = page.replace("</style></head>", '</style><link rel="stylesheet" href="mobile.css"></head>', 1)
    if not all(f in page for f in ("live.js", "mobile.js", "mobile.css", "manifest")):
        raise SystemExit("Not building the app: the page layout changed, so the phone files couldn't be added.")
    page = page.replace("__TITLE__", APP_NAME).replace("__DATA__", payload)
    (SITE / "index.html").write_text(page, encoding="utf-8")
    for f in ("live.js", "mobile.js", "mobile.css"):
        shutil.copy(HERE / f, SITE / f)
    (SITE / "sw.js").write_text(SW, encoding="utf-8")
    (SITE / "version.json").write_text(json.dumps({"version": data["version"]}), encoding="utf-8")
    (SITE / "manifest.webmanifest").write_text(json.dumps({
        "name": APP_NAME, "short_name": "Dynasty", "id": "./#week", "start_url": "./#live", "scope": "./", "display": "standalone",
        "background_color": "#111111", "theme_color": "#111111",
        "icons": [{"src": f"icon-{s}.png", "sizes": f"{s}x{s}", "type": "image/png"} for s in (192, 512)]}), encoding="utf-8")
    for s in (180, 192, 512):
        (SITE / f"icon-{s}.png").write_bytes(icon_png(s))
    print("Phone app saved to the site folder.")
