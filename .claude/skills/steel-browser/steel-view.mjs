#!/usr/bin/env node
/**
 * steel-view.mjs — drive the self-hosted Steel CDP browser on the LAN.
 *
 * Navigates to a URL, screenshots it full-page, and prints the page title +
 * document.body.innerText so an agent can *read* what a real browser rendered
 * (client-side React included) — not just curl raw HTML/JSON.
 *
 * Usage:
 *   node skills/steel-browser/steel-view.mjs <url> [outPng]
 *
 * Env:
 *   CDP   CDP WebSocket endpoint (default ws://STEEL_HOST:3000 — set to your LAN host)
 *   WAIT  extra settle ms after networkidle (default 2500)
 *
 * Notes:
 *   - Must use ws:// (NOT http://). Steel does not expose Chromium's
 *     /json/version, so connectOverCDP('http://...') 404s. The ws:// form
 *     skips that probe.
 *   - playwright-core is CommonJS: default-import the package object, then
 *     destructure { chromium } off it. A named ESM import throws
 *     "Named export 'chromium' not found".
 *   - Resolves playwright-core from the app frontend's node_modules so no
 *     extra install is needed.
 */
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
// repo root is two levels up from skills/steel-browser/
const repoRoot = path.resolve(__dirname, '..', '..')
const require = createRequire(import.meta.url)
const { chromium } = require(
  path.join(repoRoot, 'app/frontend/node_modules/playwright-core/index.js')
)

const CDP = process.env.CDP || 'ws://STEEL_HOST:3000'  // set STEEL_HOST to your LAN host, or override via $CDP
const WAIT = Number(process.env.WAIT || 2500)
const URL = process.argv[2] || 'https://dev.your-app.example.com/'
const OUT = process.argv[3] || path.join(repoRoot, 'steel-shot.png')

const browser = await chromium.connectOverCDP(CDP)
try {
  const ctx = browser.contexts()[0] || (await browser.newContext())
  const page = ctx.pages()[0] || (await ctx.newPage())
  await page.goto(URL, { waitUntil: 'networkidle', timeout: 45000 })
  await page.waitForTimeout(WAIT)
  await page.screenshot({ path: OUT, fullPage: true })
  const title = await page.title()
  const txt = await page.evaluate(() => document.body.innerText.slice(0, 4000))
  console.log('URL:', URL)
  console.log('SCREENSHOT:', OUT)
  console.log('TITLE:', title)
  console.log('---PAGE TEXT---')
  console.log(txt)
} finally {
  await browser.close()
}
