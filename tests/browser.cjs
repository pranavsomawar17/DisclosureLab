// Browser regression tests. Start a dedicated Python service with disposable storage.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const path = require('node:path');
const os = require('node:os');

async function main() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'disclosurelab-'));
  const service = spawn(process.env.PYTHON || 'python3',
    ['lab.py', 'serve', '--port', '0', '--database', path.join(dir, 'test.sqlite3')],
    {cwd: path.resolve(__dirname, '..'), stdio: ['ignore', 'pipe', 'inherit']});
  let browser;
  try {
    const [chunk] = await once(service.stdout, 'data', {signal: AbortSignal.timeout(10000)});
    const url = chunk.toString().trim().split(' ')[1];
    assert.match(url, /^http:\/\/127\.0\.0\.1:\d+\/$/);
    browser = await chromium.launch({executablePath: process.env.CHROMIUM});
    const p = await browser.newPage({viewport: {width: 1366, height: 1000}});
    p.setDefaultTimeout(6000);
    const errors = [];
    p.on('pageerror', error => errors.push(String(error)));
    p.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
    const text = selector => p.locator(selector).innerText();
    const click = selector => p.locator(selector).click();
    const wait = selector => p.locator(selector).first().waitFor();
    const ready = () => wait('#report:visible');
    async function downloadText(selector) {
      await click('#export summary');
      if (await p.locator('#multi').isVisible()) {
        assert.equal(await p.locator('#published').isHidden(), true);
      }
      const [file] = await Promise.all([p.waitForEvent('download'), click(selector)]);
      return fs.readFileSync(await file.path(), 'utf8');
    }
    async function filterTrials(value, expected) {
      await p.selectOption('#trialFilter', value);
      const seeds = await p.locator('#trials tbody tr td:first-child').allTextContents();
      assert.deepEqual(seeds.map(Number), expected);
      if (!expected.length) await wait('#trials .empty');
    }
    async function save(title) {
      await click('#save');
      await p.fill('#runName', title);
      await click('#confirmSave');
      await wait('#toast');
    }

    await p.goto(url);
    await ready();
    assert.equal(await p.locator('#grid td.inferred').count(), 2);
    await click('#toggle');
    assert.equal(await p.locator('#grid td.inferred').last().textContent(), '1');
    await click('#limits summary');
    await p.fill('[name="min_totals"]', '75');
    await ready();
    assert.equal(await p.locator('#checks .met').count(), 2);
    await click('#example2');
    await wait('#note:text("1 by combined")');
    await click('#toggle');
    const csv = await downloadText('#published');
    assert.equal(csv.split('\n')[6].split(',')[2], '');
    await save('Totals review <local>');

    await click('.tabs a[href="#batch"]');
    await wait('#summary tbody');
    const defaultSeeds = Array.from({length: 25}, (_, i) => 42 + i);
    await filterTrials('all', defaultSeeds);
    await filterTrials('none', []);
    await filterTrials('1', defaultSeeds);
    // Seed 52 has both types of exposure. Respect the chosen filter on inspection.
    await click('#trials button[data-seed="52"]');
    await wait('#grid:visible');
    assert.match(await text('#strategy'), /^Primary /);
    assert.equal(await p.locator('#grid td.inferred').count(), 6);
    await click('.tabs a[href="#batch"]');
    await wait('#summary tbody');
    await filterTrials('2', [52, 59, 61]);
    const metrics = await downloadText('#metrics');
    assert.equal(metrics.trim().split('\n').length, 101); // Header + 25 seeds × 4 strategies
    const analysis = JSON.parse(await downloadText('#json'));
    assert.equal(analysis.trials.length, 25);
    assert.equal(analysis.summary[2].risk, 3);
    const pdf = await p.pdf({format: 'A4'});
    assert.equal(pdf.subarray(0, 4).toString(), '%PDF');
    assert.equal(await p.locator('#trials button').count(), 3);
    for (const [field, value] of Object.entries({rows: 2, cols: 2, seed: 5, trials: 6})) {
      await p.fill('[name="' + field + '"]', String(value));
    }
    await click('#run');
    await wait('#summary tbody');
    await filterTrials('none', [5]);
    await filterTrials('1', [6, 7, 8, 9, 10]);
    await filterTrials('2', []);
    await filterTrials('all', [5, 6, 7, 8, 9, 10]);
    await p.fill('[name="trials"]', '100');
    await click('#run');
    await wait('#summary tbody');
    await filterTrials('all', Array.from({length: 100}, (_, i) => 5 + i));
    await click('#reset');
    await wait('#summary tbody');
    await filterTrials('2', [52, 59, 61]);
    await click('#trials button[data-seed="52"]');
    await wait('#note:text("1 by combined")');
    await click('#sweep');
    await wait('#summary tbody');
    await p.fill('[name="trials"]', '10');
    await click('#run');
    await wait('#summary tbody');
    assert.equal(await p.locator('#trials button').count(), 10);
    await save('10 trials');
    await click('.tabs a[href="#saved"]');
    await wait('#history tbody');
    await p.getByRole('link', {name: '10 trials', exact: true}).click();
    await wait('#summary tbody');
    await filterTrials('2', [52, 59, 61]);
    const snapshot = JSON.parse(await downloadText('#json'));
    assert.equal(snapshot.trials.length, 10);
    assert.equal(snapshot.settings.seed, 52);
    await click('.tabs a[href="#saved"]');
    await wait('#history tbody');
    for (let n = 0; n < 2; n++) await p.locator('#history input').nth(n).check();
    assert.equal(await p.locator('#compared tbody tr').count(), 8);
    await p.locator('#history a').nth(2).click();
    await ready();
    await p.reload();
    await ready();
    assert.equal(await text('h1'), 'Totals review <local>');
    assert.match(await text('#note'), /1 by combined/);
    await click('#copy');
    await wait('#controls:visible');
    await p.fill('[name="rows"]', '4');
    await p.fill('[name="cols"]', '12');
    await ready();
    assert.equal(await p.locator('#grid td').count(), 48);
    await click('#reset');
    await ready();
    await p.setViewportSize({width: 375, height: 820});
    for (const tab of ['lab', 'batch', 'saved']) {
      await click('.tabs a[href="#' + tab + '"]');
      await wait({lab: '#grid', batch: '#summary tbody', saved: '#history tbody'}[tab]);
      assert.equal(await p.evaluate(() => document.body.scrollWidth), 375);
    }
    await p.locator('[data-delete]').first().click();
    await click('#confirmDelete');
    await wait('#toast');
    assert.equal(await p.locator('#history input').count(), 1);
    assert.deepEqual(errors, []);
    console.log('Browser workflow passed.');
  } finally {
    if (browser) await browser.close();
    if (service.exitCode === null && service.kill()) await once(service, 'exit');
    fs.rmSync(dir, {recursive: true, force: true});
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
