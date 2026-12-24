# Reference datasets (T10)

Independent references for the models of `docs/physics_models.md`. Each directory has a `SOURCE.md` with the
citation, the terms of use, how the numbers were obtained and their units. The checks that use them are in
`physics/validation/`; `tools/validation_report.py` runs them and writes `docs/validation/report.md`.

| Dataset | Content | Kind | In the repository |
| --- | --- | --- | --- |
| [`pdg_muon_tables_2024`](pdg_muon_tables_2024/SOURCE.md) | Muon energy loss and CSDA range in water, concrete, standard rock | reference tables | download script + SHA-256 |
| [`bess_tev_2004`](bess_tev_2004/SOURCE.md) | Sea-level muon momentum spectrum (μ⁺, μ⁻), 0.6–400 GeV/c | measurement | download script + SHA-256 |
| [`pdg_2022_cosmic_rays`](pdg_2022_cosmic_rays/SOURCE.md) | Surface muon intensity, mean energy, cos²θ; muon range in standard rock (Table 30.2) | review values | `values.json` |
| [`felsenkeller_2019`](felsenkeller_2019/SOURCE.md) | Vertical muon intensity under 138 m w.e.; cosⁿθ exponents at the surface and underground | measurement (muography sanity check) | `values.json` |
| [`koehli_2015_footprint`](koehli_2015_footprint/SOURCE.md) | Neutron footprint radius R86 and penetration depth D86 statements | simulation results | `values.json` |
| [`zreda_2012_cosmos`](zreda_2012_cosmos/SOURCE.md) | Calibration function and its field validation statement | measurement summary | `values.json` |

**Redistribution (QUESTIONS.md Q42).** A dataset is committed only as the few published numbers the checks
need, with their citation, in `values.json`. Tables whose terms do not grant redistribution (the BESS-TeV table,
© Elsevier, arXiv licence to arXiv only) and tables that are large (the PDG muon tables) are not committed:
`physics/validation/reference_data.py fetch` downloads them into a cache and checks their SHA-256.

**No Geant4, PROPOSAL or OpenMC.** The optional offline cross-check of deliverable 3 of the task card was not
run; no reference here has provenance `cross_check` (Q46).
