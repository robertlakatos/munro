import Mathlib.Analysis.SpecialFunctions.Log.Basic
import Mathlib.Analysis.SpecialFunctions.ExpDeriv
import Mathlib.MeasureTheory.Integral.IntervalIntegral.Basic

/-!
# Continuous muon energy loss

`docs/physics_models.md`, section "Muon transport". The mean energy loss per opacity is
`-dE/dX = a(E) + b(E) · E` (PDG review "Passage of particles through matter", Eq. 34.39).

* With constant `a, b > 0` the loss equation has the closed-form solution
  `E(X) = (E₀ + a/b) · exp(-b X) - a/b`; a muon needs `E_min(ϱ) = (a/b) · (exp(b ϱ) - 1)` to cross
  the opacity `ϱ`, and a muon of energy `E₀` stops after `(1/b) · ln(1 + E₀ b / a)` (PDG Eq. 34.40).
* With a general positive stopping power `S(E)` (the PDG tables) the CSDA range is
  `R(T) = ∫₀ᵀ dE / S(E)`; `E_min` is its inverse, and the energy after crossing `X` is
  `E_min(R(T₀) - X)`.

The emulator uses the table form; the closed form gives exact test vectors.
-/

namespace Munro.Physics.EnergyLoss

open Real MeasureTheory

/-! ## Constant `a`, `b` -/

section Constant

variable {a b : ℝ}

/-- Energy after opacity `X`, starting from `E₀`. -/
noncomputable def energy (a b E₀ X : ℝ) : ℝ := (E₀ + a / b) * exp (-b * X) - a / b

/-- Minimum energy to cross the opacity `ϱ`. -/
noncomputable def eMin (a b ϱ : ℝ) : ℝ := a / b * (exp (b * ϱ) - 1)

/-- Mean range of a muon with energy `E₀` (PDG Eq. 34.40 with `E_μc = a/b`). -/
noncomputable def range (a b E₀ : ℝ) : ℝ := log (1 + E₀ / (a / b)) / b

theorem energy_zero (a b E₀ : ℝ) : energy a b E₀ 0 = E₀ := by simp [energy]

/-- `energy` solves the loss equation `dE/dX = -(a + b E)`. -/
theorem hasDerivAt_energy (hb : b ≠ 0) (E₀ X : ℝ) :
    HasDerivAt (energy a b E₀) (-(a + b * energy a b E₀ X)) X := by
  have h : HasDerivAt (fun X => exp (-b * X)) (exp (-b * X) * (-b)) X := by
    simpa using (hasDerivAt_id X).const_mul (-b) |>.exp
  have := (h.const_mul (E₀ + a / b)).sub_const (a / b)
  have e : -(a + b * energy a b E₀ X) = (E₀ + a / b) * (exp (-b * X) * -b) := by
    unfold energy
    field_simp
    ring
  rw [e]
  exact this

/-- Along a path the energy strictly decreases (for `E₀ ≥ 0`). -/
theorem energy_strictAnti (ha : 0 < a) (hb : 0 < b) {E₀ : ℝ} (hE : 0 ≤ E₀) :
    StrictAnti (energy a b E₀) := by
  intro X₁ X₂ h
  unfold energy
  have hc : 0 < E₀ + a / b := by positivity
  have : exp (-b * X₂) < exp (-b * X₁) := exp_lt_exp.2 (by nlinarith)
  nlinarith

/-- Crossing `X₁` and then `X₂` is the same as crossing `X₁ + X₂`. -/
theorem energy_add (E₀ X₁ X₂ : ℝ) :
    energy a b (energy a b E₀ X₁) X₂ = energy a b E₀ (X₁ + X₂) := by
  unfold energy
  rw [show -b * (X₁ + X₂) = -b * X₁ + -b * X₂ by ring, exp_add]
  ring

theorem eMin_zero (a b : ℝ) : eMin a b 0 = 0 := by simp [eMin]

/-- `E_min` is strictly increasing in the opacity. -/
theorem eMin_strictMono (ha : 0 < a) (hb : 0 < b) : StrictMono (eMin a b) := by
  intro x y h
  unfold eMin
  have : exp (b * x) < exp (b * y) := exp_lt_exp.2 (by nlinarith)
  have hab : 0 < a / b := div_pos ha hb
  nlinarith

/-- `E_min` is non-negative for non-negative opacity. -/
theorem eMin_nonneg (ha : 0 < a) (hb : 0 < b) {ϱ : ℝ} (hϱ : 0 ≤ ϱ) : 0 ≤ eMin a b ϱ := by
  rw [← eMin_zero a b]
  exact (eMin_strictMono ha hb).monotone hϱ

