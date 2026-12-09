// Detyra 19: cross-browser QA for Barkea Resort.
// Usage: cd qa && npm install && node cross_browser_test.mjs [baseUrl]
import { chromium, firefox, webkit } from 'playwright';
import fs from 'node:fs';

const BASE = process.argv[2] || 'http://127.0.0.1:8001';
const BROWSERS = [
  ['Chrome / Edge (Chromium)', chromium],
  ['Firefox', firefox],
  ['Safari (WebKit)', webkit],
];
const VIEWPORTS = [
  ['Mobile 375x812', { width: 375, height: 812 }, true],
  ['Tablet 768x1024', { width: 768, height: 1024 }, true],
  ['Laptop 1366x768', { width: 1366, height: 768 }, false],
  ['Desktop 1920x1080', { width: 1920, height: 1080 }, false],
];
const PAGES = ['/', '/about/', '/villas/', '/villas/vile-lunder/', '/villas/okazion-tirane/',
  '/gallery/', '/location/', '/contact/', '/villas/?q=tirane&bedrooms=5', '/preview-errors/404/'];

const results = [];      // every check
const issues = [];       // failures only
const checkedLinks = new Map();

function record(browser, viewport, page, check, ok, detail = '') {
  const row = { browser, viewport, page, check, ok, detail };
  results.push(row);
  if (!ok) issues.push(row);
}

async function scrollThrough(page) {
  await page.evaluate(async () => {
    for (let y = 0; y < document.body.scrollHeight; y += 500) {
      window.scrollTo(0, y);
      await new Promise((r) => setTimeout(r, 60));
    }
    window.scrollTo(0, 0);
  });
  await page.waitForLoadState('networkidle').catch(() => {});
}

async function checkPage(ctx, bName, vName, path) {
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push('JS: ' + e.message));
  page.on('console', (m) => {
    if (m.type() === 'error' && !/status of (403|404|500)/.test(m.text())) errors.push('console: ' + m.text());
  });
  page.on('requestfailed', (r) => {
    if (!r.url().includes('google.com')) errors.push('request failed: ' + r.url());
  });
  const response = await page.goto(BASE + path, { waitUntil: 'load' });
  const expected = path.includes('preview-errors/404') ? 404 : 200;
  record(bName, vName, path, 'HTTP status', response.status() === expected, `got ${response.status()}`);

  await scrollThrough(page);

  const broken = await page.evaluate(() => Array.from(document.images)
    .filter((img) => img.complete && img.naturalWidth === 0 && img.getAttribute('src'))
    .map((img) => img.currentSrc || img.src));
  record(bName, vName, path, 'Images load', broken.length === 0, broken.join(', '));

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  record(bName, vName, path, 'No horizontal scroll', overflow <= 1, `overflow ${overflow}px`);

  // Elements that stick out of the screen (often the cause of horizontal scroll on phones)
  const wide = await page.evaluate(() => Array.from(document.querySelectorAll('main *'))
    .filter((el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.right > window.innerWidth + 1 && getComputedStyle(el).position !== 'fixed'; })
    .filter((el) => !el.closest('.offcanvas, dialog, .overflow-hidden, .ratio, .visually-hidden'))
    .slice(0, 3).map((el) => `${el.tagName.toLowerCase()}.${[...el.classList].join('.')}`));
  record(bName, vName, path, 'Content fits screen', wide.length === 0, wide.join(', '));

  const smallText = await page.evaluate(() => Array.from(document.querySelectorAll('main p, main a, main li, main label, main span'))
    .filter((el) => el.offsetParent && el.textContent.trim() && parseFloat(getComputedStyle(el).fontSize) < 11)
    .slice(0, 3).map((el) => el.textContent.trim().slice(0, 30)));
  record(bName, vName, path, 'Readable text (>=11px)', smallText.length === 0, smallText.join(' | '));

  const altMissing = await page.evaluate(() => Array.from(document.images).filter((i) => !i.hasAttribute('alt')).length);
  record(bName, vName, path, 'Images have alt text', altMissing === 0, `${altMissing} without alt`);

  // Internal links (checked once per URL)
  const links = await page.evaluate(() => Array.from(document.querySelectorAll('a[href]'))
    .map((a) => a.href).filter((h) => h.startsWith(location.origin)));
  const brokenLinks = [];
  for (const link of new Set(links)) {
    const clean = link.split('#')[0];
    if (clean === BASE + path) continue; // lidhje brenda së njëjtës faqe (p.sh. "Skip to main content")
    if (!checkedLinks.has(clean)) {
      const r = await ctx.request.get(clean, { maxRedirects: 5 }).catch(() => null);
      checkedLinks.set(clean, r ? r.status() : 0);
    }
    const status = checkedLinks.get(clean);
    if (status >= 400 || status === 0) brokenLinks.push(`${clean} -> ${status}`);
  }
  record(bName, vName, path, 'Internal links work', brokenLinks.length === 0, brokenLinks.join(', '));
  record(bName, vName, path, 'No JS / console errors', errors.length === 0, errors.slice(0, 3).join(' | '));
  await page.close();
}

