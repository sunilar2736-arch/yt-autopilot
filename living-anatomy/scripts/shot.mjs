#!/usr/bin/env node
// Headless screenshot / inspection tool for a living-anatomy app (copy to <project>/scripts/).
// Requires the app to expose window.__app = { params, state(), setParams(patch), trigger(action), frames(), ... }.
//
// Starts its own Vite dev server (random free port, hmr off) and a headless Chromium
// (Playwright) on the host GPU, opens the app, waits for window.__app, applies
// params/actions/evals/clicks, then saves PNG(s). Safe to run concurrently.
//
// WebGL in headless Chromium: the host GPU via ANGLE/Vulkan by default. SW=1 forces SwiftShader
// software rendering (slow, CPU-heavy; since Chrome ~136 it needs --enable-unsafe-swiftshader).
// --use-fake-device-for-media-stream --use-fake-ui-for-media-stream make getUserMedia return
// Chromium's synthetic test video instead of failing.
// The script prints "WebGL: <renderer>" on every run so you can see it is active.
//
// Run `node scripts/shot.mjs --help` for usage.
import { parseArgs } from 'node:util';
import { mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import net from 'node:net';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');

const HELP = `Usage: node scripts/shot.mjs [options]

Renders the app headless and saves screenshots. Prints console errors/warnings and page
errors. Exits 1 if the page throws (pageerror) or window.__app never appears.

Options:
  --out <file.png>       Output path (default .shots/shot.png; dirs are created).
  --size <WxH>           Viewport size (default 1440x900).
  --mobile               390x844 touch viewport (overrides --size).
  --dpr <n>              Device pixel ratio (default 1).
  --warmup <ms>          Wait after the app is running, BEFORE --set/--click/--eval/--action (default 300).
  --wait <ms>            Wait after --set/--click/--eval/--action, before the first shot (default 2500).
  --set '<json>'         Params patch applied via __app.setParams (repeatable, applied in order).
  --click <selector>     CSS selector to click (repeatable).
  --eval '<js>'          JS expression/statements run in the page (repeatable); result is printed.
                         Runs as an async function body if it contains "return", else as an expression.
  --action <name>        Action via __app.trigger(name) — the app's SimAction union (repeatable).
  --frames <N>           Take N sequential screenshots, suffixed -0, -1, ... (default 1).
  --interval <ms>        Delay between --frames screenshots (default 500).
  --clip <x,y,w,h>       Screenshot only this CSS-pixel rectangle.
  --state                Print JSON of __app.state() (after --wait, before the shot).
  --params               Print JSON of __app.params (after --wait).
  --verbose              Also print console log/info/debug messages.
  --timeout <ms>         Max time to wait for window.__app, and per screenshot (default 60000).
  --fresh-deps           Use a private, empty Vite dep cache (slower; isolates from other runs).
  --help                 Show this help.

Order: load -> wait for __app + a few frames -> warmup -> set -> click -> eval -> action
       -> wait -> state/params -> screenshot(s).

Examples:
  node scripts/shot.mjs --out .shots/me/default.png
  node scripts/shot.mjs --set '{"viewMode":"cutaway"}' --wait 3000 --out .shots/me/cut.png
  node scripts/shot.mjs --set '{"logLux":-3}' --wait 4000 --state --out .shots/me/dark.png   (eye example)
  node scripts/shot.mjs --action flash --wait 60 --frames 6 --interval 80 --out .shots/me/flash.png
  node scripts/shot.mjs --clip 280,48,820,852 --out .shots/me/viewport.png
  node scripts/shot.mjs --eval "__app.stage.camera.position.z = 50" --out .shots/me/close.png
  (If the Stage rewrites the camera every frame, give it a freezeCamera flag for this.)
`;

let args;
try {
  args = parseArgs({
    options: {
      out: { type: 'string', default: '.shots/shot.png' },
      size: { type: 'string', default: '1440x900' },
      mobile: { type: 'boolean', default: false },
      dpr: { type: 'string', default: '1' },
      warmup: { type: 'string', default: '300' },
      wait: { type: 'string', default: '2500' },
      set: { type: 'string', multiple: true, default: [] },
      click: { type: 'string', multiple: true, default: [] },
      eval: { type: 'string', multiple: true, default: [] },
      action: { type: 'string', multiple: true, default: [] },
      frames: { type: 'string', default: '1' },
      interval: { type: 'string', default: '500' },
      clip: { type: 'string' },
      state: { type: 'boolean', default: false },
      params: { type: 'boolean', default: false },
      verbose: { type: 'boolean', default: false },
      timeout: { type: 'string', default: '60000' },
      'fresh-deps': { type: 'boolean', default: false },
      help: { type: 'boolean', short: 'h', default: false },
    },
    allowPositionals: false,
  }).values;
} catch (e) {
  console.error(String(e.message ?? e));
  console.error('Run with --help for usage.');
  process.exit(2);
}

if (args.help) {
  process.stdout.write(HELP);
  process.exit(0);
}

function num(name, v) {
  const n = Number(v);
  if (!Number.isFinite(n)) {
    console.error(`--${name}: not a number: ${v}`);
    process.exit(2);
  }
  return n;
}

let width = 1440;
let height = 900;
if (args.mobile) {
  width = 390;
  height = 844;
} else {
  const m = /^(\d+)x(\d+)$/.exec(args.size);
  if (!m) {
    console.error(`--size must look like 1440x900, got ${args.size}`);
    process.exit(2);
  }
  width = Number(m[1]);
  height = Number(m[2]);
}
const dpr = num('dpr', args.dpr);
const warmup = num('warmup', args.warmup);
const wait = num('wait', args.wait);
const frameCount = Math.max(1, Math.floor(num('frames', args.frames)));
const interval = num('interval', args.interval);
const timeout = num('timeout', args.timeout);
let clip;
if (args.clip) {
  const p = args.clip.split(',').map(Number);
  if (p.length !== 4 || p.some((x) => !Number.isFinite(x))) {
    console.error(`--clip must be x,y,w,h, got ${args.clip}`);
    process.exit(2);
  }
  clip = { x: p[0], y: p[1], width: p[2], height: p[3] };
}
const patches = [];
for (const s of args.set) {
  try {
    patches.push(JSON.parse(s));
  } catch (e) {
    console.error(`--set is not valid JSON: ${s}\n  ${e.message}`);
    process.exit(2);
  }
}
const outPath = resolve(ROOT, args.out);

function freePort() {
  return new Promise((res, rej) => {
    const srv = net.createServer();
    srv.unref();
    srv.on('error', rej);
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address();
      srv.close(() => res(port));
    });
  });
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function framePath(i) {
  if (frameCount === 1) return outPath;
  return outPath.replace(/(\.png)?$/i, `-${i}.png`);
}

