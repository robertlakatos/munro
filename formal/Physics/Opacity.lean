import Mathlib.MeasureTheory.Integral.IntervalIntegral.Basic

/-!
# Opacity along a path

`docs/physics_models.md`, section "Opacity". The opacity of the path segment `[s₀, s₁]` (m) is
`ϱ = ∫ ρ(s) ds` in kg/m², with `ρ` the density in kg/m³ along the ray. Meshes in the scene give
a piecewise-constant density; the emulator sums `ρᵢ · Lᵢ` over the crossed segments.
-/

namespace Munro.Physics.Opacity

open MeasureTheory

/-- Opacity of the path segment `[s₀, s₁]` through the density profile `ρ`. -/
noncomputable def opacity (ρ : ℝ → ℝ) (s₀ s₁ : ℝ) : ℝ := ∫ s in s₀..s₁, ρ s

/-- Opacity is additive over consecutive path segments. -/
theorem opacity_add (ρ : ℝ → ℝ) {a b c : ℝ} (hab : IntervalIntegrable ρ volume a b)
    (hbc : IntervalIntegrable ρ volume b c) :
    opacity ρ a b + opacity ρ b c = opacity ρ a c :=
  intervalIntegral.integral_add_adjacent_intervals hab hbc

/-- Opacity of a forward segment through non-negative density is non-negative. -/
theorem opacity_nonneg (ρ : ℝ → ℝ) {a b : ℝ} (hab : a ≤ b) (hρ : ∀ s ∈ Set.Icc a b, 0 ≤ ρ s) :
    0 ≤ opacity ρ a b :=
  intervalIntegral.integral_nonneg hab hρ

/-- Extending a path never lowers its opacity (non-negative density). -/
theorem opacity_mono (ρ : ℝ → ℝ) {a b c : ℝ} (hbc : b ≤ c) (hab : IntervalIntegrable ρ volume a b)
    (hbc' : IntervalIntegrable ρ volume b c) (hρ : ∀ s ∈ Set.Icc b c, 0 ≤ ρ s) :
    opacity ρ a b ≤ opacity ρ a c := by
  rw [← opacity_add ρ hab hbc']
  linarith [opacity_nonneg ρ hbc hρ]

/-- One crossed mesh segment: density (kg/m³) and path length (m). -/
structure Segment where
  density_kg_m3 : ℝ
  length_m : ℝ

/-- Opacity of a list of crossed segments, `Σ ρᵢ · Lᵢ` (what the emulator computes). -/
def segmentOpacity (segs : List Segment) : ℝ :=
  (segs.map fun s => s.density_kg_m3 * s.length_m).sum

/-- The segment sum is additive under concatenation of paths. -/
theorem segmentOpacity_append (p q : List Segment) :
    segmentOpacity (p ++ q) = segmentOpacity p + segmentOpacity q := by
  simp [segmentOpacity]

/-- The segment sum is non-negative when every density and length is. -/
theorem segmentOpacity_nonneg (segs : List Segment)
    (h : ∀ s ∈ segs, 0 ≤ s.density_kg_m3 ∧ 0 ≤ s.length_m) : 0 ≤ segmentOpacity segs := by
  unfold segmentOpacity
  apply List.sum_nonneg
  intro x hx
  obtain ⟨s, hs, rfl⟩ := List.mem_map.1 hx
  exact mul_nonneg (h s hs).1 (h s hs).2

/-- A constant density over `[a, b]` gives `ρ · (b - a)`: the segment sum is the integral of the
piecewise-constant profile. -/
theorem opacity_const (ρ₀ a b : ℝ) : opacity (fun _ => ρ₀) a b = ρ₀ * (b - a) := by
  simp [opacity, mul_comm]

end Munro.Physics.Opacity
