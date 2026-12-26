/-!
# Shielding of the neutron-producing flux on IEEE 754 doubles

Executable version of `Physics/Shielding.lean` (`docs/physics_models.md` §4.8); generates
`tests/vectors/physics_neutron_shielding.json`.
-/

namespace Munro.Phys.Shielding

/-- Exponent of the angular distribution `I(e) ∝ sin(e)^m` (Dunne et al. 1999; Balco 2007). -/
def exponent : Float := 2.3

/-- Spallation attenuation length of rock, g/cm² (Gosse and Phillips 2001; Balco et al. 2008). -/
def attenuationLengthGCm2 : Float := 160.0

/-- The attenuation length in kg/m² (10 kg/m² per g/cm²). -/
def attenuationLengthKgM2 : Float := attenuationLengthGCm2 * 10.0

/-- Share of the flux below the elevation `e`: `sin(e)^(m+1)`. -/
def cdf (m e : Float) : Float := Float.pow (Float.sin e) (m + 1.0)

/-- Elevation below which the share `u` arrives: `asin(u^(1/(m+1)))`. -/
def invCdf (m u : Float) : Float := Float.asin (Float.pow u (1.0 / (m + 1.0)))

/-- Elevation of cell `j` of `J` equal-share cells: the middle of its share. -/
def cellElevation (m : Float) (cells j : Nat) : Float :=
  invCdf m ((j.toFloat + 0.5) / cells.toFloat)

/-- Mean of `exp(-X/Λ)` over the directions. -/
def factor (lambdaKgM2 : Float) (xs : List Float) : Float :=
  (xs.map fun x => Float.exp (-x / lambdaKgM2)).foldl (· + ·) 0.0 / xs.length.toFloat

/-- Footprint mean `Σ wᵢ Sᵢ / Σ wᵢ`. -/
def footprintMean (ws ss : List Float) : Float :=
  (List.zipWith (· * ·) ws ss).foldl (· + ·) 0.0 / ws.foldl (· + ·) 0.0

end Munro.Phys.Shielding
