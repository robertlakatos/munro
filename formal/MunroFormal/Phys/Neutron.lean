import MunroFormal.Phys.Quadrature

/-!
# Neutron models on IEEE 754 doubles

Executable versions of the neutron models of `docs/physics_models.md`; they mirror
`Physics/Neutron.lean` and `Physics/Footprint.lean` and generate
`tests/vectors/physics_neutron_*.json`.
-/

namespace Munro.Phys.Neutron

/-! ## Calibration function (Desilets et al. 2010, via Zreda et al. 2012, Eq. 4) -/

def a0 : Float := 0.0808
def a1 : Float := 0.372
def a2 : Float := 0.115

/-- Density of liquid water, kg/m³ (header of the PDG table `muE_water_liquid.txt`). -/
def waterDensityKgM3 : Float := 1000.0

/-- `N/N₀` from the gravimetric water equivalent `θg` (kg/kg). -/
def relativeRate (thetaG : Float) : Float := a0 / (thetaG + a2) + a1

/-- Gravimetric water equivalent from `N/N₀` (the published direction). -/
def waterEquivalent (x : Float) : Float := a0 / (x - a1) - a2

/-- Gravimetric water equivalent of the soil: volumetric water content (m³/m³) times
`ρw/ρbulk`, plus lattice water (kg/kg). -/
def gravimetric (thetaV bulkKgM3 latticeKgKg : Float) : Float :=
  thetaV * waterDensityKgM3 / bulkKgM3 + latticeKgKg

/-! ## Correction factors (Zreda et al. 2012, Eqs. 5–7), forward direction -/

/-- Standard acceleration of gravity, m/s² (exact by definition, BIPM SI Brochure). -/
def standardGravity : Float := 9.80665

/-- Attenuation length of high-energy neutrons, g/cm² (midpoint of 128–142 g/cm²,
Zreda et al. 2012, Sect. 3.3.2; `needs_measurement`). QUESTION(Q21): value and the forward
direction of `pressureFactor`. -/
def attenuationLengthGCm2 : Float := 135.0

/-- The attenuation length as a pressure in Pa: `L · 10 kg/m² per g/cm² · g_n`. -/
def attenuationLengthPa : Float := attenuationLengthGCm2 * 10.0 * standardGravity

/-- Water-vapour coefficient, m³/g (Zreda et al. 2012, Eq. 6). -/
def vapourCoeff : Float := 0.0054

def pressureFactor (p0Pa lPa pPa : Float) : Float := Float.exp ((p0Pa - pPa) / lPa)
def vapourFactor (alpha rhoRef rho : Float) : Float := 1.0 / (1.0 + alpha * (rho - rhoRef))
def intensityFactor (i0 i : Float) : Float := i / i0

/-! ## Radial weighting function (Schrön et al. 2017, Eq. 6 and Appendix A, Table A1) -/

/-- Amplitudes and decay constants `F₀..F₈` of Schrön et al. (2017), Appendix A, Table A1, for
air humidity `h` (g/m³) and soil moisture `θ` (m³/m³). QUESTION(Q28): `θ` as a fraction. -/
structure Params where
  f0 : Float
  f1 : Float
  f2 : Float
  f3 : Float
  f4 : Float
  f5 : Float
  f6 : Float
  f7 : Float
  f8 : Float

def params (h theta : Float) : Params where
  f0 := 3.7
  f1 := 8735.0 * (1.0 + 0.00978 * h) * Float.exp (-22.689 * theta) + 11720.0 * (1.0 + 0.003632 * h) - 9306.0 * theta
  f2 := ((6.851e-5 * h - 0.027925) * Float.exp (-6.6577 * theta / (1.0 + 12.2755 * theta)) + 0.028544) * (1.0 + 0.002455 * h)
  f3 := 247970.0 * (1.0 + 0.00191 * h) * Float.exp (-23.289 * theta) + 374655.0 - 258552.0 * theta
  f4 := 0.054818 * Float.exp (-21.032 * theta) + 0.6373 - 0.0791 * theta + 5.425e-4 * h
  f5 := (39006.0 - 15002330.0 / (2009.24 * theta + h - 0.13)) * (0.01181 - theta) * Float.exp (-3.146 * theta) - 16.7417 * h * theta + 3727.0
  f6 := 6.031e-5 * (h + 98.5) + 0.0013826 * theta
  f7 := (11747.0 * (1.0 - 0.00475 * h) * Float.exp (-55.033 * theta * (1.0 - 0.00604 * h)) + 4521.0 - 3347.4 * theta) * (2.0 + 0.01998 * h)
  f8 := ((8.81e-5 * h - 0.01543) * Float.exp (-13.29 * theta / (1.0 + 0.0405 * h + 26.74 * theta)) + 0.01807) * (2.0 + 0.0011 * h)

