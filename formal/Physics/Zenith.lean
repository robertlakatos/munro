import Mathlib.Analysis.SpecialFunctions.Pow.Real
import Mathlib.Analysis.SpecialFunctions.Trigonometric.Inverse
import Mathlib.Analysis.SpecialFunctions.Trigonometric.Deriv
import Mathlib.MeasureTheory.Integral.IntervalIntegral.FundThmCalculus
import Mathlib.MeasureTheory.Measure.Lebesgue.Basic

/-!
# Zenith-angle sampler by inverse CDF

`docs/physics_models.md`, section "Zenith-angle sampling". The target density on `[0, θmax]` is
proportional to `cos(θ)^n · sin(θ)`. `n = 2` is the `cos²θ` intensity of the PDG review per solid
angle (`dΩ = sin θ dθ dφ`); `n = 3` adds the `cos θ` of muons crossing a horizontal plane.

* CDF: `F(θ) = (1 - cos(θ)^(n+1)) / (1 - cos(θmax)^(n+1))`
* inverse: `F⁻¹(u) = arccos ((1 - u · (1 - cos(θmax)^(n+1)))^(1/(n+1)))`

We prove that `F` is the integral of the normalised density, that `F⁻¹` inverts `F` on
`[0, 1]` and `[0, θmax]`, and that `F⁻¹` applied to a uniform variable on `[0, 1]` has CDF `F`,
i.e. the sampler produces exactly the target density.
-/

namespace Munro.Physics.Zenith

open Real Set MeasureTheory

variable (n : ℕ) (θmax : ℝ)

/-- Normalisation `1 - cos(θmax)^(n+1)`. -/
noncomputable def norm : ℝ := 1 - cos θmax ^ (n + 1)

/-- Unnormalised density `(n+1) · cos(θ)^n · sin(θ)`. -/
noncomputable def density (θ : ℝ) : ℝ := (n + 1) * cos θ ^ n * sin θ

/-- CDF on `[0, θmax]`. -/
noncomputable def cdf (θ : ℝ) : ℝ := (1 - cos θ ^ (n + 1)) / norm n θmax

/-- Inverse CDF. -/
noncomputable def invCdf (u : ℝ) : ℝ :=
  arccos ((1 - u * norm n θmax) ^ (((n + 1 : ℕ) : ℝ)⁻¹))

/-- Domain of the maximum angle: `0 < θmax ≤ π/2`. -/
structure Admissible : Prop where
  pos : 0 < θmax
  le : θmax ≤ π / 2

variable {n θmax}

lemma cos_nonneg_of_mem (h : Admissible θmax) {θ : ℝ} (hθ : θ ∈ Icc 0 θmax) : 0 ≤ cos θ :=
  cos_nonneg_of_mem_Icc ⟨by linarith [hθ.1, pi_pos], hθ.2.trans h.le⟩

lemma cos_max_nonneg (h : Admissible θmax) : 0 ≤ cos θmax :=
  cos_nonneg_of_mem h ⟨h.pos.le, le_rfl⟩

lemma cos_max_lt_one (h : Admissible θmax) : cos θmax < 1 := by
  have h1 : cos θmax < cos 0 :=
    strictAntiOn_cos ⟨le_rfl, pi_pos.le⟩ ⟨h.pos.le, h.le.trans (by linarith [pi_pos])⟩ h.pos
  simpa using h1

lemma norm_pos (h : Admissible θmax) : 0 < norm n θmax := by
  unfold norm
  have : cos θmax ^ (n + 1) < 1 :=
    pow_lt_one₀ (cos_max_nonneg h) (cos_max_lt_one h) (Nat.succ_ne_zero n)
  linarith

lemma norm_le_one (h : Admissible θmax) : norm n θmax ≤ 1 := by
  unfold norm
  have := pow_nonneg (cos_max_nonneg h) (n + 1)
  linarith

/-- `F(0) = 0`. -/
theorem cdf_zero : cdf n θmax 0 = 0 := by simp [cdf]

/-- `F(θmax) = 1`. -/
theorem cdf_max (h : Admissible θmax) : cdf n θmax θmax = 1 :=
  div_self (norm_pos h).ne'

