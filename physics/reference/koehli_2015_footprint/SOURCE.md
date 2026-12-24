# Cosmic-ray neutron footprint statements (Köhli et al. 2015)

- **Citation:** M. Köhli, M. Schrön, M. Zreda, U. Schmidt, P. Dietrich, S. Zacharias, "Footprint characteristics
  revised for field-scale soil moisture monitoring with cosmic-ray neutrons", Water Resour. Res. 51 (2015)
  5772–5790, doi:10.1002/2015WR017169; read as arXiv:1602.04469v1 (accepted-manuscript draft).
- **Terms:** arXiv non-exclusive distribution licence; © 2015 American Geophysical Union. Only stated numbers are
  recorded, with this citation.
- **Nature:** results of the authors' URANOS neutron-transport simulations, not measurements. The emulator's
  footprint model (Schrön et al. 2017, `docs/physics_models.md` §4.3) revises the same authors' functions, so these
  checks test consistency with the published statements rather than agreement with nature. The paper's numerical
  R86 matrix (supplement) was not available.
- **How obtained:** read from the arXiv text (T10 research notes); copied by hand into `values.json`.
- **Values and units:** R86 in m at sea level, bare soil, unless stated; humidity h in g/m³, soil moisture θ in
  m³/m³; D86 in cm. Total stated uncertainty of R86: 4–6 %.
  - R86 = 240 m for bare soil and purely dry conditions (Conclusions 1);
  - R86 ≈ 210 m for θ = 5 % and h = 5 g/m³ (Fig. 9 caption);
  - R86 = 168–220 m for θ = 1–30 % at h = 10 g/m³ (Sect. 4.6, coastal-transect simulation);
  - 10 m decrease of R86 per 4–6 g/m³ of humidity (Sect. 4.1);
  - ≈ 20 % larger at ≈ 800 mbar than at sea level (Sect. 4.3);
  - ≈ 20 % smaller for crops of 2 m height in dry soils (Sect. 4.3);
  - D86 = 83 cm below the sensor and 46 cm at 300 m for dry soil (θ ≈ 1 %); 15 cm below the sensor for wet soil
    (Sect. 4.4).
- **Used by:** checks V5.1–V5.8.
