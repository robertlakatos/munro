import Mathlib.Analysis.SpecialFunctions.Exp

/-!
# Neutron calibration function and correction factors

`docs/physics_models.md`, sections "Calibration function" and "Correction factors".

* Calibration (Desilets et al. 2010 as given by Zreda et al. 2012, Eq. 4):
  `θ = a₀ / (N/N₀ - a₁) - a₂`; the emulator uses its forward form `N/N₀ = a₀ / (θ + a₂) + a₁`.
* Forward correction factors applied to the expected count rate, each `1` at reference
  conditions (Zreda et al. 2012, Eqs. 5–7):
  pressure `exp((P₀ - P)/L)`, water vapour `1 / (1 + α (ρᵥ - ρᵥ_ref))`, incoming intensity `I/I₀`.
-/

namespace Munro.Physics.Neutron

open Real

/-! ## Calibration function -/

section Calibration

variable {a₀ a₁ a₂ : ℝ}

/-- Relative count rate `N/N₀` for the gravimetric water equivalent `θ`. -/
noncomputable def relativeRate (a₀ a₁ a₂ θ : ℝ) : ℝ := a₀ / (θ + a₂) + a₁

/-- Water equivalent from the relative count rate (the published direction). -/
noncomputable def waterEquivalent (a₀ a₁ a₂ x : ℝ) : ℝ := a₀ / (x - a₁) - a₂

/-- The forward function inverts the published calibration function (`a₀ ≠ 0`; no condition on
`θ` is needed because Lean's `x / 0 = 0` makes both sides `-a₂` at the pole). -/
theorem waterEquivalent_relativeRate (h₀ : a₀ ≠ 0) (θ : ℝ) :
    waterEquivalent a₀ a₁ a₂ (relativeRate a₀ a₁ a₂ θ) = θ := by
  unfold waterEquivalent relativeRate
  rw [add_sub_cancel_right, div_div_eq_mul_div, mul_div_cancel_left₀ _ h₀,
    add_sub_cancel_right]

/-- And conversely: the published function inverts the forward one. -/
theorem relativeRate_waterEquivalent (h₀ : a₀ ≠ 0) (x : ℝ) :
    relativeRate a₀ a₁ a₂ (waterEquivalent a₀ a₁ a₂ x) = x := by
  unfold waterEquivalent relativeRate
  rw [sub_add_cancel, div_div_eq_mul_div, mul_div_cancel_left₀ _ h₀, sub_add_cancel]

/-- More water means fewer neutrons: `N/N₀` strictly decreases for `θ > -a₂`. -/
theorem relativeRate_strictAntiOn (h₀ : 0 < a₀) :
    StrictAntiOn (relativeRate a₀ a₁ a₂) (Set.Ioi (-a₂)) := by
  intro x hx y hy h
  have hx' : 0 < x + a₂ := by simp only [Set.mem_Ioi] at hx; linarith
  unfold relativeRate
  have : a₀ / (y + a₂) < a₀ / (x + a₂) := div_lt_div_of_pos_left h₀ hx' (by linarith)
  linarith

/-- The relative rate stays above the asymptote `a₁`. -/
theorem relativeRate_gt (h₀ : 0 < a₀) {θ : ℝ} (hθ : -a₂ < θ) : a₁ < relativeRate a₀ a₁ a₂ θ := by
  unfold relativeRate
  have : 0 < a₀ / (θ + a₂) := div_pos h₀ (by linarith)
  linarith

end Calibration

/-! ## Correction factors -/

/-- Forward pressure factor `exp((P₀ - P)/L)`. -/
noncomputable def pressureFactor (P₀ L P : ℝ) : ℝ := exp ((P₀ - P) / L)

/-- Forward water-vapour factor `1 / (1 + α (ρᵥ - ρᵥ_ref))`. -/
noncomputable def vapourFactor (α ρref ρ : ℝ) : ℝ := 1 / (1 + α * (ρ - ρref))

/-- Forward incoming-intensity factor `I / I₀`. -/
noncomputable def intensityFactor (I₀ I : ℝ) : ℝ := I / I₀

/-- Product of the three forward factors. -/
noncomputable def combinedFactor (P₀ L α ρref I₀ P ρ I : ℝ) : ℝ :=
  pressureFactor P₀ L P * vapourFactor α ρref ρ * intensityFactor I₀ I

theorem pressureFactor_pos (P₀ L P : ℝ) : 0 < pressureFactor P₀ L P := exp_pos _

theorem pressureFactor_ref (P₀ L : ℝ) : pressureFactor P₀ L P₀ = 1 := by
  simp [pressureFactor]

/-- Higher pressure means fewer neutrons. -/
theorem pressureFactor_strictAnti {P₀ L : ℝ} (hL : 0 < L) : StrictAnti (pressureFactor P₀ L) := by
  intro P₁ P₂ h
  unfold pressureFactor
  exact exp_lt_exp.2 (div_lt_div_of_pos_right (by linarith) hL)

/-- The vapour factor is positive while `1 + α (ρ - ρref) > 0` (always for physical humidity). -/
theorem vapourFactor_pos {α ρref ρ : ℝ} (h : 0 < 1 + α * (ρ - ρref)) : 0 < vapourFactor α ρref ρ :=
  one_div_pos.2 h

theorem vapourFactor_ref (α ρref : ℝ) : vapourFactor α ρref ρref = 1 := by
  simp [vapourFactor]

/-- More water vapour means fewer neutrons (`α > 0`, on the physical domain). -/
theorem vapourFactor_strictAntiOn {α ρref : ℝ} (hα : 0 < α) :
    StrictAntiOn (vapourFactor α ρref) {ρ | 0 < 1 + α * (ρ - ρref)} := by
  intro x hx y _ h
  unfold vapourFactor
  exact one_div_lt_one_div_of_lt hx (by nlinarith)

theorem intensityFactor_pos {I₀ I : ℝ} (h₀ : 0 < I₀) (h : 0 < I) : 0 < intensityFactor I₀ I :=
  div_pos h h₀

theorem intensityFactor_ref {I₀ : ℝ} (h₀ : I₀ ≠ 0) : intensityFactor I₀ I₀ = 1 :=
  div_self h₀

/-- The combined factor is positive on the physical domain. -/
theorem combinedFactor_pos {P₀ L α ρref I₀ P ρ I : ℝ} (hv : 0 < 1 + α * (ρ - ρref))
    (h₀ : 0 < I₀) (hI : 0 < I) : 0 < combinedFactor P₀ L α ρref I₀ P ρ I := by
  unfold combinedFactor
  have := pressureFactor_pos P₀ L P
  have := vapourFactor_pos hv
  have := intensityFactor_pos h₀ hI
  positivity

/-- The combined factor is 1 at reference conditions. -/
theorem combinedFactor_ref {P₀ L α ρref I₀ : ℝ} (h₀ : I₀ ≠ 0) :
    combinedFactor P₀ L α ρref I₀ P₀ ρref I₀ = 1 := by
  simp [combinedFactor, pressureFactor_ref, vapourFactor_ref, intensityFactor_ref h₀]

end Munro.Physics.Neutron
