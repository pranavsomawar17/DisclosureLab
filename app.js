'use strict';

const $ = id => document.getElementById(id);
const form = $('controls');
const defaults = {scenario: 'Balanced', mode: 'Both', threshold: 5, rows: 6, cols: 6, seed: 42, trials: 1, max_exposed: 0, min_detail: 60, min_totals: 100};
const drafts = {lab: {...defaults}, batch: {...defaults, trials: 25}};
const selections = {lab: 1, batch: 1};
const checked = new Set();
let page, saved, report, strategy, original, runs = [];
let request = 0, pending, timer, toastTimer;

async function api(url, options = {}) {
  const response = await fetch(url, {
    ...options, headers: {'X-DisclosureLab': 'local', 'Content-Type': 'application/json'}
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Request failed.');
  return data;
}

function escapeText(value) {
  const span = document.createElement('span');
  span.textContent = value;
  return span.innerHTML;
}

const pct = n => n == null ? '—' : n + '%';
const sector = j => String.fromCharCode(65 + j);
const cellName = (i, j) => 'Zone ' + (i + 1) + ' · ' + sector(j);
const fraction = (n, total) => total ? n + ' / ' + total : '—';
const rate = (n, total) => total ? Math.round(1000 * n / total) / 10 : null;
const seeds = s => s.trials > 1 ? 'Seeds ' + s.seed + '–' + (s.seed + s.trials - 1) : 'Seed ' + s.seed;
const describe = s => [s.scenario, s.rows + ' × ' + s.cols, 'k = ' + s.threshold,
  {Both: 'Row & column totals', Rows: 'Row totals', Columns: 'Column totals', None: 'No totals'}[s.mode],
  seeds(s)].join(' · ');

function list(headers, rows, empty = 'No results for this filter.') {
  if (!rows.length) return '<p class="empty">' + empty + '</p>';
  return '<table class="list"><thead><tr>' + headers.map(h => '<th scope="col">' + h + '</th>').join('') +
    '</tr></thead><tbody>' + rows.map(row => '<tr>' + row + '</tr>').join('') + '</tbody></table>';
}

function bar(value, label, orange = false) {
  return '<progress class="' + (orange ? 'orange' : '') + '" aria-label="' + label +
    '" max="100" value="' + (value ?? 0) + '"></progress>';
}

function showError(error) {
  $('error').textContent = error instanceof TypeError
    ? 'Could not reach the local service. Check that DisclosureLab is running and retry.'
    : error.message;
}

function notice(message, link = false) {
  clearTimeout(toastTimer);
  $('toast').innerHTML = message + (link ? ' <a href="#saved">View saved runs →</a>' : '');
  $('toast').hidden = false;
  toastTimer = setTimeout(() => $('toast').hidden = true, 4500);
}

function header(title, description) {
  $('heading').textContent = title;
  $('description').textContent = description;
  document.title = title + ' · DisclosureLab';
}

function cancelUpdate() {
  clearTimeout(timer);
  pending?.abort();
  request++;
  $('export').open = false;
  $('error').textContent = '';
  $('progress').textContent = '';
  $('report').hidden = $('actions').hidden = true;
}

function setForm(s) {
  for (const [name, value] of Object.entries(s)) form.elements[name].value = value;
  form.elements.trials.disabled = page !== 'batch';
  $('trialField').hidden = $('run').hidden = page !== 'batch';
  $('seedLabel').textContent = page === 'batch' ? 'First seed' : 'Random seed';
}

function readForm() {
  const settings = Object.fromEntries(new FormData(form));
  for (const name of ['threshold','rows','cols','seed','trials','max_exposed','min_detail','min_totals']) {
    settings[name] = Number(settings[name] ?? 1);
  }
  return settings;
}

async function update() {
  cancelUpdate();
  if (!form.reportValidity()) return;
  $('criteria').textContent = limitText(readForm());
  const id = request;
  pending = new AbortController();
  const s = readForm();
  drafts[page] = s;
  $('progress').textContent = s.trials > 1 ? 'Testing ' + s.trials + ' synthetic tables…' : 'Calculating ranges…';
  try {
    const data = await api('/api/experiment?' + new URLSearchParams(s), {signal: pending.signal});
    if (id !== request) return;
    showReport(data, selections[page]);
  } catch (error) {
    if (id === request) showError(error);
  } finally {
    if (id === request) $('progress').textContent = '';
  }
}

form.oninput = () => {
  cancelUpdate();
  if (!form.checkValidity()) {
    const invalid = form.querySelector(':invalid');
    if (invalid.closest('#limits')) $('limits').open = true;
    $('error').textContent = invalid.parentNode.textContent.trim() + ' must be a whole number between ' +
      invalid.min + ' and ' + invalid.max + '.';
  } else if (page === 'batch') {
    $('criteria').textContent = limitText(readForm());
    $('progress').textContent = 'Settings changed. Run tests to compare these seeds.';
  } else {
    timer = setTimeout(update, 160);
  }
};
form.onsubmit = event => {
  event.preventDefault();
  update();
};
$('reset').onclick = () => {
  selections[page] = 1;
  setForm({...defaults, trials: page === 'batch' ? 25 : 1});
  update();
};

function showReport(data, index) {
  report = data;
  strategy = index;
  original = false;
  $('actions').hidden = $('report').hidden = false;
  $('report').classList.toggle('snapshot', Boolean(saved));
  $('save').hidden = Boolean(saved);
  $('copy').hidden = !saved;
  $('settings').textContent = describe(report.settings) + ' · Model v' + report.version;
  $('filter').value = $('trialFilter').value = 'all';
  $('single').hidden = $('published').hidden = Boolean(report.trials);
  $('multi').hidden = !report.trials;
  renderChecks();
  if (report.trials) renderBatch();
  else renderSingle();
  downloads();
}

function limitText(s) {
  return '≤ ' + s.max_exposed + ' exposed · ≥ ' + s.min_detail + '% detail · ≥ ' + s.min_totals + '% of requested totals';
}

function renderChecks() {
  $('testDescription').textContent = limitText(report.settings);
  const names = {met: 'Met', missed: 'Missed', inconclusive: 'Inconclusive'};
  $('checks').innerHTML = list(['Strategy', 'Criteria', 'Tables outside limits', 'Reasons'], report.checks.map(check => {
    const reasons = ['exposure', 'detail', 'totals'].map(key => {
      const count = check.failures.filter(f => f.reasons.includes(key)).length;
      return count ? count + ' × ' + key : '';
    }).filter(Boolean);
    const failures = check.failures.map(f => '<button data-seed="' + f.seed + '" data-strategy="' +
      report.checks.indexOf(check) + '">Seed ' + f.seed + ' · ' + f.reasons.join(', ') + '</button>');
    const drill = report.trials && failures.length ? '<details><summary>Inspect seeds</summary><div class="failed">' +
      failures.join('') + '</div></details>' : '';
    return '<td><b>' + check.name + '</b></td><td><span class="status ' + check.status + '">' +
      names[check.status] + '</span></td><td>' + fraction(check.failures.length, report.settings.trials) +
      '</td><td class="wrap">' + (reasons.join(', ') || '—') + drill + '</td>';
  }));
}
$('checks').onclick = event => {
  const button = event.target.closest('button');
  if (button) openLab({...report.settings, seed: Number(button.dataset.seed)}, Number(button.dataset.strategy));
};

function downloads() {
  for (const fmt of ['published', 'metrics', 'json']) {
    $(fmt).href = '/api/export/' + fmt + '/' + strategy +
      (saved ? '/' + saved.id : '?' + new URLSearchParams(report.settings));
  }
}

function renderSingle() {
  const {table, results, settings: s} = report;
  const r = results[strategy];
  const rows = ['Rows', 'Both'].includes(s.mode);
  const cols = ['Columns', 'Both'].includes(s.mode);
  const sum = a => a.reduce((x, y) => x + y, 0);
  function total(value, actual) {
    return value === null ? '<th class="withheld" title="Withheld total">' + (original ? actual : '—') + '</th>'
      : '<th>' + value + '</th>';
  }
  $('title').textContent = original ? 'Original counts' : 'Published counts';
  $('strategy').textContent = r.name + ' · ' + r.hidden + ' of ' + (s.rows * s.cols) + ' cells withheld';
  $('toggle').textContent = original ? 'Show published' : 'Show original';
  $('grid').innerHTML = '<thead><tr><th>Region</th>' +
    table[0].map((_, j) => '<th scope="col">' + sector(j) + '</th>').join('') +
    (rows ? '<th>Total</th>' : '') + '</tr></thead><tbody>' +
    table.map((row, i) => '<tr><th scope="row">Zone ' + (i + 1) + '</th>' + row.map((n, j) => {
      const state = r.states[i][j];
      const text = original ? n : r.published[i][j] ?? '—';
      const label = {primary: 'Primary suppression', extra: 'Extra suppression', inferred: 'Recoverable from totals',
        'visible risk': 'Visible flagged count', visible: 'Published'}[state];
      return '<td class="' + state + '" title="' + label + '" aria-label="' + label + ', ' + text + '">' + text + '</td>';
    }).join('') + (rows ? total(r.rowTotals[i], sum(row)) : '') + '</tr>').join('') +
    (cols ? '<tr><th>Total</th>' + table[0].map((_, j) => total(r.colTotals[j], sum(table.map(row => row[j])))).join('') +
    (rows ? '<th></th>' : '') + '</tr>' : '') + '</tbody>';

  const costs = [
    'Every interior count is published.',
    'Only positive counts below ' + s.threshold + ' are hidden.',
    (r.hidden - r.total) + ' additional cells are hidden to prevent single missing counts in published lines.',
    (r.requested - r.totals) + ' totals are withheld to keep more interior cells visible.'
  ];
  let message = 'No positive counts fall below the threshold.';
  if (r.total) {
    if (!strategy) message = 'All ' + r.total + ' flagged counts are directly visible.';
    else if (r.risk) message = r.inferred + ' flagged ' + (r.inferred === 1 ? 'count is' : 'counts are') +
      ' fixed by totals. ' + r.singletons + ' by subtraction, ' + (r.inferred - r.singletons) + ' by combined constraints.';
    else message = 'No flagged count is uniquely determined by this check. Other risks may remain.';
  }
  $('note').textContent = costs[strategy] + ' ' + message;
  $('stats').innerHTML = [['Totals shown', fraction(r.totals, r.requested)], ['Count mass', pct(r.mass)],
    ['Narrow ranges', r.narrow]].map(([key, value]) => '<div><small>' + key + '</small><b>' + value + '</b></div>').join('');
  $('choices').innerHTML = results.map((a, i) => '<button data-strategy="' + i + '" aria-pressed="' + (i === strategy) +
    '"><span class="line"><b>' + a.name + '</b><small>' + a.totals + ' totals</small></span>' +
    '<span class="line"><small>Exposed flagged cells</small><b>' + (a.total ? fraction(a.risk, a.total) : 'None flagged') +
    '</b></span>' + bar(rate(a.risk, a.total), 'Exposure', true) +
    '<span class="line"><small>Detail retained</small><b>' + pct(a.utility) + '</b></span>' +
    bar(a.utility, 'Detail') + '</button>').join('');
  renderFindings();
  downloads();
}

function renderFindings() {
  const r = report.results[strategy];
  const filter = $('filter').value;
  const rows = [...r.findings].sort((a, b) =>
    Number(b.low === b.high) - Number(a.low === a.high) || (a.step || 0) - (b.step || 0)
  ).map(f => {
    const fixed = f.low === f.high;
    const tight = f.high !== null && f.high > f.low && f.high - f.low <= 2;
    if ((filter === 'fixed' && !fixed) || (filter === 'tight' && !tight)) return '';
    const range = fixed ? f.low : f.low + '–' + (f.high ?? '∞');
    let reason = tight ? 'Narrow range' : 'Multiple possible counts';
    if (fixed) reason = strategy ? 'Combined constraints fix this count' : 'Directly visible';
    if (f.step) {
      const total = f.axis ? r.colTotals[f.index] : r.rowTotals[f.index];
      const line = f.axis ? 'Sector ' + sector(f.index) : 'Zone ' + (f.index + 1);
      reason = 'Step ' + f.step + ' · ' + line + ' total − known sum = ' + total + ' − ' + (total - f.low) + ' = ' + f.low;
    }
    return '<td><b>' + cellName(f.row, f.col) + '</b></td><td class="' + (fixed ? 'highlight' : '') + '">' +
      range + '</td><td class="wrap">' + reason + '</td>';
  }).filter(Boolean);
  $('findings').innerHTML = list(['Location', 'Possible count', 'Finding'], rows,
    r.total ? 'No cells match the filter.' : 'This table has no flagged cells.');
}

$('filter').onchange = renderFindings;
$('toggle').onclick = () => {
  original = !original;
  renderSingle();
  $('toggle').focus();
};
$('choices').onclick = event => {
  const button = event.target.closest('button');
  if (!button) return;
  strategy = Number(button.dataset.strategy);
  if (!saved) selections.lab = strategy;
  original = false;
  renderSingle();
  $('choices').children[strategy].focus({preventScroll: true});
};

function renderBatch() {
  const {summary, settings: s} = report;
  $('batchNote').textContent = seeds(s) + ' · ' + summary[0].total + ' flagged cells across ' + s.trials +
    ' tables. Each strategy uses the same draws.';
  $('summary').innerHTML = list(['Strategy', 'Exposure rate', 'Exposed', 'Affected trials', 'Worst trial¹',
    'Narrow', 'Detail retained', 'Avg. totals'], summary.map(a =>
    '<td><b>' + a.name + '</b></td><td>' + pct(a.exposure) + bar(a.exposure, 'Exposure', true) +
    '</td><td>' + a.risk + '</td><td>' + fraction(a.affected, s.trials) + '</td><td>' + a.worst +
    '</td><td>' + a.narrow + '</td><td>' + pct(a.utility) + bar(a.utility, 'Detail') +
    '</td><td>' + a.meanTotals + '</td>')) + '<small>¹ Maximum number of exposed flagged cells on any one table.</small>';
  const [, primary, extra, selective] = summary;
  $('interpret').textContent = !primary.total ? 'No flagged cells in these trials. Exposure rates are undefined.' :
    'Primary exposed ' + primary.risk + ' flagged cells and Complementary exposed ' + extra.risk +
    '. The difference in detail retained was ' + (primary.utility - extra.utility).toFixed(1) +
    ' percentage points.' + (primary.meanTotals ? ' Selective totals kept ' + selective.meanTotals +
    ' of ' + primary.meanTotals + ' requested totals per table on average.' : ' No totals were requested.');
  renderTrials();
}

function renderTrials() {
  const filter = $('trialFilter').value;
  const selected = filter === '1' || filter === '2' ? Number(filter) : null;
  const matches = report.trials.filter(({results}) => {
    if (filter === 'all') return true;
    if (filter === 'none') return results[0].total === 0;
    return selected !== null && results[selected].risk > 0;
  });
  const rows = matches.map(({seed, results}) => {
    // For unfiltered trials, prefer a residual exposure under Complementary.
    const inspect = selected ?? (results[2].risk > 0 ? 2 : 1);
    const risks = results.slice(1).map(({risk}) =>
      '<td class="' + (risk ? 'highlight' : '') + '">' + risk + '</td>').join('');
    return '<td><b>' + seed + '</b></td><td>' + results[0].total + '</td>' + risks +
      '<td><button data-seed="' + seed + '" data-strategy="' + inspect +
      '" aria-label="Inspect seed ' + seed + '">Inspect →</button></td>';
  });
  $('trials').innerHTML = list(['Seed', 'Flagged', 'Primary', 'Complementary', 'Selective totals', ''],
    rows, 'No trials match this filter. Choose All seeds to see the full batch.');
}
$('trialFilter').onchange = renderTrials;
$('trials').onclick = event => {
  const button = event.target.closest('button');
  if (!button) return;
  openLab({...report.settings, seed: Number(button.dataset.seed)}, Number(button.dataset.strategy));
};

function openLab(settings, index) {
  drafts.lab = {...settings, trials: 1};
  selections.lab = index;
  go('lab');
}
$('example1').onclick = () => openLab(defaults, 1);
$('example2').onclick = () => openLab({...defaults, seed: 52}, 2);
$('sweep').onclick = () => {
  drafts.batch = {...report.settings, seed: Math.min(999975, report.settings.seed), trials: 25};
  if (report.settings.seed > 999975) notice('Using the last 25 valid seeds.');
};

$('save').onclick = () => {
  const s = report.settings;
  $('runName').value = s.scenario + ' · ' + seeds(s) + ' · k = ' + s.threshold;
  $('saveError').textContent = '';
  $('saveDialog').showModal();
  $('runName').select();
};
$('cancelSave').onclick = () => $('saveDialog').close();
$('saveForm').onsubmit = async event => {
  event.preventDefault();
  $('confirmSave').disabled = true;
  try {
    const payload = {settings: report.settings, title: $('runName').value.trim(), strategy};
    await api('/api/runs', {method: 'POST', body: JSON.stringify(payload)});
    $('saveDialog').close();
    notice('Run saved.', true);
    await loadHistory();
  } catch (error) {
    if ($('saveDialog').open) $('saveError').textContent = error.message;
    else showError(error);
  } finally {
    $('confirmSave').disabled = false;
  }
};
$('copy').onclick = () => {
  const target = report.trials ? 'batch' : 'lab';
  drafts[target] = {...report.settings};
  selections[target] = strategy;
  go(target);
};

let historyRevision = 0;
async function loadHistory() {
  const current = ++historyRevision;
  const records = await api('/api/runs');
  if (current !== historyRevision) return;
  runs = records;
  $('count').textContent = runs.length || '';
  for (const id of checked) if (!runs.some(r => r.id === id)) checked.delete(id);
  if (page === 'saved') renderHistory();
}

function renderHistory() {
  const term = $('search').value.trim().toLowerCase();
  const rows = runs.filter(r => (r.title + ' ' + describe(r.settings)).toLowerCase().includes(term)).map(r =>
    '<td><input type="checkbox" aria-label="Compare run ' + r.id + '" data-id="' + r.id + '" ' +
    (checked.has(r.id) ? 'checked' : checked.size >= 4 ? 'disabled' : '') + '></td>' +
    '<td class="wrap"><a href="#run/' + r.id + '">' + escapeText(r.title) + '</a><br><small>' +
    describe(r.settings) + '</small></td><td>' + (r.settings.trials === 1 ? 'Single' : 'Batch × ' + r.settings.trials) +
    '</td><td>' + new Date(r.created).toLocaleString() + '</td><td><a href="#run/' + r.id + '">Open →</a></td>' +
    '<td><button data-delete="' + r.id + '">Delete</button></td>');
  $('history').innerHTML = list(['Compare','Run','Type','Saved locally','',''], rows,
    runs.length ? 'No matching run.' : 'No saved runs yet. <a href="#lab">Start a publication analysis →</a>');
  $('comparison').hidden = !checked.size;
  const compared = runs.filter(r => checked.has(r.id)).flatMap(r => r.summary.map(a => {
    const exposure = rate(a.risk, a.total);
    return '<td class="wrap"><b>' + escapeText(r.title) + '</b><br><small>#' + r.id + ' · ' + seeds(r.settings) +
      '</small></td><td>' + a.name + '</td><td>' + fraction(a.risk, a.total) + '</td><td>' + pct(exposure) +
      bar(exposure, 'Exposure', true) + '</td><td>' + pct(a.utility) + bar(a.utility, 'Detail') +
      '</td><td>' + (a.meanTotals ?? a.totals) + '</td>';
  }));
  $('compared').innerHTML = list(['Run','Strategy','Exposed','Exposure rate','Detail retained','Avg. totals'], compared);
}
$('search').oninput = renderHistory;
$('history').onchange = event => {
  const id = Number(event.target.dataset.id);
  if (event.target.checked) checked.add(id);
  else checked.delete(id);
  renderHistory();
  $('history').querySelector('[data-id="' + id + '"]').focus({preventScroll: true});
};
$('clear').onclick = () => {
  checked.clear();
  renderHistory();
};
$('history').onclick = event => {
  const id = Number(event.target.dataset.delete);
  if (!id) return;
  $('deleteName').textContent = runs.find(r => r.id === id).title;
  $('deleteDialog').showModal();
  $('confirmDelete').onclick = async () => {
    $('deleteDialog').close();
    try {
      await api('/api/runs/' + id, {method: 'DELETE'});
      await loadHistory();
      notice('Run deleted.');
    } catch (error) {
      showError(error);
    }
  };
};
$('cancelDelete').onclick = () => $('deleteDialog').close();

function go(target) {
  if (location.hash === '#' + target) route();
  else location.hash = target;
}

async function route() {
  cancelUpdate();
  $('toast').hidden = true;
  saved = null;
  const hash = location.hash.slice(1);
  const match = /^run\/(\d+)$/.exec(hash);
  page = match ? 'snapshot' : ['saved', 'batch'].includes(hash) ? hash : 'lab';
  for (const link of document.querySelectorAll('.tabs a')) {
    if (link.hash === '#' + (match ? 'saved' : page)) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  $('workspace').hidden = page === 'saved';
  $('library').hidden = page !== 'saved';
  form.hidden = Boolean(match);
  window.scrollTo(0, 0);
  const id = request;
  try {
    if (page === 'saved') {
      header('Saved runs', 'Your analyses are stored locally in this workspace.');
      await loadHistory();
    } else if (match) {
      header('Saved run', 'Loading snapshot…');
      const data = await api('/api/runs/' + match[1]);
      if (request !== id) return;
      saved = data;
      header(saved.title, 'Saved snapshot · Run #' + saved.id);
      showReport(saved.report, saved.strategy);
    } else {
      if (page === 'lab') header('Publication lab', 'Explore how suppression changes disclosure risk and the detail you retain.');
      else header('Batch tests', 'Compare the same four strategies across a sequence of synthetic tables.');
      setForm(drafts[page]);
      await update();
    }
  } catch (error) {
    if (id === request) {
      $('description').textContent = 'Use the navigation to return to your workspace.';
      showError(error);
    }
  }
}

document.addEventListener('click', event => {
  if (!event.target.closest('#export summary')) $('export').open = false;
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') $('export').open = false;
});
let printState;
window.onbeforeprint = () => {
  printState = [$('method').open, $('filter').value, $('trialFilter').value];
  $('method').open = true;
  $('filter').value = $('trialFilter').value = 'all';
  if (report) report.trials ? renderTrials() : renderFindings();
};
window.onafterprint = () => {
  if (!printState) return;
  [$('method').open, $('filter').value, $('trialFilter').value] = printState;
  if (report) report.trials ? renderTrials() : renderFindings();
};
$('print').onclick = () => window.print();
window.onhashchange = route;
route();
loadHistory().catch(showError);