let server = null;
let browser = null;
let exitCode = 0;
let closing = false;

async function cleanup() {
  if (closing) return;
  closing = true;
  try {
    if (browser) await browser.close();
  } catch {
    /* ignore */
  }
  try {
    if (server) await server.close();
  } catch {
    /* ignore */
  }
  if (args['fresh-deps'] && process.env.SHOT_CACHE_DIR) {
    try {
      const { rmSync } = await import('node:fs');
      rmSync(process.env.SHOT_CACHE_DIR, { recursive: true, force: true });
    } catch {
      /* ignore */
    }
  }
}

for (const sig of ['SIGINT', 'SIGTERM']) {
  process.on(sig, () => {
    cleanup().finally(() => process.exit(130));
  });
}

const pageErrors = [];
let needsReload = false;

async function main() {
  if (args['fresh-deps']) {
    const { mkdtempSync } = await import('node:fs');
    const { tmpdir } = await import('node:os');
    process.env.SHOT_CACHE_DIR = mkdtempSync(resolve(tmpdir(), 'anatomy-shot-vite-'));
    console.log(`[shot] fresh dep cache: ${process.env.SHOT_CACHE_DIR}`);
  }
  const { createServer } = await import('vite');
  const { chromium } = await import('playwright');

  const port = await freePort();
  server = await createServer({
    root: ROOT,
    configFile: resolve(ROOT, 'vite.config.ts'),
    logLevel: 'error',
    clearScreen: false,
    server: { port, strictPort: false, host: '127.0.0.1', hmr: false, open: false },
  });
  await server.listen();
  const url = server.resolvedUrls?.local?.[0] ?? `http://127.0.0.1:${port}/`;
  console.log(`[shot] vite: ${url}`);

  browser = await chromium.launch({
    headless: true,
    args: [
      ...(process.env.SW === '1'
        ? ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader']
        : ['--use-angle=vulkan', '--enable-features=Vulkan', '--enable-gpu']),
      '--ignore-gpu-blocklist',
      '--enable-webgl',
      '--use-fake-device-for-media-stream',
      '--use-fake-ui-for-media-stream',
      '--autoplay-policy=no-user-gesture-required',
    ],
  });
  const context = await browser.newContext({
    viewport: { width, height },
    deviceScaleFactor: dpr,
    isMobile: args.mobile,
    hasTouch: args.mobile,
    permissions: ['camera'],
  });
  const page = await context.newPage();

  page.on('console', (msg) => {
    const type = msg.type();
    const text = msg.text();
    if (/Outdated Optimize Dep|504 \(Outdated/.test(text)) needsReload = true;
    if (type === 'error' || type === 'warning' || args.verbose) {
      const loc = msg.location();
      const where = loc && loc.url ? ` (${loc.url.replace(url, '/')}:${loc.lineNumber})` : '';
      console.log(`[console.${type}] ${text}${where}`);
    }
  });
  page.on('pageerror', (err) => {
    pageErrors.push(err);
    console.log(`[pageerror] ${err.stack || err.message}`);
  });
  page.on('response', (res) => {
    if (res.status() === 504) needsReload = true;
    if (res.status() >= 400 && res.status() !== 504) console.log(`[http ${res.status()}] ${res.url().replace(url, '/')}`);
  });
  page.on('requestfailed', (req) => {
    const f = req.failure();
    console.log(`[requestfailed] ${req.url().replace(url, '/')} ${f ? f.errorText : ''}`);
  });

  const t0 = Date.now();
  const waitForApp = (ms) =>
    page.waitForFunction(() => window.__app && typeof window.__app.frames === 'function' && window.__app.frames() > 3, null, {
      timeout: ms,
      polling: 100,
    });

  await page.goto(url, { waitUntil: 'load', timeout });
  try {
    // Dep optimisation on a cold server can invalidate modules mid-load (504); reload once.
    await waitForApp(needsReload ? 1000 : Math.min(timeout, 20000));
  } catch {
    if (needsReload || pageErrors.length === 0) {
      console.log(`[shot] app not ready after ${Date.now() - t0} ms${needsReload ? ' (outdated deps)' : ''}; reloading once`);
      needsReload = false;
      pageErrors.length = 0;
      await page.reload({ waitUntil: 'load', timeout });
      await waitForApp(timeout);
    } else {
      throw new Error('window.__app never appeared (page threw during load)');
    }
  }
  console.log(`[shot] app running after ${Date.now() - t0} ms`);

  const gl = await page.evaluate(() => {
    const c = document.createElement('canvas');
    const g = c.getContext('webgl2') || c.getContext('webgl');
    if (!g) return 'NONE (WebGL unavailable!)';
    const ext = g.getExtension('WEBGL_debug_renderer_info');
    const r = ext ? g.getParameter(ext.UNMASKED_RENDERER_WEBGL) : g.getParameter(g.RENDERER);
    return `${g instanceof WebGL2RenderingContext ? 'webgl2' : 'webgl1'} ${r}`;
  });
  console.log(`[shot] WebGL: ${gl}`);

  if (warmup > 0) await sleep(warmup);

  for (const p of patches) {
    await page.evaluate((patch) => window.__app.setParams(patch), p);
    console.log(`[shot] set ${JSON.stringify(p)}`);
  }
  for (const sel of args.click) {
    await page.click(sel, { timeout: 5000 });
    console.log(`[shot] clicked ${sel}`);
  }
  for (const code of args.eval) {
    const result = await page.evaluate(async (src) => {
      const body = /\breturn\b/.test(src) ? src : `return (${src});`;
      let v;
      try {
        v = await new Function(`return (async () => { ${body} })();`)();
      } catch (e) {
        // Statements (e.g. "a = 1; b = 2") that aren't a valid expression.
        if (e instanceof SyntaxError) v = await new Function(`return (async () => { ${src} })();`)();
        else throw e;
      }
      try {
        return JSON.stringify(v);
      } catch {
        return String(v);
      }
    }, code);
    console.log(`[shot] eval ${code} => ${result}`);
  }
  for (const a of args.action) {
    await page.evaluate((name) => window.__app.trigger(name), a);
    console.log(`[shot] action ${a}`);
  }

  if (wait > 0) await sleep(wait);

  if (args.state) {
    const s = await page.evaluate(() =>
      JSON.stringify(window.__app.state(), (_k, v) => (v === Infinity ? 'Infinity' : v), 2),
    );
    console.log(`[shot] state:\n${s}`);
  }
  if (args.params) {
    const p = await page.evaluate(() => JSON.stringify(window.__app.params, null, 2));
    console.log(`[shot] params:\n${p}`);
  }

  mkdirSync(dirname(outPath), { recursive: true });
  for (let i = 0; i < frameCount; i++) {
    if (i > 0 && interval > 0) await sleep(interval);
    const file = framePath(i);
    // Slow software GL can take longer than Playwright's default 30 s per screenshot.
    await page.screenshot({ path: file, clip, timeout: Math.max(30000, timeout) });
    console.log(`[shot] saved ${file}`);
  }

  if (pageErrors.length) {
    console.log(`[shot] ${pageErrors.length} page error(s) — exiting 1`);
    exitCode = 1;
  }
}

try {
  await main();
} catch (err) {
  console.error(`[shot] FAILED: ${err && err.stack ? err.stack : err}`);
  exitCode = 1;
  // Try to save a picture of the broken state.
  try {
    const pages = browser ? browser.contexts().flatMap((c) => c.pages()) : [];
    if (pages[0]) {
      mkdirSync(dirname(outPath), { recursive: true });
      const failPath = outPath.replace(/(\.png)?$/i, '-FAILED.png');
      await pages[0].screenshot({ path: failPath });
      console.error(`[shot] saved failure screenshot ${failPath}`);
    }
  } catch {
    /* ignore */
  }
} finally {
  await cleanup();
}
process.exit(exitCode);
