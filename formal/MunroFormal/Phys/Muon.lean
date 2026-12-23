import MunroFormal.Phys.Quadrature

/-!
# Muon models on IEEE 754 doubles

Executable versions of the muon models of `docs/physics_models.md`. Each definition mirrors, term
for term, the real-number definition proven in `Physics/` (where one exists) or the cited formula.
They generate `tests/vectors/physics_muon_*.json`.
-/

namespace Munro.Phys.Muon

/-! ## Constants (sources in `docs/physics_models.md`) -/

/-- Muon mass in MeV, as printed in the header of the PDG muon tables (Groom et al. 2001,
2024 files). -/
def muonMassMeV : Float := 105.65839

/-- MeV per GeV. -/
def mevPerGev : Float := 1000.0

/-- Square centimetres per square metre (the flux formula is per cm²). -/
def cm2PerM2 : Float := 10000.0

/-- kg/m² per g/cm² (opacity and CSDA range unit conversion). -/
def kgM2PerGCm2 : Float := 10.0

/-- Guan et al. (2015), Eq. 2 parameters P1..P5 (Chirkin 2004, Table 1). -/
def p1 : Float := 0.102573
def p2 : Float := -0.068287
def p3 : Float := 0.958633
def p4 : Float := 0.0407253
def p5 : Float := 0.817285

/-- Guan et al. (2015), Eq. 3 constants. -/
def fluxNorm : Float := 0.14          -- cm⁻² s⁻¹ sr⁻¹ GeV⁻¹
def spectralIndex : Float := 2.7
def lowEnergyGev : Float := 3.64
def lowEnergyExp : Float := 1.29
def mesonFactor : Float := 1.1
def pionEnergyGev : Float := 115.0
def kaonEnergyGev : Float := 850.0
def kaonWeight : Float := 0.054

/-- CMS (2010) surface charge ratio μ⁺/μ⁻ (5–100 GeV/c). -/
def chargeRatio : Float := 1.2766

/-- Highland formula constants (PDG Eq. 34.16). -/
def highlandScaleMeV : Float := 13.6
def highlandLogCoeff : Float := 0.038

/-! ## Sea-level flux (Guan et al. 2015) -/

/-- `cos θ*` from the ground zenith cosine `c` (Eq. 2). -/
def cosThetaStar (c : Float) : Float :=
  let num := c * c + p1 * p1 + p2 * Float.pow c p3 + p4 * Float.pow c p5
  let den := 1.0 + p1 * p1 + p2 + p4
  Float.sqrt (num / den)

/-- Differential flux `dI/(dE dΩ)` in cm⁻² s⁻¹ sr⁻¹ GeV⁻¹ at total energy `e` (GeV) and ground
zenith cosine `c` (Eq. 3). QUESTION(Q18): `e` is read as the total energy. -/
def fluxCm2 (e c : Float) : Float :=
  let cs := cosThetaStar c
  let base := e * (1.0 + lowEnergyGev / (e * Float.pow cs lowEnergyExp))
  fluxNorm * Float.pow base (-spectralIndex) *
    (1.0 / (1.0 + mesonFactor * e * cs / pionEnergyGev) +
      kaonWeight / (1.0 + mesonFactor * e * cs / kaonEnergyGev))

/-- The same flux in SI area units: m⁻² s⁻¹ sr⁻¹ GeV⁻¹. -/
def flux (e c : Float) : Float := cm2PerM2 * fluxCm2 e c

/-- Fraction of positive muons, `R / (1 + R)`. -/
def positiveFraction : Float := chargeRatio / (1.0 + chargeRatio)

/-- Intensity per solid angle integrated over `[eLo, eHi]` GeV (m⁻² s⁻¹ sr⁻¹), Simpson in
`ln E` with `n` intervals. -/
def intensity (c eLo eHi : Float) (n : Nat) : Float :=
  simpson (fun u => let e := Float.exp u; flux e c * e) (Float.log eLo) (Float.log eHi) n

