# Physics models v0

Status: T05 draft for review, 2026-12-23. This document is source of truth 5 (CLAUDE.md §2): the emulator code (T06, T09) must compute exactly what is written here. Every formula, constant and table states its source. Parameters still awaiting measurement are marked **`needs_measurement`**; the emulator logs them at start-up (CLAUDE.md §5 rule 5).

How the models are checked:

- **Verification** (the code computes the model): the Lean theorems in [`formal/Physics/`](../formal/Physics) prove the properties listed in §6 on real numbers. Lean `Float` versions in [`formal/MunroFormal/Phys/`](../formal/MunroFormal/Phys) generate the test vectors `tests/vectors/physics_*.json`, which the Python code must reproduce within the stated tolerance.
- **Validation** (the model agrees with nature): against independent reference data in T10, see [§6.1](#61-validation-against-reference-data-t10) and [`docs/validation/report.md`](validation/report.md).

Units follow spec §3: SI, with energy in GeV (`_gev`) or MeV (`_mev`) where marked. Areal density (opacity) is in kg/m². The PDG tables use g/cm²; 1 g/cm² = 10 kg/m².

## Contents

1. [Sources and how they were read](#1-sources-and-how-they-were-read)
2. [Muon source](#2-muon-source)
3. [Muon transport](#3-muon-transport)
4. [Neutron model](#4-neutron-model)
5. [Detector response (placeholders)](#5-detector-response-placeholders)
6. [Lean theorems and test vectors](#6-lean-theorems-and-test-vectors)
7. [References](#7-references)

## 1. Sources and how they were read

Every source was read in full text on 2026-12-23, except the inaccessible ones listed below. Numbers were copied from the text, not from memory (task card T05).

| Source | Access | Used for |
| --- | --- | --- |
| Guan et al. 2015, arXiv:1509.06176v1 | arXiv HTML full text | Sea-level muon flux, Eqs. 1–3 |
| Chirkin 2004, arXiv:hep-ph/0407078v1 | arXiv HTML full text | cos θ* parameters (Table 1), validity of the Gaisser formula |
| PDG 2024, review 34 "Passage of particles through matter" (rev. Aug. 2023) | PDF | Eqs. 34.15, 34.16, 34.39, 34.40; CSDA range |
| PDG 2022, review 30 "Cosmic rays", §30.3.1 | PDF | Sea-level intensity, cos²θ, mean energy, Eq. 30.4 |
| PDG 2022, review 30 "Cosmic rays", §30.3.2 | PDF (read 2026-12-26) | Electron and positron intensity at sea level (§3.6) |
| Mendonça et al. 2019, JGR Space Physics, post-print arXiv:1910.06187 | PDF full text (read 2026-12-26) | Barometric coefficients of muon detectors, Sect. 3.1 and Fig. 6 (§3.6) |
| PDG 2024, review 30 "Cosmic rays" | PDF | Checked: the 2024 edition no longer has the ground-level muon section, so the 2022 edition is cited |
| PDG 2024, lepton summary table | PDF | Muon cτ |
| PDG 2024 muon tables (Groom et al. 2001), `muE_*.txt` | Text files | dE/dX and CSDA range per material (§3.2) |
| CMS 2010, arXiv:1005.5332 | arXiv abstract | μ⁺/μ⁻ charge ratio |
| Zreda et al. 2012, HESS 16, 4079 (and its corrigendum, HESS 17, 1065) | PDF | Calibration function (Eq. 4), corrections (Eqs. 5–7), footprint and depth statements |
| Schrön et al. 2017, HESS 21, 5009 | PDF | W_r (Eq. 6), W_d (Eq. 4), Appendix A, Table A1 |
| Köhli et al. 2015, preprint arXiv:1602.04469v1 | arXiv PDF | Definition of R86 (Eqs. 1–2), units of the parameter functions (Appendix A), validity |
| Balco 2007, CRONUS-Earth Al-26/Be-10 calculator v2, MATLAB function reference, `skyline.m` (Eq. 74) | HTML full text (read 2026-12-25) | Share of the flux below a horizon angle, (sin θ)^3.3 (§4.8) |
| Dunne, Elmore and Muzikar 1999, Geomorphology 27, 3–11 | Abstract (read 2026-12-25) | Geometric shielding of spallation production; production proportional to the flux (§4.8) |
| Davies 2022, as published on antarcticglaciers.org, "Attenuation of cosmogenic nuclide particles" | HTML full text (read 2026-12-25) | Λ = 160 g/cm² in rock, range 121–170 g/cm², citing Gosse and Phillips 2001 and Balco et al. 2008 (§4.8) |

Not accessible:
- Desilets et al. 2010: the publisher returned HTTP 403.
- Rosolem et al. 2013: the publisher returned HTTP 403.
- Lynch and Dahl 1991: not attempted, because it is behind a paywall.
- Desilets and Zreda 2003: not attempted.
- Balco et al. 2008: the calculator documentation PDF returned HTTP 404; the paper is behind a paywall.
- Gosse and Phillips 2001: not attempted, because it is behind a paywall.
- Dunne et al. 1999: only the abstract page was reachable.

Their content is used only as restated in the accessible papers above, and each use says which paper it is restated in. See [QUESTIONS.md](../QUESTIONS.md) Q24.

Köhli et al. 2015 was read as the arXiv preprint (draft of 16 Feb 2016), not as the journal version. Its parameter table differs from the updated Table A1 of Schrön et al. 2017, so the model uses Schrön et al. 2017 (§4.3).

## 2. Muon source

### 2.1 Sea-level flux

**Model name:** `guan2015_sea_level` (value of `cosmic_ray.muon_generator`, spec §7). The 0.3.0 example value `ecomug_sea_level` is accepted as an alias for the same model; see Q19.

Differential intensity per energy and solid angle (Guan et al. 2015, Eq. 3, a modified Gaisser formula), with E in GeV:

```latex
\frac{dI_\mu}{dE_\mu\,d\Omega} = 0.14\left[\frac{E_\mu}{\mathrm{GeV}}\left(1+\frac{3.64\ \mathrm{GeV}}{E_\mu (\cos\theta^*)^{1.29}}\right)\right]^{-2.7}
\left[\frac{1}{1+\frac{1.1\,E_\mu\cos\theta^*}{115\ \mathrm{GeV}}}+\frac{0.054}{1+\frac{1.1\,E_\mu\cos\theta^*}{850\ \mathrm{GeV}}}\right]
```

Here θ is the zenith angle at the ground. θ* is the zenith angle at the muon's production point (Guan et al. 2015, Eq. 2, from Chirkin 2004):

```latex
\cos\theta^* = \sqrt{\frac{\cos^2\theta + P_1^2 + P_2(\cos\theta)^{P_3} + P_4(\cos\theta)^{P_5}}{1 + P_1^2 + P_2 + P_4}}
```

| Symbol | Value | Source |
| --- | --- | --- |
| P1 | 0.102573 | Chirkin 2004, Table 1 (cos θ* row, average deviation 0.20 %); also Guan et al. 2015, parameter table |
| P2 | −0.068287 | same |
| P3 | 0.958633 | same |
| P4 | 0.0407253 | same |
| P5 | 0.817285 | same |
| 0.14, 2.7, 1.1, 115 GeV, 0.054, 850 GeV | | Gaisser formula, Guan et al. 2015, Eq. 1; PDG 2022 Eq. 30.4 |
| 3.64 GeV, 1.29 | | Guan et al. 2015, Eq. 3, "obtained from the fit" |

- **Units:** Guan et al. state the flux "in units of cm⁻² s⁻¹ sr⁻¹" with E in GeV. Since the left-hand side is per energy, the unit is cm⁻² s⁻¹ sr⁻¹ GeV⁻¹, which matches Chirkin's Eq. 1 and PDG Eq. 30.4. The emulator uses SI area units: `flux_m2_s_sr_gev = 1e4 × value`.
- **Energy variable:** E_μ is the *total* muon energy (QUESTION Q18). The transport tables use kinetic energy T = E − m_μc², with m_μ = 105.65839 MeV as in the headers of the PDG muon tables.
- **Validity:** the unmodified Gaisser formula holds only for θ < 70° and E_μ > 100/cos θ GeV (Guan et al. 2015, Sect. 1; PDG 2022 §30.3.1). Guan et al. state that Eq. 3 "extends the range of applicability to all zenith angles and lower energies" and "matches the experimental results fairly well", but give no numeric range or accuracy. The model is applied over the configured range `cosmic_ray.muon_energy_min_gev`–`muon_energy_max_gev` (default 0.1–1000 GeV) and θ ≤ `muon_theta_max_deg` (at most 89°). Above 70° the model is **not validated**; T10 compares it with the BESS-TeV spectrum from 0.58 to 404 GeV/c near the vertical (§6.1).
- **Plausibility (not validation):** with the formula above, the vertical intensity above 1 GeV is 60.5 m⁻² s⁻¹ sr⁻¹ (vector `physics_muon_flux.json`, group `intensity`). PDG 2022 §30.3.1 gives "≈ 70 m⁻² s⁻¹ sr⁻¹ … with recent measurements favoring a lower normalization by 10–15 %". The rate through a horizontal plane is 134 m⁻² s⁻¹ = 0.81 cm⁻² min⁻¹ for 0.1–1000 GeV and θ ≤ 80°; PDG gives "I ≈ 1 cm⁻² min⁻¹ for horizontal detectors".

### 2.2 Altitude, latitude and solar activity

Guan et al. 2015 is a sea-level parametrisation. It contains nothing about altitude, latitude, geomagnetic cut-off or the charge ratio.

- **v0 choice:** the flux is used unchanged at every site. `site.altitude_m` and `site.latitude_deg` are read but not applied to muons; see Q20. The default site, 150 m above sea level at 47.5° N, is close to the conditions of the fitted data. Muons need ≈ 2 GeV to cross the atmosphere (PDG 2022 §30.3.1), so they depend far less on geomagnetic cut-off and altitude than the neutrons of §4.
- `cosmic_ray.intensity_scale` scales only the neutron rate (§4.4). The size of Forbush decreases in the muon flux is not stated in the sources read here. Applying the neutron scale to muons would be invented physics.
- A site normalisation factor for the muon flux is **`needs_measurement`**. It comes from an open-sky calibration run (T10).

### 2.3 Charge ratio

μ⁺/μ⁻ = R = 1.2766. This is the CMS measurement at the surface, 1.2766 ± 0.0032 (stat.) ± 0.0032 (syst.), "independent of the muon momentum, below 100 GeV/c", measured from 5 GeV/c (CMS 2010). Each generated muon is positive with probability R/(1 + R). Below 5 GeV/c and above 100 GeV/c the constant is an extrapolation. The charge has no effect on transport in v0: the energy loss of the muon tables is charge-independent, and the magnetic fields in the scene are neglected (§3.6).

### 2.4 Event generation

Muons cross a horizontal plane of area A. The number crossing it per unit time is

```latex
\dot N = A \int_{E_{lo}}^{E_{max}}\!\int_0^{2\pi}\!\!\int_0^{\theta_{max}} \frac{dI}{dE\,d\Omega}(E,\theta)\,\cos\theta\,\sin\theta\;d\theta\,d\varphi\,dE ,
```

where the cos θ is the projection onto the horizontal plane and E_lo = max(`muon_energy_min_gev`, m_μc²), because E is the total energy (Q18, Q29).

**Generation plane (Q32).** The sea-level flux is the same on every horizontal plane above the scene, so a line can be generated on any horizontal plane it crosses. T06 therefore generates at the detector instead of above the scene:
- The plane is horizontal and passes through the highest corner of the active volume of the top tracker plane (plane 2) in `map`.
- Its rectangle is aligned with the pod's heading. It covers the horizontal projection of that volume, enlarged on every side by the volume's height in `map` times tan θ_max. Every line with θ ≤ θ_max that crosses the top plane's active volume therefore crosses the rectangle.
- Each line is traced **upward** from the plane through the scene to the top of the scene's bounding box. The scene contains the static solids plus the pod asset (spec §4) placed at every capsule pose, so pods shield each other and a pod's own shell is part of its path. Gaps between solids are filled with air (§3.2).
- **Every generated muon is traced, slowed down to the top face of the tracker and scattered (§3.4) before the 3-plane test** (model 0.5.0, T16). Scattering carries muons out of the tracker's acceptance and others into it. Model 0.4.0 and earlier tested the acceptance on the unscattered line and scattered only the accepted muons, so the muons scattered in were missing. That lowered the event rate under a wide concrete slab by 2.5 %, 2.7 % and 3.4 % (± 0.6 %) for 0.3, 0.4 and 0.8 m (`python/cosmic_emulator/tests/test_scatter_acceptance.py`), and biased the counts per direction by an amount that depends on the thickness.
- Scattering turns a line about its point on the generation plane. Every line that crosses the top and the bottom plane has a zenith angle of at most 58.7° in the tracker frame, below θ_max, so the rectangle holds every muon that scattering can carry into the acceptance. For a pod tilted so far that this no longer holds (more than about 28°), the margin uses the largest zenith angle of such a line instead of θ_max. A test checks the corner pairs of the two planes, which bound every such line.
- No line is skipped before transport: no prefilter is used, so none can bias the rate.

**Sampling.** The joint density of (θ, E) is sampled by exact rejection, using the proposal of §2.5:
1. θ drawn by inverse CDF from the density ∝ cosⁿθ sin θ on [0, θ_max], with n = 3: the cos²θ intensity of PDG 2022 §30.3.1 times cos θ.
2. u = ln E drawn from a piecewise-constant envelope of h(θ, u) = dI/dE dΩ(eᵘ, θ) eᵘ cos θ / cosⁿθ on the zenith bin of θ. The envelope has 96 θ bins × 192 ln E cells.
3. The pair is accepted with probability h(θ, u) G_j / (env_jk G_max). Here env_jk is the envelope on cell k of bin j, and G_j is its integral over u.
4. φ uniform on [0, 2π); charge as in §2.3; position uniform on the plane.

Steps 1–3 sample the joint density exactly. The energy integral J(θ) is evaluated by the rejection step itself, so it does not need to be tabulated.
- The envelope is the largest value of h at 5 points per cell edge, times a safety factor 1.05. The sampler raises an error if a sample exceeds it, i.e. it fails loudly instead of biasing.
- The acceptance is ≈ 92 % for the defaults.
- The number of muons per step is Poisson with mean Ṅ times the exposure time of the step. Their times are uniform in the exposure interval of the step.

**Random streams (spec §3, ADR-0006).** Every stream is keyed by (`rng_seed`, component, capsule id):
- `muon_source`: count, sampling, position and time;
- `muon_transport`: the scattering angles of §3.4;
- `muon_detector`: amplitudes and time jitter of §5.1.

### 2.5 Zenith-angle sampling

For n ≥ 0 and 0 < θ_max ≤ π/2 the proposal density on [0, θ_max] is

```latex
f(\theta) = \frac{(n+1)\cos^n\theta\,\sin\theta}{1-\cos^{n+1}\theta_{max}},\qquad
F(\theta) = \frac{1-\cos^{n+1}\theta}{1-\cos^{n+1}\theta_{max}},\qquad
F^{-1}(u) = \arccos\!\left[\left(1-u\,(1-\cos^{n+1}\theta_{max})\right)^{1/(n+1)}\right].
```

n = 2 is the cos²θ·sin θ intensity density named in the task card; n = 3 is the flux through a horizontal plane. Lean proves the following (§6):
- F is the integral of f;
- F⁻¹ inverts F;
- F⁻¹(U) with U uniform on [0, 1] has exactly the CDF F.

These are pure mathematics and need no physics source.

## 3. Muon transport

### 3.1 Opacity

The opacity of a path is ϱ = ∫ ρ(s) ds in kg/m². Scene meshes have a constant density per crossed segment, so the emulator computes ϱ = Σ ρᵢ Lᵢ, using the density of spec §6 and the path length Lᵢ between paired entry and exit points. The opacity reported in `MuonTruth.opacity_kg_m2` is this sum above the detector.

### 3.2 Continuous energy loss

The mean energy loss per opacity is (PDG 2024, review 34, Eq. 34.39):

```latex
\left\langle -\frac{dE}{dX}\right\rangle = a(E) + b(E)\,E ,
```

Here a(E) is the ionisation loss and b(E) is the sum of pair production, bremsstrahlung and photonuclear contributions. The model treats this mean loss as continuous, the continuous slowing-down approximation (CSDA). The range of a muon with kinetic energy T, and the minimum energy needed to cross ϱ, are

```latex
R(T) = \int_0^T \frac{dT'}{a(T') + b(T')\,T'} ,\qquad T_{min}(\varrho) = R^{-1}(\varrho) .
```

**Tables.** The model uses the CSDA range column of the PDG muon tables (Groom, Mokhov and Striganov 2001, 2024 files, with post-Born corrections to pair production). Columns are T in MeV and the CSDA range in g/cm²; rows run from 1 MeV to 10⁹ MeV.
- The files state "Results below 10 MeV are not dependable"; rows below 10 MeV are not used.
- The tables are **not committed** to the repository. T06 downloads them from `https://pdg.lbl.gov/2024/AtomicNuclearProperties/MUE/` and checks the SHA-256 checksums below; see Q27.
- The resulting HDF5 tables carry provenance `reference_data`.

| materialId (spec §6) | PDG file | SHA-256 (2024 file) | Note |
| --- | --- | --- | --- |
| `air` | `muE_air_dry_1_atm.txt` | `10a3e0117087e3ca3bb942caceeccaa0cf5684f4ee2ca9171bf2d8731fe1af57` | |
| `water` | `muE_water_liquid.txt` | `2cebc6a422ad9f8fa90b0e06a2e3c6e9ae68c2ecbe49d0717f85514b698599c2` | |
| `concrete` | `muE_shielding_concrete.txt` | `03a9d6194aa8812256c2b399583d641eff6bf5e695c79a6676587792519acb57` | |
| `standard_rock` | `muE_standard_rock.txt` | `a2b4e79d3e7e39d23ae302d5672793c7b429c970a74bf47780c276a94d69dc82` | |
| `steel` | `muE_iron_Fe.txt` | `8d92bef9bb26301ff81dd43473c5f90c7b202d32f421a551151196820a56ab4b` | proxy (Q26) |
| `aluminium` | `muE_aluminum_Al.txt` | `8875f4af5c9177e45ff419d90c3f98f5e029a0174446d315b310d88c76f268d1` | |
| `lead` | `muE_lead_Pb.txt` | `9e2b538859da1e055e81d250f45f70fb74ab1c2621a20986e57ca299c55f4bfc` | |
| `polystyrene_scintillator` | `muE_polystyrene.txt` | `b73a6bde692ae081939f6b274c43a3e09cf422d23edf303353385a55252e65c4` | |
| `hdpe` | `muE_polyethylene.txt` | `6b9ded41f2bb001c07cac0fa27088708219de80ae8c12e07104c78464a50fc9d` | |
| `polycarbonate` | `muE_polycarbonate_Lexan.txt` | `7e4ac5877dc9b6b75ef0a887dc713099873e458632eb4aed3c6590a7eeabc3a5` | |
| `fr4_pcb` | `muE_G10.txt` | `ec005e651ab4b5ba957d658d086dad7c97cce563065092c0230a0df05f9c1b7b` | proxy (Q26) |
| `rubber` | `muE_rubber_natural.txt` | `5ff4bd219a4c9111d0cae3e20136eb59ccb962afcd5b191e14a771b93d0145a5` | |
| `lif_zns_scintillator` | `muE_lithium_fluoride_LiF.txt` | `c12f31165d38d7b2849b64678d4e482c6aec6b5deaccd124b05d54c947159e24` | proxy, Z/A-scaled (Q26) |
| `soil_dry` | `muE_standard_rock.txt` | as above | proxy, Z/A-scaled (Q26) |
| `lifepo4_battery` | `muE_standard_rock.txt` | as above | proxy, Z/A-scaled (Q26) |

**Proxies (Q26).** A material without its own PDG file uses the range table of its proxy. The range is scaled by (Z/A)_proxy / (Z/A)_material, the leading dependence of the ionisation loss in the Bethe equation (PDG 2024, Eq. 34.5, which is proportional to Z/A). This is an estimate and is marked as such in the table metadata. Mass stopping power and range per unit mass hardly depend on density, apart from the density effect, so a `cosmic:density_kg_m3` override changes only ϱ, not the table.

**Interpolation.** R(T) is piecewise linear in (ln T, ln R) between table rows.
- Below the first row used (T₀ = 10 MeV) it is the straight line R = R₀ T / T₀ through the origin. This affects only T < 10 MeV, i.e. less than 1 g/cm² of rock.
- Above the last row it is undefined, and the emulator raises an error.

T_min(ϱ) is the exact inverse: piecewise linear in (ln R, ln T). Vector `physics_muon_energy_loss.json` (groups `table_range`, `table_energy_min`) fixes the scheme with the 10 MeV–10 TeV decade rows of standard rock and water.

**Several materials.** A path crosses segments k = 1…m from the top of the scene down to the detector. The kinetic energy a muon needs at the top is computed upwards from the detector threshold T_det:

```latex
T_{m+1} = T_{det},\qquad T_k = R_k^{-1}\!\left(R_k(T_{k+1}) + \varrho_k\right),\qquad T_{min} = T_1 .
```

The muon reaches the detector if T ≥ T_min at the top. The energy it arrives with is the same recursion run forwards: T ← R_k⁻¹(R_k(T) − ϱ_k), and the muon has stopped if the argument becomes negative.

**Closed form for constant a and b** (cross-check and test vectors only):

```latex
E(X) = \left(E_0+\frac{a}{b}\right)e^{-bX}-\frac{a}{b},\qquad
E_{min}(\varrho) = \frac{a}{b}\left(e^{b\varrho}-1\right),\qquad
x_0 = \frac{1}{b}\ln\!\left(1+\frac{E_0}{E_{\mu c}}\right),\ E_{\mu c}=\frac{a}{b}
```

The last formula is PDG Eq. 34.40.

**Detector threshold.** T_det is the kinetic energy needed at the top face of the tracker to reach the bottom plane (plane 0). It is the energy needed to cross:
- the scintillator layers and support plates of planes 2 and 1;
- the air gaps between the planes.

This column is 0.300 m thick (spec §4). `muon_detector.energy_threshold_table` stores the column (material and thickness per layer) next to the range tables, with a hash of the tracker geometry that is checked on load. For a track at angle α to the tracker axis, T06 runs the recursion above through the column with path lengths L/|cos α|. The pod's shell above the top face is not part of this column: it is scene geometry and enters through the traced path (§2.4).

### 3.3 Survival probability

For one direction, the fraction of the open-sky flux that reaches the detector through opacity ϱ is

```latex
P(\varrho) = \frac{\int_{E_{min}(\varrho)}^{E_{max}} \frac{dI}{dE\,d\Omega}\,dE}{\int_{E_{min}(0)}^{E_{max}} \frac{dI}{dE\,d\Omega}\,dE},
```

where E_min(0) is the detector threshold. It is used for expected rates and response tables. Event-level emulation compares each muon's energy with T_min (§3.2).

### 3.4 Multiple scattering

The rms of the projected scattering angle is given by the Highland formula (PDG 2024, Eqs. 34.15–34.16, after Lynch and Dahl 1991), with charge z = 1 and the thickness t = x/X₀ in radiation lengths:

```latex
\theta_0 = \frac{13.6\ \mathrm{MeV}}{\beta c p}\,\sqrt{t}\,\left[1 + 0.038\,\ln\!\left(\frac{t}{\beta^2}\right)\right],
\qquad \theta_{space}^{rms} = \sqrt{2}\,\theta_0 .
```

- **Statements of the source:**
  - it is a Gaussian approximation for the central 98 % of the projected angular distribution;
  - it "takes into account the p and z dependence quite well at small Z, but for large Z and small x the β-dependence is not well represented";
  - for several layers, adding the θ₀ of each layer in quadrature "is incorrect … the result is systematically too small"; Eq. 34.16 should be applied once with x and X₀ of the combined scatterer.

  The 2024 (and 2020) edition gives no numeric validity range; see Q25.
- **Domain:** the bracket is positive only for t/β² > e^{−1/0.038} ≈ 3.9·10⁻¹². Below that the model sets θ₀ = 0. Lean proves that θ₀ is positive and strictly increasing in t on the domain (§6).
- **Combined scatterer:** t = Σ Lᵢ/X₀,ᵢ, with X₀ from the material attributes (spec §6).
- **Changing momentum (own extension, validated in T10):** the momentum falls along the path. The model therefore replaces 1/(βp)² by its thickness-weighted mean Σ (tᵢ/t)/(βᵢpᵢ)², taken at the momentum in the middle of each segment. The logarithm is evaluated once with the total t and β at the detector. For constant momentum this is exactly Eq. 34.16.
- **Application:** at the detector the direction is turned by two independent Gaussian projected angles with rms θ₀, about two axes perpendicular to the track. Lateral displacement is neglected (§3.6). The scattered direction decides the 3-plane coincidence and the detector threshold along the track (§2.4, §3.2): every muon that reaches the top face is scattered, whether or not its unscattered line would cross the three planes.

### 3.5 Kinematics

E = T + m_μc², p c = √(E² − m_μ²c⁴), β = pc/E, with m_μc² = 105.65839 MeV (header of the PDG muon tables; the PDG 2024 lepton summary gives 105.6583755 MeV).

### 3.6 Neglected effects and the validity limit

The transport is valid for opacities up to **ϱ_max = 4.0·10⁵ kg/m²** (≈ 400 m water equivalent). In standard rock that is the CSDA range of a muon of ≈ 100 GeV: the PDG table gives 4.084·10⁴ g/cm² at T = 100 GeV. The scenes of Milestone 1 (bridges, slabs, buildings) stay far below this limit. The emulator warns when a path exceeds ϱ_max.

| Neglected effect | Why acceptable up to ϱ_max |
| --- | --- |
| **Stochastic (radiative) energy-loss fluctuations.** The model uses the mean loss; PDG §34.6 notes that radiative processes have "large energy fluctuations" and that the continuous treatment becomes "inadequate" where they dominate. | Radiative processes dominate only above the muon critical energy: E_μc = 693 GeV for standard rock, 700 GeV for concrete and 1029 GeV for water (rows "Muon critical energy" of the PDG tables). In standard rock the radiative share of the mean loss is 0.85 % at 10 GeV (0.01861 of 2.188 MeV cm²/g) and 11 % at 100 GeV (0.3028 of 2.747). Fluctuations can affect at most that share, so E_min is dominated by the continuous ionisation loss up to ϱ_max. A quantitative check against a Monte Carlo transport code (PROPOSAL, offline only) is part of T10. |
| **Range straggling** (fluctuations of the ionisation loss). | Not quantified in the sources read here. It smears E_min for muons that stop near the detector. T10 checks the effect on the counted rate. |
| **Decay in flight.** | cτ = 658.6384 m (PDG 2024). The mean decay length is (p/m_μc) cτ, at least 1.1 km at T = 0.1 GeV (p/m = 1.67). The sea-level flux already contains the decays in the atmosphere. Inside the scene, the decay probability over a path L in air is 1 − exp(−L m_μ c /(p cτ)) < 1 % for L ≤ 10 m at T ≥ 0.1 GeV. Muons that stop in matter are counted as absorbed. Their decay electrons are not simulated. |
| **Secondary particles** (δ-electrons, showers from radiative losses, decay electrons, photonuclear hadrons). | Their energy share is the radiative share above. Extra hits in the tracker from δ-electrons are a detector effect for T10 and the measured response (§5). |
| **Lateral displacement by multiple scattering.** | With a detector ≈ 0.3 m below thin overburdens, the displacement is small against the 25 mm bar pitch only for thin paths. It is neglected in v0, and the angle is applied at the detector entry. T10 checks against a full Monte Carlo. |
| **Magnetic fields and charge-dependent effects.** | The geomagnetic field over a scene of ≤ 1 km bends a GeV muon by a negligible angle. Chirkin 2004, Sect. 5, found the effect of a 50 nT field on the fitted fluxes "negligible". No magnetised materials are in the library. |
| **Energy loss in air below the source plane.** | Included: air is an ordinary material in §3.2, with ρ = 1.205 kg/m³, about 0.24 MeV per metre. |
| **Electron and positron background.** PDG 2022 §30.3.2: "The integral vertical intensity of electrons plus positrons is very approximately 30, 6, and 0.2 m⁻² s⁻¹ sr⁻¹ above 10, 100, and 1000 MeV respectively", and "Muon decay is the dominant source of low-energy electrons at sea level"; the vertical muon intensity above 1 GeV/c is ≈ 70 m⁻² s⁻¹ sr⁻¹ (§30.3.1). | **Not modelled, and not negligible in open sky.** Above 100 MeV the e± intensity is ≈ 9 % of the muon intensity near the vertical, enough to cross the three planes (≈ 0.3 m of tracker). Electrons shower in material (X₀ of concrete 0.1155 m, spec §6), so the soft component from the sky is largely absorbed under a slab; electrons from muon decay and knock-on electrons produced in the slab itself remain. The PDG states that the numbers "depend sensitively on altitude". Its share in the event rate of the prototype must be measured (open sky against under a slab); until then the emulator's open-sky rate lacks this background and its rate under structures is closer to the truth than in open sky. |
| **Barometric effect on muons.** Mendonça et al. 2019 (Global Muon Detector Network, muons above 300 MeV, Sect. 3.1, Fig. 6): average barometric coefficients "around -0.16 and -0.15 %/hPa" at Hobart and "between -0.15 and -0.10 %/hPa" at Nagoya, Kuwait and São Martinho da Serra; they also measure a temperature effect of the upper atmosphere. | **Not modelled.** The muon rate does not depend on `environment.pressure_pa`, which acts only on neutrons (§4.4). A pressure change of 10 hPa changes the muon rate by 1.0–1.6 %. Measurements spread over weather changes must therefore be corrected with the measured pressure before positions are compared. In the emulator every position sees the same flux, so its maps contain no pressure error. The coefficient depends on the site, the energy threshold and the zenith angle (Mendonça et al. 2019); a value for the prototype is `needs_measurement`. |
| **Flux below 0.58 GeV/c.** T10 validated the flux against BESS-TeV only from 0.58 to 404 GeV/c (§6.1). Below that the model (§2.1) extends Guan et al. 2015 Eq. 3 down to `muon_energy_min_gev`, without a numeric accuracy stated by the source. | **Not validated.** Of the muons crossing the generation plane (θ ≤ 80°, E ≥ 0.1 GeV), 15 % have p < 0.58 GeV/c. They give 16 % of the open-sky events, 11 % under 0.3 m and 3 % under 0.8 m of concrete (own calculation with the model and the scatter-first chain of T16). An error of the low-momentum flux therefore changes absolute rates and transmissions under thin overburdens by up to a few per cent, and less under thick ones. A low-momentum reference spectrum is still to be found (T10 follow-up). |

## 4. Neutron model

The neutron mode uses the standard empirical response of cosmic-ray neutron sensing (CRNS) from the literature. It uses **no neutron transport code** (ADR-0005).

### 4.1 Expected count rate

The expected count rate of one neutron module, before Poisson sampling (published in `NeutronTruth.expected_rate_hz`), is

```latex
\dot N = \frac{N_0}{3600\ \mathrm{s/h}}\; g\!\left(\theta_g^{eff}\right)\; f_P(P)\; f_v(\rho_v)\; f_I(I)\; f_h(z_d) ,
```

| Symbol | Meaning | Source in this document |
| --- | --- | --- |
| N₀ | `neutron.n0_counts_per_hour`, calibration parameter of the detector (**`needs_measurement`**) | §4.2 |
| g | calibration function N/N₀ | §4.2 |
| θ_g^eff | footprint-weighted gravimetric water equivalent | §4.3 |
| f_P, f_v, f_I | pressure, water-vapour and incoming-intensity factors (forward direction) | §4.4 |
| f_h | detector-height factor, 1 in v0 (**`needs_measurement`**) | §4.5 |

Pulses are drawn as a Poisson process with this rate. The count and the pulse times come from the stream (`rng_seed`, `"neutron_counts"`, capsule id). The channel, amplitude and pulse-shape value of §5.2 come from (`rng_seed`, `"neutron_pulse_shape"`, capsule id).

### 4.2 Calibration function

Desilets et al. (2010), Eq. A1, is quoted here as restated by Zreda et al. (2012), Eq. 4 and by Schrön et al. (2017), Eq. 1:

```latex
\theta = \frac{a_0}{N/N_0 - a_1} - a_2,\qquad a_0 = 0.0808,\ a_1 = 0.372,\ a_2 = 0.115 .
```

- **Meaning of θ:** θ is the *gravimetric* water equivalent in kg/kg. Schrön et al. 2017 call it the "gravimetric soil water equivalent"; Zreda et al. 2012 state that "the equation works only for moisture levels greater than 0.02 kg kg⁻¹".
- **Meaning of N₀:** Zreda et al. call N₀ "the neutron intensity in air above dry soil (obtained by calibration)".
- **Origin of the constants:** they come from neutron transport calculations (MCNPX) for silica soil (Zreda et al. 2012).

The emulator uses the forward form

```latex
g(\theta_g) = \frac{N}{N_0} = \frac{a_0}{\theta_g + a_2} + a_1 ,\qquad \theta_g = \theta_v\,\frac{\rho_w}{\rho_{bulk}} + \theta_{lw} ,
```

- θ_v is the volumetric water content of the soil-moisture raster (spec §6, m³/m³).
- ρ_bulk is `cosmic:soilBulkDensity_kg_m3`.
- θ_lw is `cosmic:latticeWater_kg_kg`.
- ρ_w = 1000 kg/m³, the density of liquid water in the PDG table header.

Lattice water enters θ because "neutrons are sensitive to all kinds of hydrogen in the footprint" (Schrön et al. 2017, Eq. 2). Organic carbon and biomass water are not modelled in v0.

- g(0) = a₀/a₂ + a₁ = 1.0746, so N₀ is the rate scale of the formula, not exactly the rate above perfectly dry soil.
- **Validity:** θ_g ≥ 0.02 kg/kg. Below that, the formula is still evaluated (it stays finite and monotone) and the emulator warns once.
- **Proven in Lean:** g is strictly decreasing, and it is the exact inverse of the published formula.

### 4.3 Footprint weighting

**Radial weighting function.** Schrön et al. (2017), Eq. 6 and Appendix A, extend Köhli et al. (2015). W_r(r) is the intensity of detected neutrons per unit distance r from the sensor: Köhli et al. 2015, Eq. 1, define N_R = ∫₀ᴿ W_r dr as the number of neutrons from within R.

```latex
W_r = \begin{cases}
\left(F_1 e^{-F_2 r^*} + F_3 e^{-F_4 r^*}\right)\left(1-e^{-F_0 r^*}\right), & 0 < r \le 1\ \mathrm{m}\\
F_1 e^{-F_2 r^*} + F_3 e^{-F_4 r^*}, & 1\ \mathrm{m} < r \le 50\ \mathrm{m}\\
F_5 e^{-F_6 r^*} + F_7 e^{-F_8 r^*}, & 50\ \mathrm{m} < r < 600\ \mathrm{m}
\end{cases}
```

The branches are selected by r and evaluated at the scaled distance r* = r / F_p / F_veg, exactly as printed. The parameter functions are those of Schrön et al. 2017, Appendix A. The units follow Köhli et al. 2015, Appendix A: air humidity h in g/m³ and soil moisture θ (volumetric) in m³/m³.

```text
F0 = p0
F1 = p0 (1 + p3 h) exp(-p1 θ) + p2 (1 + p5 h) - p4 θ
F2 = [ (p4 h - p0) exp(-p1 θ / (1 + p5 θ)) + p2 ] (1 + p3 h)
F3 = p0 (1 + p3 h) exp(-p1 θ) + p2 - p4 θ
F4 = p0 exp(-p1 θ) + p2 - p3 θ + p4 h
F5 = (p0 - p1 / (p2 θ + h - 0.13)) (p3 - θ) exp(-p4 θ) - p5 h θ + p6
F6 = p0 (h + p1) + p2 θ
F7 = [ p0 (1 - p6 h) exp(-p1 θ (1 - p4 h)) + p2 - p5 θ ] (2 + p3 h)
F8 = [ (p4 h - p0) exp(-p1 θ / (1 + p5 h + p6 θ)) + p2 ] (2 + p3 h)
F_p   = p0 / (p1 - exp(-p / 1013 mbar))                  air pressure p in hPa
F_veg = 1 - p0 (1 - exp(-p1 H_veg)) (1 + exp(-p2 θ))     vegetation height H_veg in m
D86   = (1/ϱ_bulk) (p0 + p1 (p2 + exp(-p3 r*)) (p4 + θ)/(p5 + θ))   cm, ϱ_bulk in g/cm³
```

Table A1 of Schrön et al. 2017, copied verbatim (columns p0…p6):

| | p0 | p1 | p2 | p3 | p4 | p5 | p6 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| F0 | 3.7 | | | | | | |
| F1 | 8735 | 22.689 | 11 720 | 0.00978 | 9306 | 0.003632 | |
| F2 | 0.027925 | 6.6577 | 0.028544 | 0.002455 | 6.851·10⁻⁵ | 12.2755 | |
| F3 | 247 970 | 23.289 | 374 655 | 0.00191 | 258 552 | | |
| F4 | 0.054818 | 21.032 | 0.6373 | 0.0791 | 5.425·10⁻⁴ | | |
| F5 | 39 006 | 15 002 330 | 2009.24 | 0.01181 | 3.146 | 16.7417 | 3727 |
| F6 | 6.031·10⁻⁵ | 98.5 | 0.0013826 | | | | |
| F7 | 11 747 | 55.033 | 4521 | 0.01998 | 0.00604 | 3347.4 | 0.00475 |
| F8 | 0.01543 | 13.29 | 0.01807 | 0.0011 | 8.81·10⁻⁵ | 0.0405 | 26.74 |
| F_p | 0.4922 | 0.86 | | | | | |
| F_veg | 0.17 | 0.41 | 9.25 | | | | |
| D86 | 8.321 | 0.14249 | 0.96655 | 0.01 | 20.0 | 0.0429 | |

- **Units of θ:** Schrön et al. 2017 state that their default unit is volumetric *percent*. However, Appendix A refers to Köhli et al. 2015, Appendix A, which gives "g/m³ and m³/m³", and the exponents (e.g. e^{−22.689 θ}) only make sense for θ as a fraction. The model uses m³/m³; see Q28.
- **Validity:**
  - Köhli et al. 2015 give the fit "for θ ≥ 2 %" and call r < 0.5 m "by definition an invalid range"; Schrön et al. 2017 add the 0–1 m branch.
  - D86 is valid for θ in 1–50 %.
  - No range is stated for h.
  - The generator checks that W_r > 0 for h = 0–25 g/m³, θ = 0.02–0.50 m³/m³ and r = 0.5–599 m, so the positivity premise of the Lean theorem holds on that domain.
  - Outside θ ∈ [0.02, 0.50] or h ∈ [0, 25] g/m³, the emulator clamps the parameters to the domain and warns.
- **Vegetation:** H_veg = 0 in v0, so F_veg = 1. Vegetation is not part of the scene schema.
- **Pressure:** p in F_p is the current `atmosphere.pressure_pa` / 100.

**Normalisation.** Eq. 6 ends at 600 m. The model normalises over this stated truncation:

```latex
w(r) = \frac{W_r(r)}{\int_0^{600\ \mathrm{m}} W_r\,dr},\qquad \int_0^{600\ \mathrm{m}} w\,dr = 1 .
```

Per area, the weight is w(r)/(2π r). Lean proves that w ≥ 0 and that it integrates to 1 (§6).

**Raster average.** Schrön et al. 2017, Sect. 2.3, compute the weighted average as Σ wᵢθᵢ / Σ wᵢ.
- Each raster cell i at horizontal distance rᵢ from the module gets the weight Wᵢ = ∫_cell W_r(r)/(2π r) dA, the per-area weight integrated over the cell. Cells beyond 600 m get no weight.
- The averaged moisture is θ_v^eff = Σ Wᵢ θ_v,ᵢ / Σ Wᵢ, with `cosmic:soilMoistureDefault` outside the raster.
- T06 computes the Wᵢ by quadrature in polar coordinates around the module. The radial quadrature uses Simpson nodes in r per branch of Eq. 6: 32, 392 and 1100 intervals on 0–1 m, 1–50 m and 50–600 m. These are crossed with 256 equally spaced azimuths.
  - Every node takes the moisture of the raster cell it falls in, or the default outside the raster.
  - Summing the node weights per cell gives Wᵢ. Their total matches the analytical normalisation to better than 10⁻⁹ relative.
  - The nodes are densest near the detector, where W_r/(2πr) changes fastest.
- Since W_r depends on θ itself, the average is iterated as in Schrön et al. 2017, Sect. 2.3:
  1. start with the plain average;
  2. evaluate W_r(h, θ^eff);
  3. repeat until |Δθ^eff| < 10⁻⁶ m³/m³, or for at most 20 iterations.

  This is deterministic.
- Lean proves that the weights sum to 1 and that θ_v^eff lies between the smallest and largest cell value.
- The result is published in `NeutronTruth.footprint_soil_moisture`.

**Footprint radius.** Köhli et al. 2015, Eq. 2, define R86 by ∫₀^R86 W_r dr = 0.86 ∫₀^∞ W_r dr. The model uses the truncated integral up to 600 m and publishes the result in `NeutronTruth.footprint_radius_m`. Values from the vectors (sea level, no vegetation) range from 214 m (h = 0, θ = 0.02) to 97 m (h = 25 g/m³, θ = 0.40). For comparison:
- Köhli et al. 2015, with their earlier parameters, report 240 m for "bare soil and purely dry conditions at sea level" and 130 m for tropical conditions.
- Zreda et al. 2012 give a footprint diameter of ≈ 660 m with the older model.

T10 compares the values.

**Depth.** Schrön et al. 2017, Eq. 4, weight depth with W_d = exp(−2d/D86). The v0 raster carries one value per cell, uniform with depth, so the depth weights cancel in the average. D86 is still specified, and has vectors, for later profile rasters.

### 4.4 Correction factors

Zreda et al. (2012), Sect. 3.3.2, give the corrections that a data pipeline applies to measured counts. The emulator applies the inverse, i.e. the forward effect on the expected rate. Each factor is 1 at reference conditions.

| Factor | Formula used | Source and parameters |
| --- | --- | --- |
| Pressure | f_P = exp((P₀ − P)/L) | Zreda et al. 2012, Eq. 5. P₀ = `site.reference_pressure_pa`, P = `atmosphere.pressure_pa`. L = 135 g/cm² × 10 × g_n = 13 239 Pa (g_n = 9.80665 m/s²). L = 135 g/cm² is the midpoint of "∼ 128 g cm⁻² at high latitudes and 142 g cm⁻² at the equator" (Desilets and Zreda 2003, cited by Zreda et al. 2012), **`needs_measurement`** for the site (Q21) |
| Water vapour | f_v = 1 / (1 + 0.0054 · (ρ_v − ρ_v,ref)) | Zreda et al. 2012, Eq. 6, with ρ_v in g/m³ ("details … will be published elsewhere", i.e. Rosolem et al. 2013, which could not be read). ρ_v = `atmosphere.absolute_humidity_g_m3`; ρ_v,ref = 0 g/m³, so N₀ refers to dry air (Q22) |
| Incoming intensity | f_I = I/I₀ = `cosmic_ray.intensity_scale` | Zreda et al. 2012, Eq. 7 (neutron-monitor ratio); the scale is defined relative to the reference, 1.0 = quiet sun (spec §7) |

**Direction of f_P.** Zreda et al. 2012, Sect. 2.1, state that the intensity "decreases by approximately a factor of two for each additional 100 hPa of pressure" and is "inversely proportional to changes in local barometric pressure". The forward factor must therefore fall with P. exp((P₀ − P)/L) does that, and with L = 13 239 Pa it gives a factor 2 per 9.2 kPa, consistent with the quoted halving per 100 hPa. The paper writes this same expression as the factor by which the *raw* count is *multiplied* to correct it, which has the opposite sign. The corrigendum (HESS 17, 1065, 2013) only swaps two figure captions. The model follows the physical statement; see Q21.

The ranges in Zreda et al. 2012 (Fig. 11, corrected captions) are: pressure factor 0.9–1.1, water vapour 0.99–1.07, intensity 0.95–1.05. Lean proves positivity, the value 1 at reference, and monotonicity of f_P and f_v.

### 4.5 Detector height

The spec indexes the neutron kernel by the height z_d of `<p>neutron_detector_link` above the ground over 0.1–1.5 m (spec §4 and §7, ADR-0004). None of the sources read here quantifies the dependence of count rate or footprint on detector height:
- Zreda et al. 2012 say only that "detector placement above the surface is critical";
- Schrön et al. 2017 name the height as a factor that was "irrelevant for the investigated sites";
- Köhli et al. 2015 simulated a detector layer at 2 m.

v0 therefore uses f_h(z_d) = 1, with the footprint independent of z_d on [0.1, 1.5] m: **`needs_measurement`** (Q23). Outside the range, z_d is clamped to the nearest end and the emulator warns once per pod.

### 4.6 Kernel table

`neutron.kernel_table` (HDF5, provenance `own_model`) stores, for T06 and T09:
- the normalised radial weight w(r) on a grid of r (0–600 m), humidity h (0–25 g/m³), soil moisture θ (0.02–0.50 m³/m³) and pressure (500–1100 hPa, the range of spec §7);
- R86 on the same axes;
- a height axis with the two points 0.1 m and 1.5 m, identical in v0 (§4.5), and linear interpolation between them.

Each attribute states the model version and the source of each parameter.

**Use (Q30, Q41).** Every backend evaluates w(r) and R86 directly from §4.3, so none of them needs the kernel table; a missing table only causes a warning at start-up. The emulator evaluates the model once per pose and reuses the result while the pod stands still. The Warp backend (T09) keeps this evaluation instead of interpolating the table, so that its event stream stays the reference's. T06 builds the table (`tools/build_tables.py`) and keeps it version-checked for later use, e.g. by the Isaac Sim extension.

### 4.7 Neglected effects

| Neglected effect | Comment |
| --- | --- |
| Neutron transport itself | Replaced by the empirical response (§4.2–4.3), by design (ADR-0005). |
| Buildings, roads, water bodies and the carrier near the pod | Since model 0.4.0 (T15), structures above the soil shield the flux that produces neutrons there (§4.8). Not modelled: neutrons produced, moderated or reflected in the structures themselves (hydrogen in concrete), the structures between the soil and the detector, roads and water bodies as neutron sources. Spec §1 already excludes the carrier and pod bodies. |
| Vegetation, snow, organic carbon, biomass water | Not in the scene schema; H_veg = 0 and θ_offset = θ_lw only. |
| Depth profile of soil moisture | The raster has one value per cell (§4.3). |
| Thermal neutrons, gamma background | See §5 (pulse-shape value). |
| Spatial variation of humidity and pressure | One value per scene, from the environment file. |

### 4.8 Shielding by structures above the soil

The fast neutrons counted by CRNS are produced in the soil by the high-energy nucleon flux from the sky. A structure above a soil point (a bridge deck, a roof) absorbs part of that flux, so the soil beneath it produces fewer neutrons. The model takes the treatment of geometric shielding from cosmogenic-nuclide dating, where the same spallation flux produces nuclides in rock:

- **Production follows the flux.** Dunne et al. (1999) assume "a decrease in the cosmic-ray flux will correspond proportionally to a decrease in the production rate" (abstract). This is the same multiplicative treatment as the incoming-intensity factor f_I of §4.4.
- **Angular distribution.** The flux per solid angle is I(e) ∝ sin^m(e) at elevation e, with m = 2.3. With dΩ = cos e de dφ, the share of the flux arriving below elevation e is sin^(m+1)(e). This is the (sin θ)^3.3 that Balco's CRONUS-Earth calculator uses for the horizon (`skyline.m`, Eq. 74).
- **Attenuation.** Through a solid of mass thickness X along the direction of arrival, the flux falls as exp(−X/Λ) with Λ = 160 g/cm² = 1600 kg/m², the attenuation length of spallation in rock. It is "usually taken to be a constant, at 160 g cm⁻²", with a range of 121–170 g/cm² for solid rock (Davies 2022, citing Gosse and Phillips 2001 and Balco et al. 2008, which were not read). Concrete, steel and water use the same Λ in g/cm² (Q58).

The local shielding factor of a soil point p is

```latex
S(p) = \frac{\int I(e)\, e^{-X(p,e,\varphi)/\Lambda}\, d\Omega}{\int I(e)\, d\Omega} \in (0, 1] .
```

- **Quadrature.** 16 elevation cells of equal flux share: edges e_j = arcsin((j/J)^(1/(m+1))), direction at the middle of each cell's share. These are combined with 32 equal azimuth sectors. Every direction carries the same share, so S is the mean of exp(−X/Λ). Against a 64 × 128 quadrature, S differs by at most 2.5 % (beside an abutment edge) and mostly by under 1 % at the story site. Under a wide horizontal slab it matches the analytic (m+1)∫ sin^m e cos e exp(−X₀/(Λ sin e)) de within 0.01 (test).
- **Raster.** X is the sum of ρ L over the scene's solids (air excluded: the atmosphere is in f_P). It comes from the same ray queries on every backend. S is tabulated at 1 m nodes over the solids' footprint plus 25 m and interpolated bilinearly; outside, S = 1. From the edge, a 6.8 m high deck appears below 15°, where 1.2 % of the flux arrives. Pods and the carrier are not shielding solids.
- **Footprint.** Each footprint node contributes in proportion to its S. The footprint moisture becomes θ_eff = Σ W S θ / Σ W S, and the expected rate of §4.1 is multiplied by the footprint mean F_S = Σ W S / Σ W. With S = 1 at every node both reduce exactly to the unshielded model, so scenes without structures near the footprint are unchanged.

| Point of the story site (`bridge_garage_park`) | S at Λ = 121 / 160 / 170 g/cm² |
| --- | --- |
| Under the deck (0.8 m concrete) | 0.36 / 0.43 / 0.45 |
| Under the garage roof (0.3 m) | 0.47 / 0.54 / 0.56 |
| Under deck and roof | 0.20 / 0.27 / 0.29 |

A pod under the bridge still counts the neutrons from the open soil around it, because the footprint is much larger than the bridge. The golden data of `bridge_underpass` fall by 21 % and those of `slab` by 10 %.

**Onboard use.** The moisture mapper (T15) knows the as-designed structures. It weights each cell by the design's S and divides the counts by the footprint mean of S (Q58).

## 5. Detector response (placeholders)

All parameters in this section are **`needs_measurement`** placeholders. They are stored in the metadata of `muon_detector.response_table` with provenance `own_model` and flag `needs_measurement`, and logged at start-up. The values below only make the emulator produce plausible data until the prototype is measured; they are not physics claims.

### 5.1 Muon tracker

- **Hit geometry:** a bar can fire when the track crosses its scintillator volume (spec §4: 0.325 × 0.025 × 0.010 m polystyrene bars, 13 per layer). The position resolution follows from the segmentation alone: 25 mm pitch / √12 ≈ 7.2 mm per plane (spec §4).
- **Amplitude:** `amplitude_pe` ~ Poisson(μ = Y · ℓ), with ℓ the path length in the bar in mm. Placeholder light yield Y = 2.0 pe/mm, i.e. ≈ 20 pe for a vertical crossing.
- **Efficiency:** a bar fires if amplitude ≥ threshold. Placeholder threshold 2.5 pe. There is no separate efficiency factor in v0.
- **Time:** `time_offset_ps` = time of flight from the top plane (path length / βc) plus Gaussian jitter. Placeholder jitter σ = 500 ps.
- **Coincidence:** an event is published if each of the 3 planes has at least one fired bar ("3-plane coincidence", spec §4).
- **Noise:** SiPM dark hits are not simulated in v0. Placeholder rate 0 Hz.

### 5.2 Neutron layers

- **Layer:** each detected neutron gives one pulse in channel 0 (lower layer) with placeholder probability 0.5, otherwise in channel 1.
- **Amplitude:** `amplitude_pe` ~ Gaussian with placeholder mean 100 pe and σ 30 pe, truncated at 0.
- **Pulse-shape value:** `psd_value` ~ Gaussian with placeholder mean 0.6 and σ 0.05 for neutron captures.
- **Gamma background:** placeholder rate 0 Hz in v0. When it is enabled, gamma pulses use psd ~ Gaussian with mean 0.2 and σ 0.05; separation is done downstream (spec §5).
- **Counts per neutron:** N₀ (§4.2) absorbs the detection efficiency, so one detected neutron gives exactly one pulse.

### 5.3 Housekeeping

`DetectorHousekeeping` is published once per simulated second per pod (Q34). Its fields are:
- temperature, pressure and absolute humidity copied from the environment file;
- `muon_rate_hz` and `neutron_rate_hz`: the published events and pulses since the last message, divided by the **exposure** time (simulated time × `time_acceleration`), so that they compare directly with physical rates;
- `relative_humidity` = NaN (not provided), because converting absolute to relative humidity needs a saturation vapour-pressure formula that has not been read from a source yet (Q31);
- `sipm_bias_v` = 0.0 V, a **`needs_measurement`** placeholder.

`NeutronTruth` is published at the same time.

### 5.4 IMU (ideal)

The emulator publishes `/<p>cosmic/imu` (spec §5) at 100 Hz of simulation time (Q36). The IMU is fixed to `<p>imu_link`, whose axes are those of the pod in v0. The readings are pure kinematics of the pod pose p(t), R(t) sampled at times t₀ < t₁ < t₂:
- **Orientation:** R(t₂) of `map → <p>imu_link`.
- **Angular velocity** in `<p>imu_link`: Δq = q(t₁)* ⊗ q(t₂) on the short arc, ω = axis(Δq) · angle(Δq) / (t₂ − t₁).
- **Linear acceleration:** the specific force f = R(t₂)ᵀ (a + g_n ẑ).
  - a is the non-uniform second difference of the `imu_link` origin, 2[(x₂ − x₁)/Δt₂ − (x₁ − x₀)/Δt₁]/(Δt₁ + Δt₂). It belongs to the middle sample, which gives a lag of half a sample.
  - g_n = 9.80665 m/s² is the standard acceleration of gravity, exact by definition.
  - A pod at rest therefore reads +g_n along its z axis.
- **Start-up:** with fewer than two (three) samples, the missing rate (acceleration) is zero.

Noise, bias, scale factor and misalignment are **`needs_measurement`** and not simulated. The covariances are published as zero, which `sensor_msgs/Imu` defines as "unknown".

## 6. Lean theorems and test vectors

The Lean proofs are in [`formal/Physics/`](../formal/Physics), use Mathlib (pinned in `formal/lake-manifest.json`), and pass the axiom audit. The theorem list with one sentence each is in [`formal/README.md`](../formal/README.md).

| Model | Lean file | What is proven |
| --- | --- | --- |
| Opacity (§3.1) | `Opacity.lean` | ∫ρ is additive over consecutive segments and non-negative; the segment sum is additive under concatenation and non-negative |
| Energy loss (§3.2) | `EnergyLoss.lean` | Closed form: solves dE/dX = −(a + bE), strictly decreasing, composes over segments, E(E_min(ϱ), ϱ) = 0, E_min strictly increasing, range(E_min(ϱ)) = ϱ. Table form: positive stopping power ⇒ strictly increasing range ⇒ strictly increasing E_min; energy along a path non-increasing; entry energy monotone |
| Survival (§3.3) | `Survival.lean` | Non-increasing in opacity, in [0, 1], equal to 1 at zero opacity |
| Zenith sampler (§2.5) | `Zenith.lean` | F = ∫ f; F(0) = 0, F(θ_max) = 1; F strictly increasing; F⁻¹ inverts F on both sides; P(F⁻¹(U) ≤ θ) = F(θ) |
| Highland (§3.4) | `Highland.lean` | θ₀ > 0 and strictly increasing in t on its domain |
| Footprint (§4.3) | `Footprint.lean` | w ≥ 0 and ∫₀^600 w = 1; Eq. 6 branches positive for positive amplitudes; discrete weights sum to 1; weighted mean within the cell range |
| Neutron response (§4.2, 4.4) | `Neutron.lean` | g strictly decreasing and the exact inverse of the published function; all correction factors positive and 1 at reference; f_P and f_v decreasing |
| Shielding (§4.8) | `Shielding.lean` | F(e) = sin^(m+1)(e) has the flux density (m+1) sin^m e cos e as its derivative, F(0) = 0, F(π/2) = 1, F monotone; F⁻¹ maps [0, 1] into [0, π/2] and inverts F, so each elevation cell carries 1/J; 0 < S ≤ 1, S = 1 without matter, S antitone in X; the footprint mean of factors in (0, 1] lies in (0, 1] |

Test vectors (owner T06, regenerated by `lake exe gen_vectors`; CI fails on any difference):
- `physics_muon_flux.json`
- `physics_zenith_sampler.json`
- `physics_muon_energy_loss.json`
- `physics_highland.json`
- `physics_neutron_calibration.json`
- `physics_neutron_corrections.json`
- `physics_neutron_footprint.json`
- `physics_neutron_shielding.json`

Each group states its formula and its tolerance. A value matches when |actual − expected| ≤ max(absolute, relative·|expected|).
- **Tolerances:** relative 10⁻¹² for direct formulas, 10⁻⁹ for integrals, roots and table interpolation.
- **Integrals:** computed with the composite Simpson rule. The generator checks that doubling the intervals changes the value by less than 10⁻¹¹ relative.
- **Edge cases covered:** θ = 0 and θ_max (including 90°); zero and very large opacity; a muon that stops; thicknesses below the Highland domain; dry (0) and saturated (0.5 m³/m³) soil; pressures of 50 000 and 110 000 Pa; humidity 0–50 g/m³; r = 0, 1, 50 and 600 m (branch ends).

What the proofs do **not** cover:
- the Float versions are mirrored from the real-number definitions by hand, term for term;
- the PDG tables and fitted constants are data, checked by the vectors and by T10;
- the own extension for changing momentum (§3.4).

### 6.1 Validation against reference data (T10)

`physics/validation/` compares the models with the references in `physics/reference/`, and `tools/validation_report.py` writes the results to [`docs/validation/report.md`](validation/report.md). Tolerances: Q43. Deviations: Q44.

| Model | Reference | Result |
| --- | --- | --- |
| Range tables (§3.2) | PDG rows; PDG 2022 Table 30.2 | rows exact; interpolation error < 0.45 % even leaving rows out; Table 30.2 within 3 % from 10 GeV to 1 TeV, +13 % at 10 TeV (CSDA vs average range; above the product range) |
| Flux (§2.1) | BESS-TeV 2002 spectrum (Haino et al. 2004) | −8 % to +15 % per bin from 0.58 to 404 GeV/c; 10–15 % high at 20–60 GeV/c |
| Flux (§2.1) | PDG 2022 §30.3.1; Ludwig et al. 2019 (surface) | vertical intensity above 1 GeV/c 60.4 m⁻² s⁻¹ sr⁻¹ (stated ≈ 70, recent measurements 10–15 % lower); n = 2.13 against 2.12 ± 0.07 |
| Flux × range | Ludwig et al. 2019, 138 m w.e. | 1.40 against 1.73 m⁻² s⁻¹ sr⁻¹ (−19 %, sanity check) |
| Footprint (§4.3) | Köhli et al. 2015 statements | R86 −2 % at h = 5 g/m³, θ = 0.05; humidity, pressure and vegetation effects within tolerance; smaller than stated for dry (−11 %) and wet (−23 %) soil at h = 10 g/m³; D86 within 2 % |
| Calibration (§4.2) | Zreda et al. 2012 | not checkable: no open pointwise data (Q45) |

The golden data of the test scenes (`tests/golden/`) are expected rates obtained by deterministic quadrature of these models; the emulator's Monte Carlo must reproduce them within 4σ.

## 7. References

- Balco, G. (2007). CRONUS-Earth Al-26/Be-10 exposure age calculator, MATLAB function reference, version 2, `skyline.m`. https://hess.ess.washington.edu/math/docs/al_be_v2/al_be_fctn_desc/node23.html
- Balco, G., Stone, J. O., Lifton, N. A. and Dunai, T. J. (2008). A complete and easily accessible means of calculating surface exposure ages or erosion rates from ¹⁰Be and ²⁶Al measurements. Quaternary Geochronology 3, 174–195. doi:10.1016/j.quageo.2007.12.001 *Not accessible; Λ used as restated by Davies 2022.*
- Chirkin, D. (2004). Fluxes of atmospheric leptons at 600 GeV – 60 TeV. arXiv:hep-ph/0407078. doi:10.48550/arXiv.hep-ph/0407078
- CMS Collaboration (2010). Measurement of the charge ratio of atmospheric muons with the CMS detector. Phys. Lett. B. arXiv:1005.5332. doi:10.1016/j.physletb.2010.07.033
- Davies, B. J. (2022). Cosmogenic nuclide dating. In: Treatise on Geomorphology, 2nd ed., Cryospheric Geomorphology, Elsevier, 249–280; as published on antarcticglaciers.org, "Attenuation of cosmogenic nuclide particles" (read 2026-12-25).
- Desilets, D., Zreda, M. and Ferré, T. (2010). Nature's neutron probe: Land surface hydrology at an elusive scale with cosmic rays. Water Resour. Res. 46, W11505. doi:10.1029/2009WR008726 (as cited by Zreda et al. 2012 and Schrön et al. 2017). *Not accessible; used as restated there.*
- Desilets, D. and Zreda, M. (2003). Spatial and temporal distribution of secondary cosmic-ray nucleon intensities and applications to in situ cosmogenic dating. Earth Planet. Sci. Lett. 206, 21–42 (as cited by Zreda et al. 2012). *Not read; the attenuation length range is used as restated by Zreda et al. 2012.*
- Dunne, A., Elmore, D. and Muzikar, P. (1999). Scaling factors for the rates of production of cosmogenic nuclides for geometric shielding and attenuation at depth on sloped surfaces. Geomorphology 27, 3–11. doi:10.1016/S0169-555X(98)00086-5 *Abstract only.*
- Gosse, J. C. and Phillips, F. M. (2001). Terrestrial in situ cosmogenic nuclides: theory and application. Quaternary Science Reviews 20, 1475–1560. doi:10.1016/S0277-3791(00)00171-2 *Not read; Λ used as restated by Davies 2022.*
- Groom, D. E., Mokhov, N. V. and Striganov, S. I. (2001). Muon stopping power and range tables 10 MeV–100 TeV. Atomic Data and Nuclear Data Tables 78, 183–356 (as cited by the PDG review, ref. 7). Tables as distributed by the PDG, 2024 files (§3.2).
- Guan, M., Chu, M.-C., Cao, J., Luk, K.-B. and Yang, C. (2015). A parametrization of the cosmic-ray muon flux at sea-level. arXiv:1509.06176 [hep-ex]. doi:10.48550/arXiv.1509.06176
- Haino, S. et al. (BESS collaboration) (2004). Measurements of primary and atmospheric cosmic-ray spectra with the BESS-TeV spectrometer. Phys. Lett. B 594, 35–46. doi:10.1016/j.physletb.2004.05.019, arXiv:astro-ph/0403704 (validation reference, T10).
- Köhli, M., Schrön, M., Zreda, M., Schmidt, U., Dietrich, P. and Zacharias, S. (2015). Footprint characteristics revised for field-scale soil moisture monitoring with cosmic-ray neutrons. Water Resour. Res. 51, 5772–5790. doi:10.1002/2015WR017169. Read as preprint arXiv:1602.04469v1.
- Ludwig, F., Wagner, L., Al-Abdullah, T., Barnaföldi, G. G., Bemmerer, D., Degering, D., Schmidt, K., Surányi, G., Szücs, T. and Zuber, K. (2019). The muon intensity in the Felsenkeller shallow underground laboratory. Astropart. Phys. 112, 24–34. doi:10.1016/j.astropartphys.2019.04.006, arXiv:1904.11501 (validation reference, T10).
- Lynch, G. R. and Dahl, O. I. (1991). Nucl. Instrum. Meth. B 58, 6 (as cited by the PDG review, ref. 40). *Not read; the formula is used as given by the PDG.*
- Mendonça, R. R. S., Wang, C., Braga, C. R., Echer, E., Dal Lago, A., Costa, J. E. R., Munakata, K., Li, H., Liu, Z., Raulin, J.-P., Kuwabara, T., Kozai, M., Kato, C., Rockenbach, M., Schuch, N. J., Al Jassar, H. K., Sharma, M. M., Tokumaru, M., Duldig, M. L., Humble, J. E., Evenson, P. and Sabbah, I. (2019). Analysis of cosmic rays' atmospheric effects and their relationships to cutoff rigidity and zenith angle using Global Muon Detector Network data. J. Geophys. Res. Space Physics. doi:10.1029/2019JA026651. Read as post-print, arXiv:1910.06187.
- Particle Data Group, R. L. Workman et al. (2022). Review of Particle Physics, review 30 "Cosmic rays". Prog. Theor. Exp. Phys. 2022, 083C01.
- Particle Data Group, S. Navas et al. (2024). Review of Particle Physics, review 34 "Passage of particles through matter" (D. E. Groom and S. R. Klein, revised August 2023) and lepton summary tables. Phys. Rev. D 110, 030001. doi:10.1103/PhysRevD.110.030001
- Rosolem, R. et al. (2013). J. Hydrometeorol., doi:10.1175/JHM-D-12-0120.1. *Not accessible (HTTP 403), and not cited in the papers read, so the bibliographic data are unverified; the coefficient is used as given by Zreda et al. 2012, Eq. 6.*
- Schrön, M., Köhli, M., Scheiffele, L., Iwema, J., Bogena, H. R., Lv, L., Martini, E., Baroni, G., Rosolem, R., Weimar, J., Mai, J., Cuntz, M., Rebmann, C., Oswald, S. E., Dietrich, P., Schmidt, U. and Zacharias, S. (2017). Improving calibration and validation of cosmic-ray neutron sensors in the light of spatial sensitivity. Hydrol. Earth Syst. Sci. 21, 5009–5030. doi:10.5194/hess-21-5009-2017
- Zreda, M., Shuttleworth, W. J., Zeng, X., Zweck, C., Desilets, D., Franz, T. and Rosolem, R. (2012). COSMOS: the COsmic-ray Soil Moisture Observing System. Hydrol. Earth Syst. Sci. 16, 4079–4099. doi:10.5194/hess-16-4079-2012. Corrigendum: Hydrol. Earth Syst. Sci. 17, 1065–1066 (2013), doi:10.5194/hess-17-1065-2013.
