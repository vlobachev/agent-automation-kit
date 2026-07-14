---
name: steel-browser
disable-model-invocation: true
description: >
  Drive the self-hosted Steel CDP browser on the home LAN to visually verify a
  rendered page (your app's dev/prod URL, or any URL) — navigate, full-page
  screenshot, and read document.body.innerText after client-side React renders.
  Invoke when you need to confirm what a real browser actually shows (e.g. a
  stat card value, a chart, a layout regression) rather than trusting raw HTML
  or API JSON. LAN-only: only works from the home network.
---

# Steel Browser (self-hosted CDP browser)

A self-hosted **Steel** headless-Chromium instance runs on a LAN host
(referred to below as `STEEL_HOST` — substitute your own IP or hostname) for
visual inspection and automation. Use it to *see* what a real browser renders —
client-side React, charts, computed values — which curl/fetch can't show.

## When to invoke

- Verify a UI change actually renders correctly on your app's dev/prod URL
  before/after a deploy (e.g. confirming a stat card stopped showing "—").
- Diagnose a "page looks wrong" report where the API JSON looks fine but the
  rendered output doesn't — the bug is in the frontend.
- Capture a screenshot for a PR/issue comment.

**Don't** reach for it for data you can get from an API (`curl /api/scan` is
faster and cheaper than booting a browser). It's for *rendered* output.

## Connection facts

| What | Value |
|------|-------|
| CDP endpoint (Playwright `connectOverCDP`) | `ws://STEEL_HOST:3000` |
| Health check | `http://STEEL_HOST:3000/v1/health` → `{"status":"ok"}` |
| Live view (real-time, no history) | `http://STEEL_HOST:5173` |
| Auth | none — LAN-only, no keys/tokens |

**Access is home-network-only.** A background/cron agent off the LAN cannot
reach a LAN-only host. Before relying on it, sanity-check the health endpoint;
if it's unreachable, fall back to `curl` + API JSON and say so.

## How to use

A ready-to-run driver lives next to this file:
[`steel-view.mjs`](./steel-view.mjs). It connects, navigates, screenshots
full-page, and prints the title + visible text.

```bash
# health check first (cheap, confirms you're on the LAN)
curl -s http://STEEL_HOST:3000/v1/health

# render a page → screenshot + text dump
node skills/steel-browser/steel-view.mjs https://dev.your-app.example.com/some/path /tmp/page.png
```

Then `Read` the screenshot PNG to view it, and read the printed `---PAGE TEXT---`
for the rendered text.

## Gotchas (learned the hard way)

1. **Use `ws://`, not `http://`.** Steel does not expose Chromium's
   `/json/version` endpoint, so `connectOverCDP('http://STEEL_HOST:3000')`
   fails with `Unexpected status 404 ... /json/version`. The `ws://` form skips
   that probe and connects directly.
2. **`playwright-core` is CommonJS.** A named ESM import
   (`import { chromium } from 'playwright-core'`) throws
   `Named export 'chromium' not found`. Default-import the package object and
   destructure:
   ```js
   import { createRequire } from 'node:module'
   const require = createRequire(import.meta.url)
   const { chromium } = require('.../playwright-core/index.js')
   ```
3. **No separate install needed.** `playwright-core` already ships in
   `app/frontend/node_modules`; the driver resolves it from there.
4. **Reuse the existing context/page.** Steel hands you a running browser —
   grab `browser.contexts()[0]` / `ctx.pages()[0]` rather than always opening
   new ones, to avoid piling up tabs.
5. **Wait for the SPA.** Use `waitUntil: 'networkidle'` plus a short settle
   (`WAIT` ms, default 2500) so React has finished rendering before the
   screenshot/innerText capture.

## Tuning via env

- `CDP` — override the endpoint (default `ws://STEEL_HOST:3000`).
- `WAIT` — extra settle ms after networkidle (default `2500`); bump for
  chart-heavy pages.
