import Mathlib.Analysis.SpecialFunctions.Pow.Real
import Mathlib.Analysis.SpecialFunctions.Log.Basic

/-!
# Highland multiple-scattering width

`docs/physics_models.md`, section "Multiple scattering". PDG review "Passage of particles through
matter", Eq. 34.16 (Lynch and Dahl):

`θ₀ = (13.6 MeV / (β c p)) · z · √t · (1 + 0.038 · ln(t z² / β²))`, `t = x / X₀`.

`θ₀` is the rms of the projected angle; the space angle has rms `√2 θ₀` (Eq. 34.15). The formula
is positive only while the bracket is, i.e. for `t z² / β² > exp(-1/0.038)`; the model uses it on
that domain.
-/

namespace Munro.Physics.Highland

open Real

/-- Scale constant 13.6 MeV of Eq. 34.16. -/
def scaleMeV : ℝ := 13.6

/-- Logarithm coefficient 0.038 of Eq. 34.16. -/
def logCoeff : ℝ := 0.038

/-- Highland width (rad) for momentum `p` (MeV/c), speed `β`, charge number `z` and thickness
`t = x/X₀`. -/
noncomputable def theta0 (p β z t : ℝ) : ℝ :=
  scaleMeV / (β * p) * z * sqrt t * (1 + logCoeff * log (t * z ^ 2 / β ^ 2))

/-- Lower end of the domain: `t z² / β² > exp(-1/0.038)`. -/
noncomputable def tMin (β z : ℝ) : ℝ := exp (-1 / logCoeff) * β ^ 2 / z ^ 2

variable {p β z : ℝ}

lemma bracket_pos (hβ : 0 < β) (hz : 0 < z) {t : ℝ} (ht : tMin β z < t) :
    0 < 1 + logCoeff * log (t * z ^ 2 / β ^ 2) := by
  have hβ2 : 0 < β ^ 2 := by positivity
  have hz2 : 0 < z ^ 2 := by positivity
  have h1 : exp (-1 / logCoeff) < t * z ^ 2 / β ^ 2 := by
    unfold tMin at ht
    rw [lt_div_iff₀ hβ2]
    calc exp (-1 / logCoeff) * β ^ 2 = exp (-1 / logCoeff) * β ^ 2 / z ^ 2 * z ^ 2 := by
          field_simp
      _ < t * z ^ 2 := by gcongr
  have h2 : -1 / logCoeff < log (t * z ^ 2 / β ^ 2) := by
    rwa [lt_log_iff_exp_lt (lt_trans (exp_pos _) h1)]
  have hc : (0 : ℝ) < logCoeff := by norm_num [logCoeff]
  rw [div_lt_iff₀ hc] at h2
  linarith

lemma tMin_pos (hβ : 0 < β) (hz : 0 < z) : 0 < tMin β z := by
  unfold tMin; positivity

/-- The width is positive on its domain. -/
theorem theta0_pos (hp : 0 < p) (hβ : 0 < β) (hz : 0 < z) {t : ℝ} (ht : tMin β z < t) :
    0 < theta0 p β z t := by
  unfold theta0
  have hb := bracket_pos hβ hz ht
  have hs : 0 < sqrt t := sqrt_pos.2 (lt_trans (tMin_pos hβ hz) ht)
  have hk : 0 < scaleMeV / (β * p) := div_pos (by norm_num [scaleMeV]) (mul_pos hβ hp)
  positivity

/-- The width strictly increases with the thickness on its domain. -/
theorem theta0_strictMonoOn (hp : 0 < p) (hβ : 0 < β) (hz : 0 < z) :
    StrictMonoOn (theta0 p β z) (Set.Ioi (tMin β z)) := by
  intro t₁ h₁ t₂ h₂ h
  have h₁' : tMin β z < t₁ := h₁
  have h₂' : tMin β z < t₂ := h₂
  have ht₁ : 0 < t₁ := lt_trans (tMin_pos hβ hz) h₁'
  have hk : 0 < scaleMeV / (β * p) * z :=
    mul_pos (div_pos (by norm_num [scaleMeV]) (mul_pos hβ hp)) hz
  have hs : sqrt t₁ < sqrt t₂ := sqrt_lt_sqrt ht₁.le h
  have hb₁ := bracket_pos hβ hz h₁'
  have hβ2 : 0 < β ^ 2 := by positivity
  have hz2 : 0 < z ^ 2 := by positivity
  have hlog : log (t₁ * z ^ 2 / β ^ 2) < log (t₂ * z ^ 2 / β ^ 2) :=
    log_lt_log (by positivity) (by gcongr)
  have hc : (0 : ℝ) < logCoeff := by norm_num [logCoeff]
  have hb : 1 + logCoeff * log (t₁ * z ^ 2 / β ^ 2) < 1 + logCoeff * log (t₂ * z ^ 2 / β ^ 2) := by
    nlinarith
  unfold theta0
  have hs₁ : 0 < sqrt t₁ := sqrt_pos.2 ht₁
  rw [mul_assoc (scaleMeV / (β * p) * z), mul_assoc (scaleMeV / (β * p) * z)]
  apply mul_lt_mul_of_pos_left _ hk
  exact mul_lt_mul'' hs hb hs₁.le hb₁.le

end Munro.Physics.Highland
