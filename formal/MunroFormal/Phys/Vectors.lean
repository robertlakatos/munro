import MunroFormal.Json
import MunroFormal.Phys.Muon
import MunroFormal.Phys.Neutron
import MunroFormal.Phys.Shielding

/-!
# Physics test vectors

Builders for `tests/vectors/physics_*.json`. Every file has groups; each group states its formula,
its tolerance and its cases. A Python value `y` matches the expected value `x` when
`|y - x| ≤ max(absolute, relative · |x|)`. Inputs are given as the exact doubles the Lean code
used, so the Python side evaluates at the same points.

Tolerances (task card T05): direct formulas relative 1e-12; numerical integrals, roots and table
interpolation relative 1e-9. For integrals the generator checks that doubling the number of
Simpson intervals changes the value by less than 1e-11 relative, so the expected values are
accurate well inside the stated tolerance.
-/

namespace Munro.Phys.Vectors

open Munro.Json Munro.Phys

def piF : Float := 3.141592653589793
def degToRad (d : Float) : Float := d * piF / 180.0

def directRel : Float := 1e-12
def numericRel : Float := 1e-9
/-- Absolute floor for values that are exactly 0 or of order 1 near 0. -/
def directAbs : Float := 1e-15
/-- Required self-consistency of the quadrature (relative change on doubling the intervals). -/
def quadratureCheck : Float := 1e-11

def header (source description provenance : String) : List (String × J) :=
  [("generator", .str "lake exe gen_vectors"), ("source", .str source),
   ("description", .str description), ("provenance", .str provenance),
   ("match_rule", .str "|actual - expected| <= max(tolerance.absolute, tolerance.relative * |expected|)")]

def group (name formula : String) (rel abs : Float) (cases : List J) : J :=
  .obj [("name", .str name), ("formula", .str formula),
        ("tolerance", .obj [("relative", float rel), ("absolute", float abs)]),
        ("cases", .arr cases)]

def expect (ok : Bool) (what : String) : IO Unit :=
  unless ok do throw (IO.userError s!"gen_vectors (physics): check failed: {what}")

/-- Optional float as JSON (`null` when outside a table). -/
def optFloat : Option Float → J
  | some x => float x
  | none => .null

/-! ## physics_muon_flux.json -/

def muonFlux : IO J := do
  let thetasDeg : List Float := [0.0, 30.0, 45.0, 60.0, 80.0, 89.0]
  let cosOf (d : Float) : Float := if d == 0.0 then 1.0 else Float.cos (degToRad d)
  let cosStar := thetasDeg.map fun d => let c := cosOf d
    J.obj [("theta_deg", float d), ("cos_theta", float c), ("cos_theta_star", float (Muon.cosThetaStar c))]
  let energies : List Float := [0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0, 100.0, 1000.0]
  let fluxCases := thetasDeg.flatMap fun d => energies.map fun e => let c := cosOf d
    J.obj [("energy_gev", float e), ("cos_theta", float c),
           ("flux_m2_s_sr_gev", float (Muon.flux e c))]
  for d in thetasDeg do
    for e in energies do
      expect (Muon.flux e (cosOf d) > 0.0) s!"flux positive at {e} GeV, {d} deg"
  let nE := 4096
  let mut intensityCases : List J := []
  for d in [0.0, 45.0, 80.0] do
    for (lo, hi) in [(0.1, 1000.0), (1.0, 1000.0)] do
      let c := cosOf d
      let v := Muon.intensity c lo hi nE
      expect (relDiff v (Muon.intensity c lo hi (2 * nE)) < quadratureCheck) s!"intensity quadrature {d}"
      intensityCases := intensityCases ++ [.obj [("cos_theta", float c), ("energy_min_gev", float lo),
        ("energy_max_gev", float hi), ("intensity_m2_s_sr", float v)]]
  let mut rateCases : List J := []
  for (dMax, lo, hi) in [(80.0, 0.1, 1000.0), (89.0, 0.1, 1000.0), (45.0, 1.0, 100.0)] do
    let tMax := degToRad dMax
    let v := Muon.planeRate tMax lo hi 1024 4096
    let v2 := Muon.planeRate tMax lo hi 2048 8192
    expect (relDiff v v2 < quadratureCheck) s!"plane rate quadrature {dMax}: {relDiff v v2 * 1e12} e-12"
    rateCases := rateCases ++ [.obj [("theta_max_rad", float tMax), ("energy_min_gev", float lo),
      ("energy_max_gev", float hi), ("rate_m2_s", float v)]]
  return .obj (header "formal/MunroFormal/Phys/Muon.lean"
      "Sea-level muon flux of Guan et al. (2015), Eqs. 2-3, in SI area units; E is the total muon energy in GeV"
      "own_model" ++ [
    ("groups", .arr [
      group "cos_theta_star" "sqrt((c^2 + P1^2 + P2 c^P3 + P4 c^P5) / (1 + P1^2 + P2 + P4))" directRel directAbs cosStar,
      group "flux" "1e4 * 0.14 [E (1 + 3.64/(E cs^1.29))]^-2.7 [1/(1 + 1.1 E cs/115) + 0.054/(1 + 1.1 E cs/850)], cs = cos_theta_star" directRel 0.0 fluxCases,
      group "positive_fraction" "R/(1+R), R = 1.2766" directRel 0.0
        [.obj [("charge_ratio", float Muon.chargeRatio), ("positive_fraction", float Muon.positiveFraction)]],
      group "intensity" "integral of flux dE over [energy_min_gev, energy_max_gev] at fixed cos_theta" numericRel 0.0 intensityCases,
      group "plane_rate" "2 pi integral_0^theta_max intensity(cos t) cos t sin t dt" numericRel 0.0 rateCases])])