/-- Rate through a horizontal plane per unit area (m⁻² s⁻¹) for zenith angles up to `thetaMax`
(rad) and energies `[eLo, eHi]`: `2π ∫₀^θmax I(θ) cos θ sin θ dθ`. -/
def planeRate (thetaMax eLo eHi : Float) (nTheta nE : Nat) : Float :=
  2.0 * 3.141592653589793 *
    simpson (fun t => intensity (Float.cos t) eLo eHi nE * Float.cos t * Float.sin t) 0.0 thetaMax nTheta

/-! ## Zenith sampler (mirrors `Physics/Zenith.lean`) -/

/-- `1 - cos(θmax)^(n+1)`. -/
def zenithNorm (n : Nat) (thetaMax : Float) : Float := 1.0 - Float.pow (Float.cos thetaMax) (n + 1).toFloat

/-- CDF of the density `∝ cos(θ)^n sin(θ)` on `[0, θmax]`. -/
def zenithCdf (n : Nat) (thetaMax theta : Float) : Float :=
  (1.0 - Float.pow (Float.cos theta) (n + 1).toFloat) / zenithNorm n thetaMax

/-- Inverse CDF. -/
def zenithInvCdf (n : Nat) (thetaMax u : Float) : Float :=
  Float.acos (Float.pow (1.0 - u * zenithNorm n thetaMax) (1.0 / (n + 1).toFloat))

/-- Normalised density `(n+1) cos(θ)^n sin(θ) / (1 - cos(θmax)^(n+1))`. -/
def zenithPdf (n : Nat) (thetaMax theta : Float) : Float :=
  (n + 1).toFloat * Float.pow (Float.cos theta) n.toFloat * Float.sin theta / zenithNorm n thetaMax

/-! ## Energy loss with constant a, b (mirrors `Physics/EnergyLoss.lean`) -/

def energy (a b e0 x : Float) : Float := (e0 + a / b) * Float.exp (-b * x) - a / b
def eMin (a b rho : Float) : Float := a / b * (Float.exp (b * rho) - 1.0)
def range (a b e0 : Float) : Float := Float.log (1.0 + e0 / (a / b)) / b

/-! ## CSDA range tables: log-log interpolation -/

/-- Piecewise-linear interpolation of `(ln x, ln y)` through the points `xs`, `ys` (both strictly
increasing and positive); below the first point the curve is the straight line through the
origin and the first point; above the last point `none`. -/
def logLogInterp (xs ys : Array Float) (x : Float) : Option Float := Id.run do
  if xs.size == 0 || xs.size != ys.size || x < 0.0 then return none
  if x ≤ xs[0]! then return some (ys[0]! * x / xs[0]!)
  for i in [1:xs.size] do
    if x ≤ xs[i]! then
      let lx0 := Float.log xs[i-1]!
      let lx1 := Float.log xs[i]!
      let ly0 := Float.log ys[i-1]!
      let ly1 := Float.log ys[i]!
      let f := (Float.log x - lx0) / (lx1 - lx0)
      return some (Float.exp (ly0 + f * (ly1 - ly0)))
  return none

/-! ## Kinematics and multiple scattering -/

/-- Momentum (MeV/c) and speed `β` of a muon with kinetic energy `t` (MeV). -/
def momentumBeta (t : Float) : Float × Float :=
  let e := t + muonMassMeV
  let p := Float.sqrt (e * e - muonMassMeV * muonMassMeV)
  (p, p / e)

/-- Lower end of the Highland domain for charge 1: `exp(-1/0.038) β²`. -/
def highlandTMin (beta : Float) : Float := Float.exp (-1.0 / highlandLogCoeff) * beta * beta

/-- Highland width (rad) for momentum `p` (MeV/c), speed `beta`, charge 1 and thickness `t`
(radiation lengths); `0` below the domain (mirrors `Physics/Highland.lean`).
QUESTION(Q25): the domain is where the bracket is positive. -/
def highland (p beta t : Float) : Float :=
  if t ≤ highlandTMin beta then 0.0 else
  highlandScaleMeV / (beta * p) * Float.sqrt t * (1.0 + highlandLogCoeff * Float.log (t / (beta * beta)))

end Munro.Phys.Muon
