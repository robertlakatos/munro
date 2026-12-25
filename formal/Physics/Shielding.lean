import Mathlib.Analysis.SpecialFunctions.Pow.Deriv
import Mathlib.Analysis.SpecialFunctions.Trigonometric.Deriv
import Mathlib.Analysis.SpecialFunctions.Trigonometric.Inverse
import Mathlib.Analysis.SpecialFunctions.Exp

/-!
# Shielding of the neutron-producing flux by structures above the soil

`docs/physics_models.md`, section 4.8. The high-energy flux per solid angle is `I(e) ∝ sin(e)^m` at
elevation `e` (Dunne et al. 1999), and `dΩ = cos(e) de dφ`. The share of the flux arriving below the
elevation `e` is the CDF

* `F(e) = sin(e)^(m+1)` on `[0, π/2]`, with inverse `F⁻¹(u) = arcsin(u^(1/(m+1)))`.

The emulator uses `J` elevation cells of equal share, with edges `F⁻¹(j/J)` and the direction of cell `j`
at `F⁻¹((j + 1/2)/J)`, times `K` equal azimuth sectors. Every direction then carries the same share,
and the shielding factor is the plain mean `S = (1/D) Σ exp(-Xᵢ/Λ)` over the `D = J·K` directions.

We prove:
* `F` is the integral of the flux density: its derivative is `(m+1) sin(e)^m cos(e)`, and `F(0) = 0`,
  `F(π/2) = 1`, `F` is monotone on `[0, π/2]`;
* `F⁻¹` maps `[0, 1]` into `[0, π/2]` and inverts `F`, so every cell carries the share `1/J`;
* `0 < S ≤ 1` for non-negative mass thicknesses, `S = 1` without any matter, and `S` falls when any
  mass thickness grows;
* the footprint mean `Σ wᵢ Sᵢ` of factors in `(0, 1]` with weights summing to one lies in `(0, 1]`.
-/

namespace Munro.Physics.Shielding

open Real Set Finset

-- Exponent of the angular distribution, `m ≥ 0` (2.3 in the model).
variable {m : ℝ}

/-- Share of the flux arriving below the elevation `e`: `sin(e)^(m+1)`. -/
noncomputable def cdf (m e : ℝ) : ℝ := sin e ^ (m + 1)

/-- Elevation below which the share `u` of the flux arrives: `arcsin(u^(1/(m+1)))`. -/
noncomputable def invCdf (m u : ℝ) : ℝ := arcsin (u ^ (m + 1)⁻¹)

/-- Flux per unit elevation, normalised: `(m+1) sin(e)^m cos(e)`. -/
noncomputable def density (m e : ℝ) : ℝ := (m + 1) * sin e ^ m * cos e

lemma exponent_pos (hm : 0 ≤ m) : 0 < m + 1 := by linarith

