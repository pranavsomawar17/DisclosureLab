# DisclosureLab

DisclosureLab is a local privacy testing workspace for **synthetic aggregate counts**. Generate tables, compare four publication strategies, examine what the totals reveal, and run repeatable checks across up to 100 seeds. Save snapshots in SQLite, compare runs, or use the Python CLI in a test pipeline.

There is no upload, record import, external data service or telemetry. Do not enter personal information or use DisclosureLab to approve a real release.

## Demo

Watch how a column total reveals a hidden count, then compare four publication strategies across 25 synthetic tables.

https://github.com/user-attachments/assets/9e05461c-a25c-488f-b3cf-741c0dca89cb

[Watch on GitHub Issues](https://github.com/pranavsomawar17/DisclosureLab/issues/1) · 1 min 20 sec · 1080p · Captioned

## Start the app

Use Python 3.10+ with the standard library (including SQLite) and a modern browser. No package installation or application keys are required. Cloning the private repository requires GitHub access.

```sh
git clone https://github.com/pranavsomawar17/DisclosureLab.git
cd DisclosureLab
python3 lab.py
```

Open [DisclosureLab](http://127.0.0.1:8000/). Stop the service with Ctrl+C. On Windows substitute `py -3` for `python3`. To choose another port or an independent workspace, run `python3 lab.py serve --port 8080 --database experiments.sqlite3`. Port 0 picks a free local port and prints its address.

## Work through a publication decision

1. In **Publication lab**, start with Balanced, 6 × 6, both totals, k = 5 and seed 42. Choose **Primary**. Sector D totals 25. Its five visible counts sum to 24, so Zone 2 must contain 1. Check **Show original** or filter **Flagged cells** to exposed counts.
2. Compare **Complementary** with **Selective totals**. One preserves every total by hiding additional detail. The other preserves more interior cells but drops three totals. Expand **Test criteria** to change what you require.
3. Use **Combined totals · Seed 52**. Even with complementary suppression, the second column in Zone 6 has only one feasible value, 2. No line has a single missing count. This case distinguishes the joint check from simple subtraction.
4. In **Batch tests**, reset to seeds 42–66. The 25 tables yield 228 flagged counts. Primary exposes 150 and Complementary exposes 3, on seeds 52, 59 and 61. Selective totals exposes zero under this model, retaining an average of only 3.96 of 12 totals. Change inputs and select **Run tests** to repeat.
5. **Save run** stores the settings, model version, strategy and computed results locally. Use nonpersonal titles. Search **Saved runs**, select up to four to compare, open an immutable snapshot, or **Edit a copy** to evaluate changes. Drilling into a batch seed recalculates a single table from its settings.

### Inspect a batch

In **Individual trials**, choose **Primary exposure** or **Complementary exposure** and click **Inspect**. The lab opens that strategy for the selected seed. Try seed 52 with each filter. Primary exposes six cells and Complementary exposes one. With **All seeds**, Inspect opens Complementary if it still exposes a count and Primary otherwise.

**No flagged cells** finds tables with no positive counts below k. To reproduce this case, use Balanced, 2 × 2, k = 5, first seed 5 and six trials. Only seed 5 matches. Switch to **All seeds** to restore the six rows. Filters affect the on-screen trial list only. Summaries, saved runs, reports and downloads still cover the entire batch.

### Seed 42 reference results

| Strategy | Exposed / flagged | Withheld cells | Detail retained | Totals shown | Default criteria |
|---|---:|---:|---:|---:|---|
| Unprotected | 10 / 10 | 0 | 100% | 12 / 12 | Missed |
| Primary | 2 / 10 | 10 | 72.2% | 12 / 12 | Missed |
| Complementary | 0 / 10 | 13 | 63.9% | 12 / 12 | Met |
| Selective totals | 0 / 10 | 10 | 72.2% | 9 / 12 | Missed |

## Reproduce results from a shell

Run commands from the repository root. The CLI writes UTF-8 to standard output and does not change the snapshot library.

```sh
python3 lab.py run --seed 52 > analysis.json
python3 lab.py run --strategy Complementary --format published > published.csv
python3 lab.py run --scenario Sparse --rows 8 --cols 5 --mode Rows --threshold 4 --seed 20 --trials 50 --format metrics > trials.csv
python3 lab.py check --strategy Complementary --seed 42
python3 lab.py check --strategy "Selective totals" --min-totals 75 --min-detail 60 --max-exposed 0
```

`check` prints JSON with the strategy, settings, status and every failing seed with reasons. Example of an intentional failure, `python3 lab.py check --strategy Complementary --seed 52` exits 1 with an exposure finding. `run --help` and `check --help` list options.

| Exit code | Meaning for check |
|---:|---|
| 0 | Every table met the criteria and the run contained flagged counts |
| 1 | At least one table missed a criterion |
| 2 | Invalid invocation or settings |
| 3 | Inconclusive because there were no flagged cells in the entire run |

The illustrative defaults allow **0 exposed cells**, require **60% of interior cells** and **100% of requested totals** on **each** table. The test uses unrounded counts. When no totals are requested, the app skips the totals requirement. The defaults are adjustable teaching choices, never official publication standards.

### Export formats

- **Published table CSV** contains only the selected strategy's released view for one seed. Blank entries represent suppressed cells or withheld requested totals. A literal 0 is a published zero. There is no grand total. Even with “Show original” active, this export uses the selected mask. Unprotected intentionally publishes all cells.
- **Strategy metrics CSV** contains one row per seed and strategy with count, exposure, utility and totals metrics. The `singleton_inferred` column is the subtraction-only subset of `inferred`.
- **Full analysis JSON** includes the model version, parameters, all strategy results and test findings. Single runs include the original synthetic table, masks, released values and zero-based cell indices. Batches contain per-seed metrics and pooled summaries. Null upper bounds mean unbounded. Use JSON to preserve the full test configuration.
- **Print report / Save PDF** uses the browser print dialog, the current table view, all findings or trials, test criteria and model notes. Reports and analytics are diagnostic material. They can reveal the entire synthetic input.

## Model and limitations

### Synthetic design

Each count is an independent uniform integer from zero through 7 (Sparse), 16 (Balanced) or 50 (Dense), drawn in row-major order with Python's seeded random generator. Choose 2–12 regions and 2–12 sectors, k from 2–10, and consecutive seeds from 0 through 999999. A positive count strictly below k is flagged. These distributions are illustrative and contain no individual records. Keep Python and model versions fixed for reproducibility.

### Strategies

- **Unprotected** releases all cells and the requested exact row and/or column totals.
- **Primary** suppresses every flagged cell.
- **Complementary** starts with Primary. For the first requested line with exactly one hidden cell, it hides the smallest remaining visible count, including zero, breaking ties by position. It restarts in row-then-column order until stable. This greedy rule can leave jointly recoverable cells.
- **Selective totals** starts with Primary. For each uniquely determined flagged cell it withholds both incident totals if requested. These cells then have no incident constraints. Relaxing constraints cannot fix a previously variable count. This deliberately conservative strategy can remove many totals and makes no claim of optimality.

### Audit and scoring

The observer knows the released cells and totals and assumes nonnegative integer counts. First propagate lines with one unknown. Then compute the minimum and maximum possible count for each remaining flag under all released totals jointly. The synthetic original supplies one feasible starting point. Hidden cells connect rows to columns. Increasing a cell requires an equal balancing flow through other cells, with decreases bounded by their original counts. Unpublished margins share a free node. Integral maximum flows in both directions give the extrema. A hidden cell with neither margin published has no finite upper bound under this model.

Exposure counts flags that are visible or have identical feasible bounds. A narrow range contains two or three possible integers and is reported separately. Detail retained measures visible interior cells. Count mass is the fraction of the interior sum in visible cells. Both exclude totals, which are scored separately. Batch exposure divides total exposed by total flagged across trials. Zero denominators produce undefined rates. The trials compare deterministic scenarios. They cannot estimate population risk.

**Zero measured exposure still leaves privacy risks.** The observer model ignores the seed, generator bounds, threshold, suppression decisions, linked releases and outside knowledge. Knowing the seed and settings is enough to reproduce a table. This lab does not evaluate identities, contributor dominance, differential privacy or compliance. There is no release certification or real-data workflow.

### Local operation

The server binds only to loopback. It is a single-user tool without authentication or encryption at rest. Keep it on a trusted computer, with no public proxy or port forwarding. The default database is `disclosurelab.sqlite3` next to `lab.py`, ignored by Git. Back it up with the server stopped. Deleting a run removes its library entry and does not erase downloaded copies or backups. The server accepts configuration and a short title when saving and regenerates results itself. The browser receives the synthetic originals for analysis.

### Local query limits

The experiment, simulation and live export endpoints accept up to 512 bytes of ASCII query text, including percent escapes. Each of the ten settings can appear once. Names, distribution and totals choices must match exactly. Numeric inputs use ASCII digits and cannot exceed the digit count of the field's maximum. For example, use `rows=3` instead of `rows=003`.

The local service returns HTTP 414 for paths longer than 64 bytes or queries longer than 512 bytes. Invalid settings, malformed escapes and unexpected parameters on routes such as saved snapshots return HTTP 400. These limits bound query parsing only. Keep the service on loopback.

## Test and maintain

```sh
python3 -m unittest -v
```

The standard-library suite covers standalone and cascading deductions, 360 scenario combinations, all 240 nonempty mask and totals combinations on a 2 × 2 fixture checked by enumeration, combined constraints, seeded batches, policy cutoffs, CLI exit codes, downloads, validation, persistence and deletion. HTTP handler tests use in-memory requests.

The optional browser regression test needs Node.js 20+, Playwright and Chromium. Run these commands in a development checkout.

```sh
npm install --no-save --no-package-lock playwright
npx playwright install chromium
node --check app.js
node tests/browser.cjs
```

The test starts a temporary local service with a disposable database. It checks all four batch filters, empty results, strategy selection for seed 52, the 100-trial limit, CSV and JSON exports, PDF generation, saved snapshots, comparisons, deletion and mobile layout. Set `PYTHON` or `CHROMIUM` to override executable paths.

| File | Responsibility |
|---|---|
| `model.py` | Validation, synthetic generation, release strategies, feasible intervals and per-seed criteria |
| `lab.py` | Local service and CLI. The UI uses `/api/experiment`. The legacy `/simulate` route retains the original three-strategy subtraction-only calculation. |
| `storage.py` | SQLite snapshot library |
| `exports.py` | Masked publications, metrics and analysis serialization |
| `index.html`, `style.css`, `app.js` | Local dashboard, comparisons, reports and library |

## Acknowledgements

The U.S. Census Bureau's [disclosure avoidance overview](https://www.census.gov/topics/business-economy/disclosure/about.html) provided background on statistical confidentiality and suppression. DisclosureLab uses no Census data, has no agency affiliation and does not implement official Census procedures. The application uses Python, SQLite and native browser APIs. Playwright and Chromium support optional end-to-end testing.
