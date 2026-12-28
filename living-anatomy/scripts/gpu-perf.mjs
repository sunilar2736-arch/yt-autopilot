#!/usr/bin/env node
// Measure real-GPU frame rate of a running dev server in headless Chromium (not SwiftShader).
// SwiftShader numbers (shot.mjs) are 10-30x slower than real hardware and useless for perf decisions.
// Usage: node gpu-perf.mjs <url> ['<json params patch>' ...]
//   e.g. node gpu-perf.mjs http://localhost:5199/ '{}' '{"viewMode":"cutaway"}' '{"glassesOn":true}'
// Each patch is applied via window.__app.setParams, then fps is averaged over 3 s.
// Run it from the project directory (it resolves playwright from ./node_modules).
import { createRequire } from 'node:module';
const require = createRequire(process.cwd() + '/');
const { chromium } = require('playwright');

const [url = 'http://localhost:5173/', ...patches] = process.argv.slice(2);
const FLAGSETS = {
  vulkan: ['--use-angle=vulkan', '--enable-features=Vulkan', '--ignore-gpu-blocklist', '--enable-gpu'],
  egl: ['--use-gl=angle', '--use-angle=gl-egl', '--ignore-gpu-blocklist', '--enable-gpu'],
};
for (const [name, args] of Object.entries(FLAGSETS)) {
  const browser = await chromium.launch({ headless: true, args });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await page.goto(url);
    await page.waitForFunction(() => window.__app && window.__app.frames() > 10, null, { timeout: 60000 });
    const gl = await page.evaluate(() => {
      const c = document.createElement('canvas').getContext('webgl2');
      const e = c && c.getExtension('WEBGL_debug_renderer_info');
      return e ? c.getParameter(e.UNMASKED_RENDERER_WEBGL) : 'unknown';
    });
    const fps = () => page.evaluate(() => new Promise((r) => {
      let n = 0; const t0 = performance.now();
      const f = () => { n++; if (performance.now() - t0 < 3000) requestAnimationFrame(f); else r(+(n / 3).toFixed(1)); };
      requestAnimationFrame(f);
    }));
    const out = { renderer: gl, default: await fps() };
    for (const p of patches) {
      await page.evaluate((patch) => window.__app.setParams(JSON.parse(patch)), p);
      await page.waitForTimeout(2500);
      out[p] = await fps();
    }
    console.log(name, JSON.stringify(out));
    if (/swiftshader|llvmpipe/i.test(gl)) console.log(`  (${name} fell back to software rendering — number is not meaningful)`);
  } catch (e) {
    console.log(name, 'failed:', e.message);
  } finally {
    await browser.close();
  }
}