/-! ## physics_zenith_sampler.json -/

def zenithSampler : IO J := do
  let mut cdfCases : List J := []
  let mut invCases : List J := []
  for n in [1, 2, 3] do
    for dMax in [10.0, 45.0, 80.0, 89.0, 90.0] do
      let tMax := degToRad dMax
      for f in [0.0, 0.25, 0.5, 1.0] do
        let t := if f == 1.0 then tMax else f * tMax
        let c := Muon.zenithCdf n tMax t
        cdfCases := cdfCases ++ [.obj [("n", .nat n), ("theta_max_rad", float tMax), ("theta_rad", float t),
          ("cdf", float c), ("pdf", float (Muon.zenithPdf n tMax t))]]
      for u in [0.0, 0.1, 0.5, 0.9, 1.0] do
        let t := Muon.zenithInvCdf n tMax u
        expect (relDiff (Muon.zenithCdf n tMax t) u < 1e-9 || u == 0.0) s!"cdf(invcdf) {n} {dMax} {u}"
        invCases := invCases ++ [.obj [("n", .nat n), ("theta_max_rad", float tMax), ("u", float u),
          ("theta_rad", float t)]]
  return .obj (header "formal/MunroFormal/Phys/Muon.lean"
      "Inverse-CDF zenith sampler for the density (n+1) cos^n(t) sin(t) / (1 - cos^(n+1)(theta_max)) on [0, theta_max]; proven in formal/Physics/Zenith.lean"
      "own_model" ++ [
    ("groups", .arr [
      group "cdf_pdf" "cdf = (1 - cos^(n+1) t) / (1 - cos^(n+1) theta_max); pdf = (n+1) cos^n t sin t / (1 - cos^(n+1) theta_max)" directRel directAbs cdfCases,
      group "inverse_cdf" "theta = acos((1 - u (1 - cos^(n+1) theta_max))^(1/(n+1)))" directRel directAbs invCases])])

/-! ## physics_muon_energy_loss.json -/

/-- PDG muon table rows (kinetic energy MeV, CSDA range g/cm²), copied from the 2024 files. -/
def tableT : Array Float := #[10.0, 100.0, 1000.0, 10000.0, 100000.0, 1000000.0, 10000000.0]
def standardRockR : Array Float := #[0.8400, 36.95, 553.4, 4920.0, 40840.0, 245300.0, 688100.0]
def waterR : Array Float := #[0.6998, 31.24, 473.2, 4279.0, 36420.0, 243300.0, 779900.0]

