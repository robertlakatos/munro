/-!
# Capsule and round counts

All quantities are natural numbers; times are integer seconds.

* `ceilDiv a b` is `⌈a / b⌉` for `b > 0` (and `0` for `b = 0`).
* `capsulesNeeded n tPos tMove tWindow = ⌈n·(tPos + tMove) / tWindow⌉`: with `n` positions, a
  measurement time `tPos` and a move time `tMove` per position, this many capsules measuring in
  parallel finish within the time window `tWindow`.
* `roundsNeeded n k = ⌈n / k⌉`: rounds of a plan that places `k` capsules per round.

The task card also names `positionsNeeded`; the number of positions `n` is an input here, because
it comes from the geometric coverage planner (T08); QUESTIONS.md Q10.
-/

namespace Munro.CapsuleCount

/-- `⌈a / b⌉` on natural numbers; `0` when `b = 0` (natural-number division by zero). -/
def ceilDiv (a b : Nat) : Nat := (a + b - 1) / b

/-- `ceilDiv a b` is the least `k` with `a ≤ k * b` (Galois connection with multiplication). -/
theorem ceilDiv_le_iff {a b k : Nat} (hb : 0 < b) : ceilDiv a b ≤ k ↔ a ≤ k * b := by
  unfold ceilDiv
  rw [← Nat.lt_succ_iff, Nat.div_lt_iff_lt_mul hb, Nat.succ_mul]
  omega

/-- Upper bound: `a ≤ ceilDiv a b * b`. -/
theorem le_ceilDiv_mul {a b : Nat} (hb : 0 < b) : a ≤ ceilDiv a b * b :=
  (ceilDiv_le_iff hb).mp (Nat.le_refl _)

/-- Minimality: below `ceilDiv a b`, `k * b` does not reach `a`. -/
theorem mul_lt_of_lt_ceilDiv {a b k : Nat} (hb : 0 < b) (hk : k < ceilDiv a b) : k * b < a := by
  have := mt (ceilDiv_le_iff (a := a) (k := k) hb).mpr
  omega

/-- Capsules needed so that `n` positions fit into the window: `⌈n·(tPos+tMove)/tWindow⌉`. -/
def capsulesNeeded (n tPos tMove tWindow : Nat) : Nat := ceilDiv (n * (tPos + tMove)) tWindow

/-- Rounds of a plan with `k` capsules per round: `⌈n / k⌉`. -/
def roundsNeeded (n k : Nat) : Nat := ceilDiv n k

/-- Fewer capsules than positions (`k < n`) whenever a position takes time, the window holds at
least two positions per capsule, and there are at least two positions. -/
theorem capsulesNeeded_lt {n tPos tMove tWindow : Nat} (hc : 0 < tPos + tMove)
    (hw : 2 * (tPos + tMove) ≤ tWindow) (hn : 2 ≤ n) : capsulesNeeded n tPos tMove tWindow < n := by
  unfold capsulesNeeded
  generalize tPos + tMove = c at hc hw
  have hw0 : 0 < tWindow := by omega
  obtain ⟨m, rfl⟩ : ∃ m, n = m + 2 := ⟨n - 2, by omega⟩
  -- ceilDiv (n*c) w ≤ n - 1  ↔  n*c ≤ (n-1)*w, and here n - 1 = m + 1.
  have key : (m + 2) * c ≤ (m + 1) * tWindow := by
    have h1 : (m + 1) * (2 * c) ≤ (m + 1) * tWindow := Nat.mul_le_mul_left _ hw
    have h2 : (m + 2) * c ≤ (2 * m + 2) * c := Nat.mul_le_mul_right c (by omega)
    have e : (m + 1) * (2 * c) = (2 * m + 2) * c := by grind
    omega
  have : ceilDiv ((m + 2) * c) tWindow ≤ m + 1 := (ceilDiv_le_iff hw0).mpr key
  omega

/-- At least one capsule whenever there is a position, a position takes time and the window is
non-empty. (Without `0 < tPos + tMove` or `0 < tWindow` the formula gives `0`.) -/
theorem one_le_capsulesNeeded {n tPos tMove tWindow : Nat} (hn : 1 ≤ n) (hc : 0 < tPos + tMove)
    (hw : 0 < tWindow) : 1 ≤ capsulesNeeded n tPos tMove tWindow := by
  unfold capsulesNeeded
  have hpos : 0 < n * (tPos + tMove) := Nat.mul_pos hn hc
  apply Nat.succ_le_of_lt
  apply Nat.pos_of_ne_zero
  intro h0
  have := (ceilDiv_le_iff (a := n * (tPos + tMove)) (k := 0) hw).mp (by omega)
  omega

/-- The capsules suffice: `capsulesNeeded` capsules cover the total work within the window. -/
theorem capsulesNeeded_suffices {n tPos tMove tWindow : Nat} (hw : 0 < tWindow) :
    n * (tPos + tMove) ≤ capsulesNeeded n tPos tMove tWindow * tWindow :=
  le_ceilDiv_mul hw

/-- `k` capsules per round cover all `n` positions in `roundsNeeded n k` rounds. -/
theorem roundsNeeded_suffices {n k : Nat} (hk : 0 < k) : n ≤ roundsNeeded n k * k :=
  le_ceilDiv_mul hk

/-- One round fewer would not suffice. -/
theorem roundsNeeded_minimal {n k r : Nat} (hk : 0 < k) (hr : r < roundsNeeded n k) : r * k < n :=
  mul_lt_of_lt_ceilDiv hk hr

end Munro.CapsuleCount
