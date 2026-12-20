# DisclosureLab

An interactive lab for testing disclosure in **entirely synthetic aggregate counts**. Compare three releases of one table, inspect which hidden cells are still exposed, and see how much detail each strategy retains.

## Run locally

Use Python 3.10+ and a modern browser. No packages, accounts, data downloads or API keys are needed after cloning.

```sh
git clone https://github.com/pranavsomawar17/DisclosureLab.git
cd DisclosureLab
python3 lab.py
```

Open [the simulator](http://127.0.0.1:8000/). Stop it with Ctrl+C. The server binds to loopback on port 8000. Run from the repository root. On Windows substitute `py -3` for `python3`.

## Reproduce a disclosure

Keep Balanced, both totals, k = 5 and seed 42. Select Primary. In sector D the total is 25. The visible counts are 7, 0, 0, 6 and 11. The withheld count in Zone 2 must be **1**. Check with **Show original**. Switch to Complementary and inspect the same column. Then disable totals and compare Primary again.

| Strategy | Exposed flagged cells | Withheld cells | Detail retained |
| --- | ---: | ---: | ---: |
| Unprotected | 10 of 10 | 0 | 100% |
| Primary | 2 of 10 | 10 | 72.2% |
| Complementary | 0 of 10 | 13 | 63.9% |

The three additional suppressions cost 8.3 percentage points of detail and remove both exposures detected by this test. Reset restores the example.

## What the model measures

- Python's seeded random generator draws 36 independent integers directly into a six-region by six-sector table. Inclusive ranges are 0–7 for Sparse, 0–16 for Balanced and 0–50 for Dense. These illustrative distributions have no empirical calibration. There are no underlying individual records.
- The user chooses exact row totals, column totals, both or neither. There is no separate grand total. Each positive count below k is flagged. Zero and k are excluded. This teaching threshold is arbitrary.
- Primary hides all flagged cells. Complementary starts with Primary and scans rows then columns in order, considering only published totals. For a line with exactly one unknown, hide its smallest visible count (including zero), breaking ties by coordinates. Restart until stable. Each step hides one more cell so at most 36 steps are needed. This heuristic does not optimize information loss.
- Exposure counts distinct flagged cells visible or recoverable by subtraction. Repeatedly mark a sole unknown in a published line as known until no more can be resolved. This catches cascades. No flagged cells means the risk fraction is undefined.
- Detail retained is the percentage of 36 interior counts still shown. It gives all cells equal weight and ignores the value of totals, so compare strategies under the same totals setting. It does not measure accuracy for a particular analysis.

## Defensive boundaries

Zero measured exposure cannot certify a safe release. Nonnegative bounds, knowledge of the threshold or selection rule, overlapping releases, linked data and outside knowledge may narrow or reveal values. The lab does not evaluate dominance, attribute disclosure, formal differential privacy or actual identification risk.

Use synthetic scenarios only. There is no upload or record input. The local response includes the complete generated table and teaching annotations even when the interface displays dashes. The displayed masks simulate publication and provide no access control. Keep the demo local. Do not use it to process confidential data or approve a publication.

## Tests

```sh
python3 -m unittest -v
```

`test_lab.py` checks a single suppressed count, cascading recovery, zero and threshold boundaries, reproducible defaults, invalid parameters and 360 combinations of seeds, distributions and totals. `lab.py` contains generation, scoring and the HTTP handler. `index.html` contains the interface and charts.

## Acknowledgements

The U.S. Census Bureau's [disclosure avoidance overview](https://www.census.gov/topics/business-economy/disclosure/about.html) provides background on statistical confidentiality and suppression. The thresholds, distributions, heuristic and scores here are educational choices. This project uses no Census data and does not implement official Census procedures. Built with Python's standard library and native browser APIs.