/-- `F` has the normalised density as its derivative everywhere. -/
theorem hasDerivAt_cdf (θ : ℝ) :
    HasDerivAt (cdf n θmax) (density n θ / norm n θmax) θ := by
  have hc : HasDerivAt (fun t => cos t ^ (n + 1)) (((n + 1 : ℕ) : ℝ) * cos θ ^ n * (-sin θ)) θ := by
    have := (hasDerivAt_pow (n + 1) (cos θ)).comp θ (hasDerivAt_cos θ)
    simpa [Function.comp_def] using this
  have h1 : HasDerivAt (fun t => 1 - cos t ^ (n + 1)) (-(((n + 1 : ℕ) : ℝ) * cos θ ^ n * (-sin θ))) θ :=
    (hc.const_sub 1)
  have h2 := h1.div_const (norm n θmax)
  have e : density n θ / norm n θmax =
      -(((n + 1 : ℕ) : ℝ) * cos θ ^ n * (-sin θ)) / norm n θmax := by
    unfold density
    push_cast
    ring
  rw [e]
  exact h2

lemma density_continuous : Continuous (density n) := by
  unfold density; fun_prop

/-- `F(θ)` is the integral of the normalised density from 0 to θ. -/
theorem integral_density (θ : ℝ) :
    ∫ t in (0 : ℝ)..θ, density n t / norm n θmax = cdf n θmax θ := by
  rw [intervalIntegral.integral_eq_sub_of_hasDerivAt (fun t _ => hasDerivAt_cdf t)
    ((density_continuous.div_const _).intervalIntegrable _ _), cdf_zero, sub_zero]

/-- The density is non-negative on `[0, θmax]`. -/
theorem density_nonneg (h : Admissible θmax) {θ : ℝ} (hθ : θ ∈ Icc 0 θmax) :
    0 ≤ density n θ / norm n θmax := by
  apply div_nonneg _ (norm_pos h).le
  unfold density
  have hs : 0 ≤ sin θ := sin_nonneg_of_nonneg_of_le_pi hθ.1 (by linarith [hθ.2, h.le, pi_pos])
  have := pow_nonneg (cos_nonneg_of_mem h hθ) n
  positivity

/-- `F` is strictly increasing on `[0, θmax]`. -/
theorem cdf_strictMonoOn (h : Admissible θmax) : StrictMonoOn (cdf n θmax) (Icc 0 θmax) := by
  intro a ha b hb hab
  unfold cdf
  apply div_lt_div_of_pos_right _ (norm_pos h)
  have hpi : θmax ≤ π := h.le.trans (by linarith [pi_pos])
  have hcos : cos b < cos a := strictAntiOn_cos ⟨ha.1, ha.2.trans hpi⟩ ⟨hb.1, hb.2.trans hpi⟩ hab
  have : cos b ^ (n + 1) < cos a ^ (n + 1) :=
    pow_lt_pow_left₀ hcos (cos_nonneg_of_mem h hb) (Nat.succ_ne_zero n)
  linarith

/-- `F` maps `[0, θmax]` into `[0, 1]`. -/
theorem cdf_mem (h : Admissible θmax) {θ : ℝ} (hθ : θ ∈ Icc 0 θmax) : cdf n θmax θ ∈ Icc 0 1 := by
  have h0 := (cdf_strictMonoOn (n := n) h).monotoneOn ⟨le_rfl, h.pos.le⟩ hθ hθ.1
  have h1 := (cdf_strictMonoOn (n := n) h).monotoneOn hθ ⟨h.pos.le, le_rfl⟩ hθ.2
  rw [cdf_zero] at h0
  rw [cdf_max h] at h1
  exact ⟨h0, h1⟩

