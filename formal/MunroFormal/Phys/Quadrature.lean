/-!
# Numerical helpers for the physics vectors

Composite Simpson rule and bisection on IEEE 754 doubles. Used only to compute expected values of
integrals and roots in `tests/vectors/physics_*.json`; the generator checks each integral against
the same rule with twice the number of intervals, so the stated tolerances bound the quadrature
error, not only the rounding error.
-/

namespace Munro.Phys

/-- Composite Simpson rule for `f` on `[a, b]` with `n` intervals (`n` is rounded up to even). -/
def simpson (f : Float → Float) (a b : Float) (n : Nat) : Float := Id.run do
  let m := if n % 2 == 0 then max n 2 else n + 1
  let h := (b - a) / m.toFloat
  let mut acc := f a + f b
  for i in [1:m] do
    let w : Float := if i % 2 == 1 then 4.0 else 2.0
    acc := acc + w * f (a + i.toFloat * h)
  return acc * h / 3.0

/-- Bisection for an increasing function `g` with `g lo ≤ 0 ≤ g hi`; `steps` halvings. -/
def bisect (g : Float → Float) (lo hi : Float) (steps : Nat) : Float := Id.run do
  let mut a := lo
  let mut b := hi
  for _ in [0:steps] do
    let mid := 0.5 * (a + b)
    if g mid < 0.0 then a := mid else b := mid
  return 0.5 * (a + b)

/-- Relative difference `|x - y| / max(|x|, |y|)` (0 if both are 0). -/
def relDiff (x y : Float) : Float :=
  let s := max x.abs y.abs
  if s == 0.0 then 0.0 else (x - y).abs / s

end Munro.Phys
