# Validation checks (T10)

Comparisons of the emulator's models (`python/cosmic_emulator`, `docs/physics_models.md`) with the independent
references in `physics/reference/`. Results: `docs/validation/report.md`.

| Module | Content |
| --- | --- |
| `reference_data.py` | Loads `values.json` of each dataset; downloads and checks the download-only datasets (`fetch`) |
| `validation_checks.py` | The checks V1–V6: model value, reference value, deviation, tolerance, verdict, figures |
| `validation_svg.py` | Static SVG charts without a plotting dependency |

Run from `python/` (the tables must exist, see `tools/build_tables.py`):

```bash
uv run python ../physics/validation/reference_data.py fetch      # BESS-TeV table and PDG muon tables into the caches
uv run python ../tools/validation_report.py --tables-root ..     # writes docs/validation/report.md and figures/
```

The BESS-TeV extraction needs `pdftotext` (Ubuntu package `poppler-utils`). Caches: `$MUNRO_REFERENCE_CACHE`
(default `~/.cache/munro/reference`) and `$MUNRO_PDG_CACHE`.

**Verdicts.** `pass`; `FAIL`; `deviation (recorded)`, outside the tolerance but explained in `QUESTIONS.md`
(Q44); `not checkable`, no usable reference data (Q45); `information`, a number shown for context. Tolerances
are set out in Q43. `tools/validation_report.py` exits with 1 on any `FAIL`; CI runs it.

| Check | Model | Reference |
| --- | --- | --- |
| V1 | CSDA range tables (§3.2) | PDG 2024 muon tables (water, concrete, standard rock); PDG 2022 Table 30.2 |
| V2 | Sea-level flux (§2.1) as a momentum spectrum | BESS-TeV 2002 (Haino et al. 2004) |
| V3 | Integral intensity, plane rate, mean energy, angular exponent | PDG 2022 §30.3.1; Ludwig et al. 2019 (surface) |
| V4 | Flux × range: vertical intensity under 138 m w.e. | Ludwig et al. 2019 (Felsenkeller), muography sanity check |
| V5 | Footprint R86 and depth D86 (§4.3) | Köhli et al. 2015 statements |
| V6 | Calibration θ(N/N₀) (§4.2) | Zreda et al. 2012: not checkable without pointwise data |

The golden data of the test scenes (`tests/golden/`, `tools/make_golden.py`) are derived from these validated
models; the report summarises them, including the effect of people near a pod.
