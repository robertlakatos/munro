# BESS-TeV sea-level muon spectrum (Haino et al. 2004)

- **Citation:** S. Haino et al. (BESS collaboration), "Measurements of primary and atmospheric cosmic-ray spectra
  with the BESS-TeV spectrometer", Phys. Lett. B 594 (2004) 35–46, doi:10.1016/j.physletb.2004.05.019,
  arXiv:astro-ph/0403704v1, **Table 3** (atmospheric muon fluxes).
- **Terms:** © Elsevier; the arXiv version carries arXiv's licence to arXiv only ("assumed-1991-2003"), which
  grants no redistribution. The table is therefore **not committed**; only the download script and checksums
  are (task card T10, deliverable 1; QUESTIONS.md Q42).
- **How obtained:** `physics/validation/reference_data.py fetch` downloads the PDF from
  `https://arxiv.org/pdf/astro-ph/0403704v1`, converts it with `pdftotext -layout` (poppler-utils) and parses the
  65 rows of Table 3 into a CSV in the cache (`$MUNRO_REFERENCE_CACHE/bess_tev_2004/`).
  - PDF SHA-256: `0454411ac9cbcf4d4eeb4a9ef5dcedc4aceb7e32884003d588eb20cea89dc0e6`
  - extracted CSV SHA-256: `db852fc78ff5749a227fad1a0f90259b1b58c08e6e1fce24c29090751a32603b`
    (checked always; if arXiv re-renders the PDF, the table must still extract to the same bytes).
  - Four rows (0.576, 1.31, 7.81 and 323 GeV/c) were compared with the PDF by eye.
- **Conditions:** Tsukuba, Japan, 30 m above sea level, vertical cut-off rigidity 11.4 GV, mean atmospheric depth
  1032.2 g/cm², October 2002. Zenith acceptance cos θ > 0.98 below 20 GV and cos θ > 0.90 above.
- **Columns and units:** `p_lo_gev_c`, `p_hi_gev_c` bin edges and `p_gev_c` mean momentum in GeV/c; `charge` `+`
  or `-`; `flux_m2_sr_s_gev_c`, `stat_…`, `sys_…` the differential flux and its statistical and systematic
  errors in m⁻² sr⁻¹ s⁻¹ (GeV/c)⁻¹.
- **Used by:** check V2 (sea-level momentum spectrum, μ⁺ + μ⁻).