async function interactions(ctx, bName, vName, isMobile) {
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const step = async (name, fn) => {
    try { await fn(); record(bName, vName, 'interaction', name, true); }
    catch (e) { record(bName, vName, 'interaction', name, false, e.message.split('\n')[0].slice(0, 200)); }
  };

  if (isMobile) {
    await step('Mobile menu opens and navigates', async () => {
      await page.goto(BASE + '/');
      await page.click('.navbar-toggler');
      await page.waitForSelector('#mainNavbar.show', { timeout: 3000 });
      await Promise.all([page.waitForURL('**/villas/'), page.click('#mainNavbar a.nav-link[href="/villas/"]')]);
    });
  } else {
    await step('Desktop navigation links', async () => {
      await page.goto(BASE + '/');
      await Promise.all([page.waitForURL('**/gallery/'), page.click('header a.nav-link[href="/gallery/"]')]);
    });
  }

  await step('Villa search (text + Enter)', async () => {
    await page.goto(BASE + '/villas/');
    await page.fill('#id_q', 'tirane');
    await Promise.all([page.waitForURL(/q=tirane/), page.press('#id_q', 'Enter')]);
    const count = await page.locator('[data-villa]').count();
    if (count !== 2) throw new Error(`expected 2 villas, got ${count}`);
  });

  await step('Villa filter dropdown applies automatically', async () => {
    await page.goto(BASE + '/villas/');
    await Promise.all([page.waitForURL(/bedrooms=5/), page.selectOption('#id_bedrooms', '5')]);
    const count = await page.locator('[data-villa]').count();
    if (count !== 2) throw new Error(`expected 2 villas, got ${count}`);
    if (page.url().includes('q=&')) throw new Error('empty parameters left in URL');
  });

  await step('Filter validation message (min > max)', async () => {
    await page.goto(BASE + '/villas/?min_area=300&max_area=200');
    await page.waitForSelector('#id_max_area.is-invalid');
  });

  await step('Reset filters', async () => {
    await page.goto(BASE + '/villas/?q=tirane');
    await Promise.all([page.waitForURL(/\/villas\/(#.*)?$/), page.click('#villa-filter a:has-text("Reset")')]);
  });

  await step('Floor plan tabs switch', async () => {
    await page.goto(BASE + '/villas/vile-lunder/');
    await page.click('#first-tab');
    await page.waitForSelector('#first-pane.active.show', { timeout: 3000 });
  });

  await step('Request Information preselects villa', async () => {
    await page.goto(BASE + '/villas/vile-lunder/');
    await Promise.all([page.waitForURL(/contact\/\?villa=vile-lunder/), page.click('a:has-text("Request Information") >> nth=0')]);
    const value = await page.inputValue('#id_villa');
    if (value !== 'vile-lunder') throw new Error(`villa not preselected (${value})`);
  });

  await step('Gallery category filter', async () => {
    await page.goto(BASE + '/gallery/');
    await page.click('#gallery-filters [data-filter="interior"]');
    const visible = await page.$$eval('[data-gallery-item]', (els) => els.filter((e) => !e.hidden).map((e) => e.dataset.category));
    if (!visible.length || visible.some((c) => c !== 'interior')) throw new Error(`visible: ${visible.join(',')}`);
  });

  await step('Gallery lightbox open / next / Escape', async () => {
    await page.goto(BASE + '/gallery/');
    await page.click('[data-gallery-open] >> nth=0');
    await page.waitForSelector('#gallery-lightbox[open]', { timeout: 3000 });
    const first = await page.getAttribute('#lightbox-image', 'src');
    await page.click('[data-lightbox-next]');
    const second = await page.getAttribute('#lightbox-image', 'src');
    if (first === second) throw new Error('next did not change photo');
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => !document.getElementById('gallery-lightbox').open, null, { timeout: 3000 });
  });

  await step('Contact form: client-side validation blocks empty submit', async () => {
    await page.goto(BASE + '/contact/');
    await page.click('#contact-form button[type="submit"]');
    await page.waitForSelector('#id_fullname.is-invalid', { timeout: 3000 });
    if (!page.url().endsWith('/contact/')) throw new Error('form was submitted');
  });

  await step('Contact form: invalid phone and short message', async () => {
    await page.goto(BASE + '/contact/');
    await page.fill('#id_fullname', 'Test User');
    await page.fill('#id_email', 'test@example.com');
    await page.fill('#id_phone', 'abc');
    await page.fill('#id_message', 'short');
    await page.click('#contact-form button[type="submit"]');
    await page.waitForSelector('#id_phone.is-invalid', { timeout: 3000 });
    await page.waitForSelector('#id_message.is-invalid', { timeout: 3000 });
  });

  await step('Contact form: valid submission shows success', async () => {
    await page.goto(BASE + '/contact/');
    await page.fill('#id_fullname', `QA ${bName.split(' ')[0]}`);
    await page.fill('#id_email', 'qa@example.com');
    await page.fill('#id_phone', '+355 69 123 4567');
    await page.fill('#id_message', `Automated cross-browser test (${vName}).`);
    await Promise.all([page.waitForNavigation(), page.click('#contact-form button[type="submit"]')]);
    await page.waitForSelector('.site-toast-success', { timeout: 3000 });
  });

  await step('404 page has working Back to Home', async () => {
    await page.goto(BASE + '/preview-errors/404/');
    await Promise.all([page.waitForURL(BASE + '/'), page.click('a:has-text("Back to Home")')]);
  });

  record(bName, vName, 'interaction', 'No JS errors during interactions', errors.length === 0, errors.slice(0, 3).join(' | '));
  await page.close();
}

const shotsDir = process.env.SHOTS_DIR;
for (const [bName, type] of BROWSERS) {
  const browser = await type.launch();
  for (const [vName, viewport, isMobile] of VIEWPORTS) {
    const ctx = await browser.newContext({ viewport, hasTouch: isMobile && type !== firefox, isMobile: isMobile && type === chromium });
    for (const path of PAGES) await checkPage(ctx, bName, vName, path);
    await interactions(ctx, bName, vName, isMobile);
    if (shotsDir) {
      const page = await ctx.newPage();
      await page.goto(BASE + '/villas/');
      await page.screenshot({ path: `${shotsDir}/${bName.split(' ')[0]}-${vName.split(' ')[0]}.png` });
      await page.close();
    }
    await ctx.close();
  }
  await browser.close();
}

fs.writeFileSync(new URL('./results.json', import.meta.url), JSON.stringify({ results, issues }, null, 2));
const passed = results.filter((r) => r.ok).length;
console.log(`${passed}/${results.length} checks passed, ${issues.length} failed`);
const grouped = {};
for (const i of issues) {
  const key = `${i.check} | ${i.page} | ${i.detail.slice(0, 160)}`;
  (grouped[key] ||= []).push(`${i.browser.split(' ')[0]}/${i.viewport.split(' ')[0]}`);
}
for (const [k, where] of Object.entries(grouped)) console.log(`- ${k}\n    in: ${where.join(', ')}`);