def energyLoss : IO J := do
  let a := 2e-4      -- GeV m²/kg (illustrative input, order of PDG's a ≈ 0.002 GeV g⁻¹ cm²)
  let b := 4e-7      -- m²/kg (illustrative input)
  let mut closed : List J := []
  for e0 in [0.0, 1.0, 10.0, 100.0, 1000.0] do
    for x in [0.0, 1000.0, 10000.0, 100000.0, 1000000.0] do
      closed := closed ++ [.obj [("a_gev_m2_kg", float a), ("b_m2_kg", float b), ("energy0_gev", float e0),
        ("opacity_kg_m2", float x), ("energy_gev", float (Muon.energy a b e0 x))]]
  let mut emin : List J := []
  for rho in [0.0, 1.0, 1000.0, 100000.0, 400000.0, 1000000.0] do
    let e := Muon.eMin a b rho
    expect ((Muon.energy a b e rho).abs < 1e-9 * (e + 1.0)) s!"energy(eMin) = 0 at {rho}"
    emin := emin ++ [.obj [("a_gev_m2_kg", float a), ("b_m2_kg", float b), ("opacity_kg_m2", float rho),
      ("energy_min_gev", float e)]]
  let ranges := [1.0, 10.0, 100.0, 1000.0].map fun e0 =>
    J.obj [("a_gev_m2_kg", float a), ("b_m2_kg", float b), ("energy0_gev", float e0),
      ("range_kg_m2", float (Muon.range a b e0))]
  let tables : List (String × Array Float) := [("standard_rock", standardRockR), ("water_liquid", waterR)]
  let mut interp : List J := []
  let mut inverse : List J := []
  for (name, rs) in tables do
    for t in [5.0, 10.0, 31.6, 100.0, 550.0, 1000.0, 3000.0, 10000.0, 50000.0, 100000.0, 1000000.0, 10000000.0, 20000000.0] do
      interp := interp ++ [.obj [("material", .str name), ("kinetic_energy_mev", float t),
        ("csda_range_g_cm2", optFloat (Muon.logLogInterp tableT rs t))]]
    for r in [0.0, 0.5, 0.84, 10.0, 100.0, 1000.0, 10000.0, 40000.0, 100000.0, 500000.0, 700000.0, 800000.0] do
      let t := Muon.logLogInterp rs tableT r
      if let some tv := t then
        if let some back := Muon.logLogInterp tableT rs tv then
          expect (relDiff back r < 1e-12 || r == 0.0) s!"table inverse {name} {r}"
      inverse := inverse ++ [.obj [("material", .str name), ("csda_range_g_cm2", float r),
        ("kinetic_energy_mev", optFloat t)]]
  let tableJson := tables.map fun (name, rs) =>
    J.obj [("material", .str name), ("kinetic_energy_mev", .arr (tableT.toList.map float)),
      ("csda_range_g_cm2", .arr (rs.toList.map float))]
  return .obj (header "formal/MunroFormal/Phys/Muon.lean"
      "Continuous muon energy loss: closed form for constant a, b (PDG Eqs. 34.39-34.40) and log-log interpolation of CSDA range tables (rows from the PDG 2024 muon tables)"
      "own_model (closed form); reference_data (table rows)" ++ [
    ("tables", .arr tableJson),
    ("groups", .arr [
      group "energy_after_opacity" "E(X) = (E0 + a/b) exp(-b X) - a/b; a muon with E(X) <= 0 has stopped" directRel 1e-12 closed,
      group "energy_min" "E_min(rho) = (a/b) (exp(b rho) - 1)" directRel directAbs emin,
      group "range" "x0 = ln(1 + E0/(a/b)) / b" directRel 0.0 ranges,
      group "table_range" "piecewise linear in (ln T, ln R); below the first row R = R0 T / T0; above the last row null" numericRel directAbs interp,
      group "table_energy_min" "inverse of table_range: piecewise linear in (ln R, ln T); below the first row T = T0 R / R0; above the last row null" numericRel directAbs inverse])])

/-! ## physics_highland.json -/

def highlandVectors : IO J := do
  let mut cases : List J := []
  for t in [10.0, 100.0, 1000.0, 10000.0, 100000.0] do
    let (p, beta) := Muon.momentumBeta t
    for x in [1e-13, 1e-3, 0.01, 0.1, 1.0, 10.0, 100.0] do
      cases := cases ++ [.obj [("kinetic_energy_mev", float t), ("momentum_mev", float p), ("beta", float beta),
        ("thickness_x0", float x), ("theta0_rad", float (Muon.highland p beta x))]]
  let kin := [10.0, 1000.0, 100000.0].map fun t => let (p, beta) := Muon.momentumBeta t
    J.obj [("kinetic_energy_mev", float t), ("momentum_mev", float p), ("beta", float beta)]
  return .obj (header "formal/MunroFormal/Phys/Muon.lean"
      "Highland width (PDG Eq. 34.16, z = 1) and muon kinematics; zero below the domain t <= exp(-1/0.038) beta^2"
      "own_model" ++ [
    ("muon_mass_mev", float Muon.muonMassMeV),
    ("groups", .arr [
      group "kinematics" "E = T + m; p = sqrt(E^2 - m^2); beta = p/E" directRel 0.0 kin,
      group "theta0" "13.6/(beta p) sqrt(t) (1 + 0.038 ln(t/beta^2)), 0 if t <= exp(-1/0.038) beta^2" directRel directAbs cases])])

/-! ## physics_neutron_calibration.json -/

def neutronCalibration : IO J := do
  let mut cases : List J := []
  for thetaV in [0.0, 0.02, 0.1, 0.2, 0.3, 0.45, 0.5] do
    for bulk in [1100.0, 1400.0, 1600.0] do
      for lattice in [0.0, 0.03] do
        let g := Neutron.gravimetric thetaV bulk lattice
        let x := Neutron.relativeRate g
        cases := cases ++ [.obj [("soil_moisture_m3_m3", float thetaV), ("bulk_density_kg_m3", float bulk),
          ("lattice_water_kg_kg", float lattice), ("water_equivalent_kg_kg", float g),
          ("relative_rate", float x), ("water_equivalent_from_rate_kg_kg", float (Neutron.waterEquivalent x))]]
  return .obj (header "formal/MunroFormal/Phys/Neutron.lean"
      "Calibration function of Desilets et al. (2010) as given by Zreda et al. (2012), Eq. 4, in its forward form; proven in formal/Physics/Neutron.lean"
      "own_model" ++ [
    ("constants", .obj [("a0", float Neutron.a0), ("a1", float Neutron.a1), ("a2", float Neutron.a2),
      ("water_density_kg_m3", float Neutron.waterDensityKgM3)]),
    ("groups", .arr [
      group "calibration" "theta_g = theta_v rho_w / rho_bulk + lattice; N/N0 = a0/(theta_g + a2) + a1; back: a0/(N/N0 - a1) - a2" directRel directAbs cases])])

/-! ## physics_neutron_corrections.json -/

-- QUESTION(Q22): the reference humidity of N₀ is 0 g/m³ (dry air).
def neutronCorrections : IO J := do
  let p0 := 101325.0
  let l := Neutron.attenuationLengthPa
  let pressure := [50000.0, 80000.0, 101325.0, 110000.0].map fun p =>
    J.obj [("reference_pressure_pa", float p0), ("attenuation_length_pa", float l), ("pressure_pa", float p),
      ("factor", float (Neutron.pressureFactor p0 l p))]
  let vapour := [0.0, 8.0, 25.0, 50.0].map fun rho =>
    J.obj [("coefficient_m3_g", float Neutron.vapourCoeff), ("reference_humidity_g_m3", float 0.0),
      ("absolute_humidity_g_m3", float rho), ("factor", float (Neutron.vapourFactor Neutron.vapourCoeff 0.0 rho))]
  let intensity := [0.5, 1.0, 1.5].map fun i =>
    J.obj [("intensity_scale", float i), ("factor", float (Neutron.intensityFactor 1.0 i))]
  let mut combined : List J := []
  for (p, rho, i) in [(101325.0, 0.0, 1.0), (50000.0, 50.0, 0.5), (110000.0, 0.0, 1.5), (95000.0, 8.0, 0.95)] do
    let f := Neutron.pressureFactor p0 l p * Neutron.vapourFactor Neutron.vapourCoeff 0.0 rho * Neutron.intensityFactor 1.0 i
    combined := combined ++ [.obj [("pressure_pa", float p), ("absolute_humidity_g_m3", float rho),
      ("intensity_scale", float i), ("factor", float f)]]
  return .obj (header "formal/MunroFormal/Phys/Neutron.lean"
      "Forward correction factors applied to the expected neutron count rate (Zreda et al. 2012, Eqs. 5-7); reference conditions give 1; proven in formal/Physics/Neutron.lean"
      "own_model" ++ [
    ("constants", .obj [("attenuation_length_g_cm2", float Neutron.attenuationLengthGCm2),
      ("standard_gravity_m_s2", float Neutron.standardGravity),
      ("attenuation_length_pa", float l)]),
    ("groups", .arr [
      group "pressure" "exp((P0 - P)/L), L in Pa = L_g_cm2 * 10 * g_n" directRel 0.0 pressure,
      group "vapour" "1 / (1 + alpha (rho_v - rho_ref))" directRel 0.0 vapour,
      group "intensity" "I / I0 with I0 = 1 (cosmic_ray.intensity_scale)" directRel 0.0 intensity,
      group "combined" "product of pressure, vapour and intensity factors, P0 = 101325 Pa, rho_ref = 0" directRel 0.0 combined])])

/-! ## physics_neutron_footprint.json -/

def neutronFootprint : IO J := do
  -- Positivity of the four amplitudes over the stated domain (h 0..25 g/m³, θ 0.02..0.5).
  for hi in List.range 6 do
    for ti in List.range 25 do
      let h := 5.0 * hi.toFloat
      let theta := 0.02 + 0.02 * ti.toFloat
      for r in [0.5, 1.0, 10.0, 49.0, 51.0, 200.0, 599.0] do
        expect (Neutron.wr r h theta 1013.25 0.0 > 0.0) s!"W_r > 0 at r={r}, h={h}, theta={theta}"
  let conditions : List (Float × Float × Float × Float) :=
    [(0.0, 0.02, 1013.25, 0.0), (5.0, 0.1, 1013.25, 0.0), (25.0, 0.4, 1013.25, 0.0),
     (10.0, 0.2, 700.0, 0.0), (10.0, 0.2, 1013.25, 2.0)]
  let radii : List Float := [0.0, 0.1, 0.5, 1.0, 1.5, 10.0, 50.0, 50.5, 100.0, 300.0, 599.0, 600.0]
  let mut wrCases : List J := []
  let mut rsCases : List J := []
  for (h, theta, p, hv) in conditions do
    for r in radii do
      wrCases := wrCases ++ [.obj [("r_m", float r), ("humidity_g_m3", float h), ("soil_moisture_m3_m3", float theta),
        ("pressure_hpa", float p), ("vegetation_height_m", float hv), ("w_r", float (Neutron.wr r h theta p hv))]]
    rsCases := rsCases ++ [.obj [("r_m", float 100.0), ("soil_moisture_m3_m3", float theta), ("pressure_hpa", float p),
      ("vegetation_height_m", float hv), ("scaled_distance_m", float (Neutron.scaledDistance 100.0 theta p hv))]]
  let mut d86Cases : List J := []
  for bulk in [1.1, 1.4, 1.6] do
    for theta in [0.02, 0.1, 0.3, 0.5] do
      for rs in [0.0, 50.0, 200.0] do
        d86Cases := d86Cases ++ [.obj [("bulk_density_g_cm3", float bulk), ("soil_moisture_m3_m3", float theta),
          ("scaled_distance_m", float rs), ("d86_cm", float (Neutron.d86Cm bulk rs theta))]]
  let n := 4000
  let mut fpCases : List J := []
  for (h, theta, p, hv) in conditions do
    let total := Neutron.cumulative h theta p hv n Neutron.rMax
    expect (relDiff total (Neutron.cumulative h theta p hv (2 * n) Neutron.rMax) < quadratureCheck) "footprint total quadrature"
    let r86 := Neutron.r86 h theta p hv n
    let r86b := Neutron.r86 h theta p hv (2 * n)
    expect (relDiff r86 r86b < quadratureCheck) "R86 quadrature"
    fpCases := fpCases ++ [.obj [("humidity_g_m3", float h), ("soil_moisture_m3_m3", float theta),
      ("pressure_hpa", float p), ("vegetation_height_m", float hv), ("integral_0_600", float total),
      ("r86_m", float r86)]]
  return .obj (header "formal/MunroFormal/Phys/Neutron.lean"
      "Radial weighting W_r of Schroen et al. (2017), Eq. 6 and Appendix A (Table A1), scaled distance, penetration depth D86, normalisation integral and footprint radius R86 on [0, 600 m]"
      "own_model" ++ [
    ("groups", .arr [
      group "w_r" "Schroen et al. 2017 Eq. 6 with F0..F8 of Appendix A; branches chosen by r, functions of r* = r/F_p/F_veg; 0 for r <= 0 and r >= 600 m" directRel directAbs wrCases,
      group "scaled_distance" "r* = r / F_p / F_veg, F_p = 0.4922/(0.86 - exp(-p/1013)), F_veg = 1 - 0.17 (1 - exp(-0.41 H)) (1 + exp(-9.25 theta))" directRel 0.0 rsCases,
      group "d86" "D86 = (1/rho_bulk) (8.321 + 0.14249 (0.96655 + exp(-0.01 r*)) (20 + theta)/(0.0429 + theta)), cm" directRel 0.0 d86Cases,
      group "footprint" "integral_0_600 = integral of W_r dr over [0, 600 m]; r86_m solves integral_0^R86 W_r dr = 0.86 integral_0_600" numericRel 0.0 fpCases])])

/-! ## physics_neutron_shielding.json -/

def neutronShielding : IO J := do
  let m := Shielding.exponent
  let lam := Shielding.attenuationLengthKgM2
  let mut cdfCases : List J := []
  for d in [0.0, 5.0, 15.0, 30.0, 45.0, 60.0, 89.0, 90.0] do
    let e := degToRad d
    cdfCases := cdfCases ++ [.obj [("exponent", float m), ("elevation_rad", float e), ("cdf", float (Shielding.cdf m e))]]
  let mut invCases : List J := []
  for u in [0.0, 0.01, 0.25, 0.5, 0.75, 0.99, 1.0] do
    let e := Shielding.invCdf m u
    expect (u == 0.0 || (Shielding.cdf m e - u).abs < 1e-12) s!"cdf(invcdf) {u}"
    invCases := invCases ++ [.obj [("exponent", float m), ("share", float u), ("elevation_rad", float e)]]
  let mut cellCases : List J := []
  for cells in [4, 16] do
    for j in List.range cells do
      cellCases := cellCases ++ [.obj [("exponent", float m), ("cells", .nat cells), ("cell", .nat j),
        ("elevation_rad", float (Shielding.cellElevation m cells j))]]
  let thicknesses : List (List Float) :=
    [[0.0, 0.0, 0.0, 0.0], [1920.0, 1920.0, 1920.0, 1920.0], [0.0, 720.0, 1920.0, 26713.0], [100.0, 200.0]]
  let mut factorCases : List J := []
  for xs in thicknesses do
    let f := Shielding.factor lam xs
    expect (f > 0.0 && f <= 1.0) s!"0 < S <= 1 for {xs}"
    factorCases := factorCases ++ [.obj [("attenuation_length_kg_m2", float lam),
      ("mass_thickness_kg_m2", .arr (xs.map float)), ("factor", float f)]]
  let mut meanCases : List J := []
  for (ws, ss) in [([0.5, 0.3, 0.2], [1.0, 1.0, 1.0]), ([0.5, 0.3, 0.2], [0.4, 0.8, 1.0]), ([2.0, 1.0], [0.5, 0.25])] do
    meanCases := meanCases ++ [.obj [("weights", .arr (ws.map float)), ("factors", .arr (ss.map float)),
      ("mean", float (Shielding.footprintMean ws ss))]]
  return .obj (header "formal/MunroFormal/Phys/Shielding.lean"
      "Shielding of the neutron-producing flux by structures above the soil (physics_models.md section 4.8): equal-share elevation cells of I(e) ~ sin^m(e) and the mean attenuation exp(-X/Lambda); proven in formal/Physics/Shielding.lean"
      "own_model" ++ [
    ("constants", .obj [("exponent", float m), ("attenuation_length_g_cm2", float Shielding.attenuationLengthGCm2),
      ("attenuation_length_kg_m2", float lam)]),
    ("groups", .arr [
      group "elevation_cdf" "sin(e)^(m+1)" directRel directAbs cdfCases,
      group "elevation_inverse_cdf" "asin(u^(1/(m+1)))" directRel directAbs invCases,
      group "cell_elevation" "asin(((j + 1/2)/J)^(1/(m+1)))" directRel directAbs cellCases,
      group "factor" "mean of exp(-X/Lambda)" directRel directAbs factorCases,
      group "footprint_mean" "sum(w S) / sum(w)" directRel directAbs meanCases])])

end Munro.Phys.Vectors
