#!/usr/bin/env node
// Payment gateway NFR-05: time from clicking Pay until the Razorpay checkout is usable.
//
// Harness mode (default, no login needed): a local page with the same flow as
// /payment — checkout.js already loaded, click Pay, server creates a Razorpay
// order, checkout opens — timed until a payment method is visible in the widget.
//
//   node scripts/perf/checkout_timing.mjs --runs 30
//
// App mode: the real /payment page, using a saved login (see docs/payment-gateway/README.md).
//
//   node scripts/perf/checkout_timing.mjs --url "http://localhost:3000/payment?booking_id=<id>" --storage auth.json
//
// Uses Razorpay TEST keys from backend/.env (refuses live keys) and creates ₹1 test orders.
import { createServer } from "node:http";
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
import os from "node:os";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const require = createRequire(join(ROOT, "frontend/package.json"));
const { chromium } = require("playwright");

const TARGET_MS = 2000;
const args = Object.fromEntries(
  process.argv.slice(2).reduce((acc, cur, i, all) => (cur.startsWith("--") ? [...acc, [cur.slice(2), all[i + 1]]] : acc), [])
);
const RUNS = Number(args.runs ?? 30);
const OUT = args.out ?? join(ROOT, "docs/payment-gateway/results");

function loadEnv(file) {
  const env = {};
  for (const line of readFileSync(file, "utf8").split("\n")) {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$/);
    if (m) env[m[1]] = m[2].replace(/^["']|["']$/g, "");
  }
  return env;
}

const pctl = (sorted, p) => sorted[Math.min(sorted.length - 1, Math.ceil((p / 100) * sorted.length) - 1)];

function harnessHtml(keyId) {
  return `<!doctype html><html><head><meta charset="utf-8"><title>Checkout timing</title>
<script src="https://checkout.razorpay.com/v1/checkout.js"></script></head>
<body><button id="pay">Pay ₹1.00</button><script>
document.getElementById("pay").onclick = async () => {
  const order = await (await fetch("/order", { method: "POST" })).json();
  new Razorpay({ key: ${JSON.stringify(keyId)}, amount: order.amount, currency: "INR", name: "TicketFlow",
    order_id: order.id, prefill: { contact: "+919000090000" }, retry: { enabled: false },
    handler() {}, modal: { ondismiss() {} } }).open();
};</script></body></html>`;
}

async function startHarness(keyId, keySecret) {
  const auth = "Basic " + Buffer.from(`${keyId}:${keySecret}`).toString("base64");
  const orderTimes = [];
  const server = createServer(async (req, res) => {
    if (req.method === "POST" && req.url === "/order") {
      const t0 = performance.now();
      const r = await fetch("https://api.razorpay.com/v1/orders", {
        method: "POST",
        headers: { Authorization: auth, "Content-Type": "application/json" },
        body: JSON.stringify({ amount: 100, currency: "INR", receipt: `perf_${Date.now()}` }),
      });
      orderTimes.push(performance.now() - t0);
      const body = await r.json();
      res.writeHead(r.ok ? 200 : 502, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ id: body.id, amount: body.amount }));
      return;
    }
    res.writeHead(200, { "Content-Type": "text/html" });
    res.end(harnessHtml(keyId));
  });
  await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
  return { server, url: `http://127.0.0.1:${server.address().port}/`, orderTimes };
}

async function measureOnce(browser, url, storage, payButton) {
  const context = await browser.newContext(storage ? { storageState: storage } : {});
  const page = await context.newPage();
  try {
    await page.goto(url, { waitUntil: "load" });
    await page.waitForFunction(() => typeof window.Razorpay === "function", null, { timeout: 30000 });
    const button = page.locator(payButton).first();
    await button.waitFor({ state: "visible", timeout: 30000 });
    await page.waitForFunction((sel) => !document.querySelector(sel)?.disabled, payButton.replace(/^css=/, ""), { timeout: 30000 }).catch(() => {});
    const t0 = performance.now();
    await button.click();
    const frame = page.frameLocator("iframe.razorpay-checkout-frame");
    // Usable = a payment method can be chosen in the widget.
    await frame.getByText(/UPI|Cards?|Netbanking|Wallet/i).first().waitFor({ state: "visible", timeout: 30000 });
    return performance.now() - t0;
  } finally {
    await context.close();
  }
}

