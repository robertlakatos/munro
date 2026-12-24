import Mathlib.MeasureTheory.Integral.IntervalIntegral.Basic
import Mathlib.Analysis.SpecialFunctions.Exp
import Mathlib.Algebra.Order.BigOperators.Ring.Finset

/-!
# Neutron footprint weighting

`docs/physics_models.md`, section "Footprint weighting". `W_r(r)` is the radial intensity of
detected neutrons per unit distance (Köhli et al. 2015, Eq. 1: `N_R = ∫₀ᴿ W_r dr`); Schrön et al.
(2017, Eq. 6) give it as sums of exponentials up to `R_max = 600 m`. The model normalises it over
its stated truncation `[0, R_max]`:

`w(r) = W_r(r) / ∫₀^{R_max} W_r`.

Over the plane, the density per area is `w(r) / (2π r)`, which integrates to the same value by
polar coordinates. The emulator applies the weights to raster cells: discrete weights
`Wᵢ / Σ W` sum to 1 and the weighted soil moisture stays between the smallest and the largest
cell value.
-/

namespace Munro.Physics.Footprint

open MeasureTheory Real

/-! ## Continuous radial weight -/

section Radial

variable {W : ℝ → ℝ} {R : ℝ}

/-- Normalisation integral over the truncation `[0, R]`. -/
noncomputable def total (W : ℝ → ℝ) (R : ℝ) : ℝ := ∫ r in (0 : ℝ)..R, W r

/-- Normalised radial weight. -/
noncomputable def weight (W : ℝ → ℝ) (R : ℝ) (r : ℝ) : ℝ := W r / total W R

/-- The weight is non-negative where `W` is. -/
theorem weight_nonneg (hR : 0 ≤ R) (hW : ∀ r ∈ Set.Icc 0 R, 0 ≤ W r) {r : ℝ}
    (hr : r ∈ Set.Icc 0 R) : 0 ≤ weight W R r :=
  div_nonneg (hW r hr) (intervalIntegral.integral_nonneg hR hW)

/-- The weight integrates to 1 over the truncation. -/
theorem weight_normalised (hpos : 0 < total W R) : ∫ r in (0 : ℝ)..R, weight W R r = 1 := by
  unfold weight
  rw [intervalIntegral.integral_div]
  exact div_self hpos.ne'

end Radial

/-! ## Schrön et al. (2017) functional form -/

/-- Two-exponential branch `F₁ e^{-F₂ r} + F₃ e^{-F₄ r}` of Eq. 6. -/
noncomputable def twoExp (F₁ F₂ F₃ F₄ r : ℝ) : ℝ := F₁ * exp (-F₂ * r) + F₃ * exp (-F₄ * r)

/-- Each branch is positive when its amplitudes are. -/
theorem twoExp_pos {F₁ F₃ : ℝ} (h₁ : 0 < F₁) (h₃ : 0 < F₃) (F₂ F₄ r : ℝ) :
    0 < twoExp F₁ F₂ F₃ F₄ r := by
  unfold twoExp; positivity

/-- The near-field factor `1 - e^{-F₀ r}` of Eq. 6 is in `(0, 1)` for `F₀ > 0`, `r > 0`. -/
theorem nearField_mem {F₀ r : ℝ} (h₀ : 0 < F₀) (hr : 0 < r) :
    0 < 1 - exp (-F₀ * r) ∧ 1 - exp (-F₀ * r) < 1 := by
  have h1 : exp (-F₀ * r) < 1 := by
    rw [← exp_zero]
    exact exp_lt_exp.2 (by nlinarith)
  exact ⟨by linarith, by linarith [exp_pos (-F₀ * r)]⟩

/-! ## Discrete weights over raster cells -/

section Discrete

variable {ι : Type*} (s : Finset ι) (W θ : ι → ℝ)

/-- Footprint-weighted mean `Σ Wᵢ θᵢ / Σ Wᵢ` (Schrön et al. 2017, Sect. 2.3). -/
noncomputable def weightedMean : ℝ := (∑ i ∈ s, W i * θ i) / ∑ i ∈ s, W i

variable {s W θ}

/-- Normalised discrete weights sum to 1. -/
theorem weights_sum_one (hpos : 0 < ∑ i ∈ s, W i) : ∑ i ∈ s, W i / ∑ j ∈ s, W j = 1 := by
  rw [← Finset.sum_div]
  exact div_self hpos.ne'

/-- The weighted mean lies between bounds of the cell values (non-negative weights). -/
theorem weightedMean_mem {lo hi : ℝ} (hW : ∀ i ∈ s, 0 ≤ W i) (hpos : 0 < ∑ i ∈ s, W i)
    (hθ : ∀ i ∈ s, lo ≤ θ i ∧ θ i ≤ hi) : lo ≤ weightedMean s W θ ∧ weightedMean s W θ ≤ hi := by
  unfold weightedMean
  constructor
  · rw [le_div_iff₀ hpos, Finset.mul_sum]
    apply Finset.sum_le_sum
    intro i hi'
    rw [mul_comm]
    exact mul_le_mul_of_nonneg_left (hθ i hi').1 (hW i hi')
  · rw [div_le_iff₀ hpos, Finset.mul_sum]
    apply Finset.sum_le_sum
    intro i hi'
    rw [mul_comm hi]
    exact mul_le_mul_of_nonneg_left (hθ i hi').2 (hW i hi')

end Discrete

end Munro.Physics.Footprint
