---
name: steel-browser
description: >
  Drive a self-hosted headless browser over the Chrome DevTools Protocol (CDP)
  to navigate to a URL, take a full-page screenshot, and read the rendered
  text. Use when a plain HTTP fetch fails (403, empty body, JS-rendered page)
  or when you must verify what a real browser shows, not raw HTML or API JSON.
---

# Headless CDP Browser

Works with any CDP-compatible remote browser (for example a self-hosted Steel, Browserless or a local Chromium with remote debugging).

## Setup

- Endpoint: `CDP=ws://<BROWSER_HOST>:<PORT>` (use `ws://`; some servers do not expose the `/json/version` probe that an `http://` URL triggers).
- Client library: `playwright-core` installed somewhere Node can resolve it, or set `PLAYWRIGHT_CORE` to its `index.js` path.
- The browser host must be reachable from where you run the script, and the target page reachable from the browser host. Pages on private networks are visible only if the browser runs on that network.

## Helper script

`steel-view.mjs` sits next to this file.

```
CDP=ws://<BROWSER_HOST>:<PORT> node steel-view.mjs <url> [out.png]
```

Environment:
- `CDP` — endpoint (required unless the default is right for you).
- `WAIT` — extra settle milliseconds after network idle (default 2500).
- `PLAYWRIGHT_CORE` — path to `playwright-core/index.js` if it is not resolvable by name.
- `MAX_CHARS` — cap on printed page text (default 4000).

Output: URL, screenshot path, page title, then the rendered `document.body.innerText`.

## When to use it

1. **Fetch fallback.** A normal fetch returns 403, a captcha, an empty shell or "enable JavaScript". Render it in the browser and read the text.
2. **Visual verification.** Confirm a deployed page shows the intended value, chart or layout after client-side rendering.
3. **Search-quota fallback.** Read vendor docs or pricing pages directly when a search tool is rate-limited.

## Reading results

- Prefer the printed text for facts; use the screenshot to check layout and visibility.
- If the text is empty or a spinner, raise `WAIT` or wait for a specific selector in a custom script.
- Content behind login needs a session; do not paste credentials into scripts or logs.

## Pitfalls

- `playwright-core` is CommonJS: from ESM use a default import or `createRequire`, not a named `{ chromium }` import.
- Reuse the first browser context and page where possible; creating many contexts exhausts a small browser host.
- Always close the browser connection in a `finally` block.
- Respect site terms and robots rules; this tool does not make scraping permitted.