async function main() {
  const env = loadEnv(join(ROOT, "backend/.env"));
  const keyId = env.RAZORPAY_KEY_ID ?? "";
  if (!keyId.startsWith("rzp_test_")) throw new Error("Refusing to run: RAZORPAY_KEY_ID is not a test-mode key.");

  const appMode = Boolean(args.url);
  const harness = appMode ? null : await startHarness(keyId, env.RAZORPAY_KEY_SECRET ?? "");
  const url = appMode ? args.url : harness.url;
  const payButton = appMode ? 'button:has-text("Pay ₹"), button:has-text("Try another payment method")' : "#pay";

  const browser = await chromium.launch({ channel: args.channel ?? "chrome", headless: args.headed === undefined });
  const samples = [];
  const errors = [];
  try {
    // One warm-up run (DNS, TLS) is reported separately, as a real visitor has usually loaded the page already.
    const warmup = await measureOnce(browser, url, args.storage, payButton).catch((e) => (errors.push(String(e)), null));
    for (let i = 0; i < RUNS; i++) {
      try {
        samples.push(await measureOnce(browser, url, args.storage, payButton));
        process.stdout.write(".");
      } catch (e) {
        errors.push(String(e).slice(0, 200));
        process.stdout.write("x");
      }
    }
    process.stdout.write("\n");
    const version = browser.version();
    const sorted = [...samples].sort((a, b) => a - b);
    const result = {
      requirement: "NFR-05",
      target_ms: TARGET_MS,
      measured_from: "click on Pay",
      measured_to: "a payment method is visible in the Razorpay checkout",
      mode: appMode ? "app" : "harness",
      environment: {
        date: new Date().toISOString(),
        machine: `${os.type()} ${os.release()} ${os.arch()}, ${os.cpus().length} CPU`,
        browser: `Chrome ${version} (headless: ${args.headed === undefined})`,
        network: "home broadband, no throttling (normal conditions)",
        gateway: "Razorpay test mode",
        fresh_browser_context_per_run: true,
      },
      sample_size: samples.length,
      failed_runs: errors.length,
      warmup_ms: warmup && Math.round(warmup),
      p50_ms: Math.round(pctl(sorted, 50)),
      p90_ms: Math.round(pctl(sorted, 90)),
      p95_ms: Math.round(pctl(sorted, 95)),
      max_ms: Math.round(sorted.at(-1)),
      mean_ms: Math.round(samples.reduce((a, b) => a + b, 0) / samples.length),
      within_target_pct: Math.round((samples.filter((s) => s <= TARGET_MS).length / samples.length) * 1000) / 10,
      order_create_p50_ms: harness?.orderTimes.length
        ? Math.round(pctl([...harness.orderTimes].sort((a, b) => a - b), 50)) : null,
      samples_ms: samples.map(Math.round),
      errors: errors.slice(0, 5),
    };
    result.verdict = result.p95_ms <= TARGET_MS ? "met (p95 within 2 s)" : "not met (p95 above 2 s)";
    mkdirSync(OUT, { recursive: true });
    const file = join(OUT, `nfr05_checkout_${result.mode}_${result.environment.date.slice(0, 10)}.json`);
    writeFileSync(file, JSON.stringify(result, null, 2) + "\n");
    const { samples_ms, ...summary } = result;
    console.log(JSON.stringify(summary, null, 2));
    console.log(`saved ${file}`);
  } finally {
    await browser.close();
    harness?.server.close();
  }
}

main().catch((e) => {
  console.error(e.message);
  process.exit(1);
});