/-- A muon starting with `E_min(ϱ)` has exactly zero energy left after `ϱ`. -/
theorem energy_eMin (ϱ : ℝ) : energy a b (eMin a b ϱ) ϱ = 0 := by
  unfold energy eMin
  rw [show a / b * (exp (b * ϱ) - 1) + a / b = a / b * exp (b * ϱ) by ring, mul_assoc,
    ← exp_add, show b * ϱ + -b * ϱ = 0 by ring, exp_zero]
  ring

/-- The range of a muon with `E_min(ϱ)` is `ϱ` (consistency with PDG Eq. 34.40). -/
theorem range_eMin (ha : 0 < a) (hb : 0 < b) (ϱ : ℝ) : range a b (eMin a b ϱ) = ϱ := by
  unfold range eMin
  have hab : a / b ≠ 0 := (div_pos ha hb).ne'
  rw [mul_div_cancel_left₀ _ hab, add_sub_cancel, log_exp]
  field_simp

/-- `E_min` of two consecutive segments: entering with `E_min(ϱ₁ + ϱ₂)` leaves exactly
`E_min(ϱ₂)` after the first segment. -/
theorem energy_eMin_add (ϱ₁ ϱ₂ : ℝ) :
    energy a b (eMin a b (ϱ₁ + ϱ₂)) ϱ₁ = eMin a b ϱ₂ := by
  unfold energy eMin
  rw [show a / b * (exp (b * (ϱ₁ + ϱ₂)) - 1) + a / b = a / b * exp (b * (ϱ₁ + ϱ₂)) by ring,
    mul_assoc, ← exp_add, show b * (ϱ₁ + ϱ₂) + -b * ϱ₁ = b * ϱ₂ by ring]
  ring

end Constant

/-! ## General stopping power (table form) -/

section Table

/-- CSDA range for the stopping power `S` (opacity per energy). -/
noncomputable def csdaRange (S : ℝ → ℝ) (T : ℝ) : ℝ := ∫ E in (0 : ℝ)..T, 1 / S E

/-- With a continuous positive stopping power the CSDA range is strictly increasing. -/
theorem csdaRange_strictMono {S : ℝ → ℝ} (hc : Continuous S) (hpos : ∀ E, 0 < S E) :
    StrictMono (csdaRange S) := by
  have hcont : Continuous fun E => 1 / S E := continuous_const.div hc fun E => (hpos E).ne'
  intro T₁ T₂ h
  unfold csdaRange
  rw [← intervalIntegral.integral_add_adjacent_intervals (hcont.intervalIntegrable 0 T₁)
    (hcont.intervalIntegrable T₁ T₂)]
  have : 0 < ∫ E in T₁..T₂, 1 / S E :=
    intervalIntegral.intervalIntegral_pos_of_pos_on (hcont.intervalIntegrable _ _)
      (fun E _ => one_div_pos.2 (hpos E)) h
  linarith

/-- Any right inverse `E_min` of a strictly increasing range (`R (E_min ϱ) = ϱ`) is strictly
increasing: more opacity always needs more energy. -/
theorem eMin_strictMono_of_range {R Emin : ℝ → ℝ} (hR : StrictMono R)
    (hinv : ∀ ϱ, R (Emin ϱ) = ϱ) : StrictMono Emin := by
  intro x y h
  rw [← hR.lt_iff_lt, hinv, hinv]
  exact h

/-- Along a path the energy `E_min(R(T₀) - X)` never increases with the crossed opacity `X`. -/
theorem energy_along_path_antitone {R Emin : ℝ → ℝ} (hR : StrictMono R)
    (hinv : ∀ ϱ, R (Emin ϱ) = ϱ) (T₀ : ℝ) : Antitone fun X => Emin (R T₀ - X) := by
  intro X₁ X₂ h
  exact (eMin_strictMono_of_range hR hinv).monotone (by linarith)

/-- Energy needed at the entry of a segment of opacity `ϱ` to leave it with `T`:
`E_min(R(T) + ϱ)`. It is monotone in both the exit energy and the opacity, so stacking materials
(applied from the detector upwards) keeps `E_min` monotone in every segment. -/
theorem entry_energy_mono {R Emin : ℝ → ℝ} (hR : StrictMono R) (hinv : ∀ ϱ, R (Emin ϱ) = ϱ)
    {T T' ϱ ϱ' : ℝ} (hT : T ≤ T') (hϱ : ϱ ≤ ϱ') : Emin (R T + ϱ) ≤ Emin (R T' + ϱ') :=
  (eMin_strictMono_of_range hR hinv).monotone (add_le_add (hR.monotone hT) hϱ)

end Table

end Munro.Physics.EnergyLoss