/-- Scaled distance `r* = r / F_p / F_veg` (Schrön et al. 2017, Appendix A); pressure in hPa,
vegetation height in m. -/
def scaledDistance (r theta pHpa hVegM : Float) : Float :=
  let fp := 0.4922 / (0.86 - Float.exp (-pHpa / 1013.0))
  let fveg := 1.0 - 0.17 * (1.0 - Float.exp (-0.41 * hVegM)) * (1.0 + Float.exp (-9.25 * theta))
  r / fp / fveg

/-- Branch `k` of Eq. 6 at distance `r` (0: `0 < r ≤ 1 m`, 1: `1 < r ≤ 50 m`, 2: `50 < r < 600 m`),
as a smooth function of `r` (used for integration up to the branch ends). -/
def branch (k : Nat) (q : Params) (rs : Float) : Float :=
  match k with
  | 0 => (q.f1 * Float.exp (-q.f2 * rs) + q.f3 * Float.exp (-q.f4 * rs)) * (1.0 - Float.exp (-q.f0 * rs))
  | 1 => q.f1 * Float.exp (-q.f2 * rs) + q.f3 * Float.exp (-q.f4 * rs)
  | _ => q.f5 * Float.exp (-q.f6 * rs) + q.f7 * Float.exp (-q.f8 * rs)

/-- Radial weighting function `W_r` (Schrön et al. 2017, Eq. 6); 0 for `r ≤ 0` and `r ≥ 600 m`. -/
def wr (r h theta pHpa hVegM : Float) : Float :=
  let q := params h theta
  let rs := scaledDistance r theta pHpa hVegM
  if r ≤ 0.0 then 0.0
  else if r ≤ 1.0 then branch 0 q rs
  else if r ≤ 50.0 then branch 1 q rs
  else if r < 600.0 then branch 2 q rs
  else 0.0

/-- Penetration depth `D86` in cm (Schrön et al. 2017, Appendix A), bulk density in g/cm³,
scaled distance `rs` in m. -/
def d86Cm (bulkGCm3 rs theta : Float) : Float :=
  1.0 / bulkGCm3 * (8.321 + 0.14249 * (0.96655 + Float.exp (-0.01 * rs)) * (20.0 + theta) / (0.0429 + theta))

/-- Truncation radius of Eq. 6, m. -/
def rMax : Float := 600.0

/-- Breakpoints of the branches of Eq. 6, m. -/
def breaks : List Float := [0.0, 1.0, 50.0, rMax]

/-- `∫₀^R W_r dr` by Simpson on each branch, each with its own smooth formula, so the jumps of
Eq. 6 at 1 m and 50 m do not enter the quadrature. -/
def cumulative (h theta pHpa hVegM : Float) (n : Nat) (r : Float) : Float := Id.run do
  let q := params h theta
  let mut acc := 0.0
  let mut k := 0
  for (lo, hi) in (breaks.zip breaks.tail) do
    if r > lo then
      acc := acc + simpson (fun x => branch k q (scaledDistance x theta pHpa hVegM)) lo (min r hi) n
    k := k + 1
  return acc

/-- Footprint radius `R86`: `∫₀^R86 W_r = 0.86 ∫₀^600 W_r` (Köhli et al. 2015, Eq. 2, on the
truncated domain). -/
def r86 (h theta pHpa hVegM : Float) (n : Nat) : Float :=
  let total := cumulative h theta pHpa hVegM n rMax
  bisect (fun r => cumulative h theta pHpa hVegM n r - 0.86 * total) 0.0 rMax 80

end Munro.Phys.Neutron