/-- `F⁻¹` maps `[0, 1]` into `[0, θmax]` and `F (F⁻¹ u) = u`. -/
theorem cdf_invCdf (h : Admissible θmax) {u : ℝ} (hu : u ∈ Icc 0 1) :
    invCdf n θmax u ∈ Icc 0 θmax ∧ cdf n θmax (invCdf n θmax u) = u := by
  set Z := norm n θmax
  have hZ : 0 < Z := norm_pos h
  have hZ1 : Z ≤ 1 := norm_le_one h
  set y := 1 - u * Z with hy
  have hk : (n + 1 : ℕ) ≠ 0 := Nat.succ_ne_zero n
  have hy0 : 0 ≤ y := by nlinarith [hu.1, hu.2]
  have hy1 : y ≤ 1 := by nlinarith [hu.1]
  set w := y ^ (((n + 1 : ℕ) : ℝ)⁻¹) with hw
  have hw0 : 0 ≤ w := rpow_nonneg hy0 _
  have hwk : w ^ (n + 1) = y := rpow_inv_natCast_pow hy0 hk
  have hw1 : w ≤ 1 := by
    by_contra hc
    have : 1 < w ^ (n + 1) := one_lt_pow₀ (not_le.mp hc) hk
    linarith
  have hcos : cos (arccos w) = w := cos_arccos (by linarith) hw1
  refine ⟨⟨arccos_nonneg w, ?_⟩, ?_⟩
  · -- arccos w ≤ θmax ⇔ cos θmax ≤ w
    have hcm : cos θmax ^ (n + 1) ≤ w ^ (n + 1) := by
      rw [hwk, hy]
      have : cos θmax ^ (n + 1) = 1 - Z := by simp [Z, norm]
      nlinarith [hu.2]
    have hle : cos θmax ≤ w := (pow_le_pow_iff_left₀ (cos_max_nonneg h) hw0 hk).1 hcm
    have hθ : θmax ≤ π := h.le.trans (by linarith [pi_pos])
    calc arccos w ≤ arccos (cos θmax) := arccos_le_arccos hle
      _ = θmax := arccos_cos h.pos.le hθ
  · show (1 - cos (arccos w) ^ (n + 1)) / Z = u
    rw [hcos, hwk, hy, sub_sub_cancel]
    exact mul_div_cancel_right₀ u hZ.ne'

/-- `F⁻¹ (F θ) = θ` on `[0, θmax]`. -/
theorem invCdf_cdf (h : Admissible θmax) {θ : ℝ} (hθ : θ ∈ Icc 0 θmax) :
    invCdf n θmax (cdf n θmax θ) = θ := by
  have hZ := norm_pos (n := n) h
  have hk : (n + 1 : ℕ) ≠ 0 := Nat.succ_ne_zero n
  have hc := cos_nonneg_of_mem h hθ
  have hy : 1 - cdf n θmax θ * norm n θmax = cos θ ^ (n + 1) := by
    unfold cdf
    field_simp
    ring
  unfold invCdf
  rw [hy, pow_rpow_inv_natCast hc hk]
  exact arccos_cos hθ.1 (hθ.2.trans (h.le.trans (by linarith [pi_pos])))

/-- `F⁻¹` is monotone on `[0, 1]`. -/
theorem invCdf_monotoneOn (h : Admissible θmax) : MonotoneOn (invCdf n θmax) (Icc 0 1) := by
  intro a ha b hb hab
  by_contra hc
  have := cdf_strictMonoOn (n := n) h (cdf_invCdf h hb).1 (cdf_invCdf h ha).1 (not_le.mp hc)
  rw [(cdf_invCdf h ha).2, (cdf_invCdf h hb).2] at this
  linarith

/-- Sampler correctness: for `U` uniform on `[0, 1]`, `P(F⁻¹(U) ≤ θ) = F(θ)` for every
`θ ∈ [0, θmax]`. Together with `integral_density`, `F⁻¹(U)` has exactly the target density. -/
theorem sampler_cdf (h : Admissible θmax) {θ : ℝ} (hθ : θ ∈ Icc 0 θmax) :
    volume {u ∈ Icc (0 : ℝ) 1 | invCdf n θmax u ≤ θ} = ENNReal.ofReal (cdf n θmax θ) := by
  have hF := cdf_mem (n := n) h hθ
  have hset : {u ∈ Icc (0 : ℝ) 1 | invCdf n θmax u ≤ θ} = Icc 0 (cdf n θmax θ) := by
    ext u
    simp only [mem_ofPred_eq, mem_Icc]
    constructor
    · rintro ⟨hu, hle⟩
      refine ⟨hu.1, ?_⟩
      have := (cdf_strictMonoOn (n := n) h).monotoneOn (cdf_invCdf h hu).1 hθ hle
      rwa [(cdf_invCdf h hu).2] at this
    · rintro ⟨h0, hle⟩
      have hu : u ∈ Icc (0 : ℝ) 1 := ⟨h0, hle.trans hF.2⟩
      refine ⟨⟨hu.1, hu.2⟩, ?_⟩
      have := invCdf_monotoneOn (n := n) h hu hF hle
      rwa [invCdf_cdf h hθ] at this
  rw [hset, Real.volume_Icc, sub_zero]

end Munro.Physics.Zenith
