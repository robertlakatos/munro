# COSMOS calibration function and field validation (Zreda et al. 2012)

- **Citation:** M. Zreda, W.J. Shuttleworth, X. Zeng, C. Zweck, D. Desilets, T. Franz, R. Rosolem, "COSMOS: the
  COsmic-ray Soil Moisture Observing System", Hydrol. Earth Syst. Sci. 16 (2012) 4079–4099,
  doi:10.5194/hess-16-4079-2012 (Eq. 4, Sect. 2.6.3, Fig. 7).
- **Terms:** CC BY 3.0.
- **How obtained:** read from the paper (T10 research notes); copied by hand into `values.json`.
- **Values and units:** calibration constants a0 = 0.0808, a1 = 0.372, a2 = 0.115 (Desilets et al. 2010, as
  restated), valid above 0.02 kg/kg. At the San Pedro site nine sets of 27–108 soil samples agreed with the
  neutron-derived soil moisture (0.02–0.37 m³/m³) to a mean absolute difference of 0.013 m³/m³.
- **Limitation:** the nine sample/neutron pairs are shown only in Fig. 7, not tabulated, and no open pointwise
  calibration dataset was found. The calibration therefore cannot be validated here (check V6, QUESTIONS.md Q45);
  the constants are verified against the paper by the Lean vectors of T05.
