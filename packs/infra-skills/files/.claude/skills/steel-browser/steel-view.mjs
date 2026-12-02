#!/usr/bin/env node
/**
 * steel-view.mjs — navigate a remote CDP browser to a URL, screenshot it
 * full-page, and print the title and rendered body text.
 *
 * Usage:
 *   CDP=ws://<BROWSER_HOST>:<PORT> node steel-view.mjs <url> [out.png]
 *
 * Env:
 *   CDP              CDP WebSocket endpoint (required; use ws://, not http://)
 *   WAIT             extra settle ms after network idle (default 2500)
 *   MAX_CHARS        max characters of page text to print (default 4000)
 *   PLAYWRIGHT_CORE  path to playwright-core/index.js (default: resolve by name)
 */
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
// playwright-core is CommonJS; a named ESM import of chromium fails.
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core')

const CDP = process.env.CDP
const WAIT = Number(process.env.WAIT || 2500)
const MAX_CHARS = Number(process.env.MAX_CHARS || 4000)
const URL = process.argv[2]
const OUT = process.argv[3] || 'screenshot.png'

if (!CDP || !URL) {
  console.error('usage: CDP=ws://<BROWSER_HOST>:<PORT> node steel-view.mjs <url> [out.png]')
  process.exit(2)
}

const browser = await chromium.connectOverCDP(CDP)
try {
  const ctx = browser.contexts()[0] || (await browser.newContext())
  const page = ctx.pages()[0] || (await ctx.newPage())
  await page.goto(URL, { waitUntil: 'networkidle', timeout: 45000 })
  await page.waitForTimeout(WAIT)
  await page.screenshot({ path: OUT, fullPage: true })
  const title = await page.title()
  const text = await page.evaluate((n) => document.body.innerText.slice(0, n), MAX_CHARS)
  console.log('URL:', URL)
  console.log('SCREENSHOT:', OUT)
  console.log('TITLE:', title)
  console.log('---PAGE TEXT---')
  console.log(text)
} finally {
  await browser.close()
}