/-- `F(0) = 0`. -/
theorem cdf_zero (hm : 0 ≤ m) : cdf m 0 = 0 := by
  simp [cdf, Real.zero_rpow (exponent_pos hm).ne']

/-- `F(π/2) = 1`. -/
theorem cdf_half_pi : cdf m (π / 2) = 1 := by
  simp [cdf]

/-- `F` is monotone on `[0, π/2]`. -/
theorem cdf_monotoneOn (hm : 0 ≤ m) : MonotoneOn (cdf m) (Icc 0 (π / 2)) := by
  intro a ha b hb hab
  have hsin : sin a ≤ sin b :=
    sin_le_sin_of_le_of_le_pi_div_two (by linarith [ha.1, pi_pos]) hb.2 hab
  have h0 : 0 ≤ sin a := sin_nonneg_of_nonneg_of_le_pi ha.1 (by linarith [ha.2, pi_pos])
  exact Real.rpow_le_rpow h0 hsin (exponent_pos hm).le

/-- `F` has the flux density as its derivative: `F` is the integral of the flux over elevation. -/
theorem hasDerivAt_cdf (hm : 0 ≤ m) (e : ℝ) : HasDerivAt (cdf m) (density m e) e := by
  have h := (hasDerivAt_sin e).rpow_const (p := m + 1) (Or.inr (by linarith))
  have hexp : m + 1 - 1 = m := by ring
  rw [hexp] at h
  have hf : cdf m = fun y => sin y ^ (m + 1) := rfl
  rw [hf]
  convert h using 1
  unfold density
  ring

lemma rpow_inv_mem (hm : 0 ≤ m) {u : ℝ} (hu : u ∈ Icc (0 : ℝ) 1) : u ^ (m + 1)⁻¹ ∈ Icc (0 : ℝ) 1 :=
  ⟨Real.rpow_nonneg hu.1 _, Real.rpow_le_one hu.1 hu.2 (inv_nonneg.2 (exponent_pos hm).le)⟩

/-- `F⁻¹` maps `[0, 1]` into `[0, π/2]`. -/
theorem invCdf_mem (hm : 0 ≤ m) {u : ℝ} (hu : u ∈ Icc (0 : ℝ) 1) : invCdf m u ∈ Icc 0 (π / 2) := by
  have h := rpow_inv_mem hm hu
  exact ⟨arcsin_nonneg.2 h.1, arcsin_le_pi_div_two _⟩

/-- `F(F⁻¹(u)) = u` on `[0, 1]`. -/
theorem cdf_invCdf (hm : 0 ≤ m) {u : ℝ} (hu : u ∈ Icc (0 : ℝ) 1) : cdf m (invCdf m u) = u := by
  have h := rpow_inv_mem hm hu
  unfold cdf invCdf
  rw [sin_arcsin (by linarith [h.1]) h.2]
  exact Real.rpow_inv_rpow hu.1 (exponent_pos hm).ne'

/-- Every elevation cell `[F⁻¹(j/J), F⁻¹((j+1)/J)]` carries the share `1/J` of the flux. -/
theorem cell_share (hm : 0 ≤ m) {J j : ℕ} (hJ : 0 < J) (hj : j < J) :
    cdf m (invCdf m ((j + 1 : ℝ) / J)) - cdf m (invCdf m ((j : ℝ) / J)) = 1 / J := by
  have hJ' : (0 : ℝ) < J := by exact_mod_cast hJ
  have hj' : (j : ℝ) + 1 ≤ J := by exact_mod_cast hj
  rw [cdf_invCdf hm ⟨by positivity, (div_le_one hJ').2 hj'⟩,
    cdf_invCdf hm ⟨by positivity, (div_le_one hJ').2 (by linarith)⟩]
  field_simp
  ring

/-! ## The shielding factor -/

/-- Mean of `exp(-Xᵢ/Λ)` over `n` equal-share directions. -/
noncomputable def factor (Λ : ℝ) {n : ℕ} (X : Fin n → ℝ) : ℝ := (∑ i, exp (-(X i) / Λ)) / n

/-- `S > 0`. -/
theorem factor_pos (Λ : ℝ) {n : ℕ} (hn : 0 < n) (X : Fin n → ℝ) : 0 < factor Λ X := by
  unfold factor
  have : (0 : ℝ) < ∑ i, exp (-(X i) / Λ) :=
    Finset.sum_pos (fun i _ => exp_pos _) ⟨⟨0, hn⟩, Finset.mem_univ _⟩
  positivity

/-- `S ≤ 1` for non-negative mass thicknesses and a positive attenuation length. -/
theorem factor_le_one {Λ : ℝ} (hΛ : 0 < Λ) {n : ℕ} (hn : 0 < n) (X : Fin n → ℝ) (hX : ∀ i, 0 ≤ X i) :
    factor Λ X ≤ 1 := by
  unfold factor
  have hn' : (0 : ℝ) < n := by exact_mod_cast hn
  rw [div_le_one hn']
  calc ∑ i, exp (-(X i) / Λ) ≤ ∑ _i : Fin n, (1 : ℝ) :=
        Finset.sum_le_sum fun i _ => exp_le_one_iff.2 (div_nonpos_of_nonpos_of_nonneg
          (neg_nonpos.2 (hX i)) hΛ.le)
    _ = n := by simp

/-- Without matter on any path, `S = 1`. -/
theorem factor_zero (Λ : ℝ) {n : ℕ} (hn : 0 < n) : factor Λ (fun _ : Fin n => (0 : ℝ)) = 1 := by
  unfold factor
  have hn' : (n : ℝ) ≠ 0 := by exact_mod_cast hn.ne'
  simp [hn']

/-- More matter on the paths never raises `S`. -/
theorem factor_antitone {Λ : ℝ} (hΛ : 0 < Λ) {n : ℕ} {X Y : Fin n → ℝ} (h : ∀ i, X i ≤ Y i) :
    factor Λ Y ≤ factor Λ X := by
  unfold factor
  apply div_le_div_of_nonneg_right _ (Nat.cast_nonneg n)
  exact Finset.sum_le_sum fun i _ => exp_le_exp.2 (div_le_div_of_nonneg_right (neg_le_neg (h i)) hΛ.le)

/-! ## Footprint mean -/

/-- The footprint mean `Σ wᵢ Sᵢ` of factors in `(0, 1]` with non-negative weights summing to one lies
in `(0, 1]`. -/
theorem footprint_mean_mem {n : ℕ} (w S : Fin n → ℝ) (hw : ∀ i, 0 ≤ w i) (hsum : ∑ i, w i = 1)
    (hS : ∀ i, 0 < S i ∧ S i ≤ 1) : 0 < ∑ i, w i * S i ∧ ∑ i, w i * S i ≤ 1 := by
  constructor
  · obtain ⟨k, -, hk⟩ : ∃ k ∈ Finset.univ, 0 < w k := by
      by_contra hneg
      simp only [not_exists, not_and, not_lt] at hneg
      have : ∑ i, w i ≤ 0 := Finset.sum_nonpos fun i hi => hneg i hi
      linarith
    exact lt_of_lt_of_le (mul_pos hk (hS k).1)
      (Finset.single_le_sum (f := fun i => w i * S i) (fun i _ => mul_nonneg (hw i) (hS i).1.le)
        (Finset.mem_univ k))
  · calc ∑ i, w i * S i ≤ ∑ i, w i := Finset.sum_le_sum fun i _ =>
          mul_le_of_le_one_right (hw i) (hS i).2
      _ = 1 := hsum

end Munro.Physics.Shielding
