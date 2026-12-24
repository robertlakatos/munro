import Mathlib.MeasureTheory.Integral.Bochner.Set
import Mathlib.MeasureTheory.Measure.Lebesgue.Basic

/-!
# Muon survival probability

`docs/physics_models.md`, section "Survival probability". For a fixed direction the fraction of
the open-sky flux that crosses the opacity `ϱ` is

`P(ϱ) = G(E_min(ϱ)) / G(E_min(0))`, with `G(E) = ∫_{[E, ∞)} φ`,

`φ ≥ 0` the differential flux in energy and `E_min` the monotone threshold of
`Physics/EnergyLoss.lean`. `E_min(0)` is the detector's own threshold.
-/

namespace Munro.Physics.Survival

open MeasureTheory Set Filter

/-- Integral flux above the energy `E`. -/
noncomputable def integralFlux (φ : ℝ → ℝ) (E : ℝ) : ℝ := ∫ x in Ici E, φ x

/-- Survival probability through the opacity `ϱ`. -/
noncomputable def survival (φ : ℝ → ℝ) (Emin : ℝ → ℝ) (ϱ : ℝ) : ℝ :=
  integralFlux φ (Emin ϱ) / integralFlux φ (Emin 0)

variable {φ : ℝ → ℝ} {Emin : ℝ → ℝ}

theorem integralFlux_nonneg (hφ : ∀ x, 0 ≤ φ x) (E : ℝ) : 0 ≤ integralFlux φ E :=
  setIntegral_nonneg measurableSet_Ici fun x _ => hφ x

/-- The integral flux is antitone in the threshold energy. -/
theorem integralFlux_antitone (hφ : ∀ x, 0 ≤ φ x) (hi : Integrable φ) :
    Antitone (integralFlux φ) := by
  intro E₁ E₂ h
  exact setIntegral_mono_set hi.integrableOn (ae_of_all _ fun x => hφ x)
    (Eventually.of_forall fun x (hx : x ∈ Ici E₂) => Ici_subset_Ici.2 h hx)

/-- Survival is non-increasing in opacity. -/
theorem survival_antitone (hφ : ∀ x, 0 ≤ φ x) (hi : Integrable φ) (hE : Monotone Emin) :
    Antitone (survival φ Emin) := by
  intro ϱ₁ ϱ₂ h
  unfold survival
  exact div_le_div_of_nonneg_right (integralFlux_antitone hφ hi (hE h))
    (integralFlux_nonneg hφ _)

/-- Survival equals 1 at zero opacity (if any flux passes the detector threshold). -/
theorem survival_zero (hpos : 0 < integralFlux φ (Emin 0)) : survival φ Emin 0 = 1 :=
  div_self hpos.ne'

/-- Survival lies in `[0, 1]` for non-negative opacity. -/
theorem survival_mem (hφ : ∀ x, 0 ≤ φ x) (hi : Integrable φ) (hE : Monotone Emin)
    (hpos : 0 < integralFlux φ (Emin 0)) {ϱ : ℝ} (hϱ : 0 ≤ ϱ) :
    survival φ Emin ϱ ∈ Icc 0 1 := by
  refine ⟨div_nonneg (integralFlux_nonneg hφ _) hpos.le, ?_⟩
  rw [← survival_zero hpos]
  exact survival_antitone hφ hi hE hϱ

end Munro.Physics.Survival
