import MunroFormal.CapsuleCount

/-!
# Deployment schedule model and plan validator

A plan is a list of assignments `(round, capsule, position)`: in round `round`, capsule
`capsule` measures at position `position`. For `n` positions and `k` capsules a plan is valid
(`ValidPlan n k p`) when

1. every assignment uses a capsule id `< k`, a position `< n` and a round `< ⌈n / k⌉`;
2. every position `q < n` is measured exactly once;
3. no capsule appears twice in one round (no capsule at two places at once).

`checkPlan` is the executable checker; `checkPlan_iff` proves it decides `ValidPlan`.
`roundRobinPlan n k` assigns position `i` to round `i / k` and capsule `i % k`;
`roundRobinPlan_valid` proves it valid for every `k ≥ 1`.
-/

namespace Munro.Schedule

open Munro.CapsuleCount

/-- One assignment of a plan. -/
structure Assignment where
  round : Nat
  capsule : Nat
  position : Nat
  deriving DecidableEq, Repr

/-- A deployment plan. -/
abbrev Plan := List Assignment

/-- The (round, capsule) slot of an assignment. -/
def Assignment.slot (a : Assignment) : Nat × Nat := (a.round, a.capsule)

/-- Rule 1: ids and indices in range. -/
def InBounds (n k : Nat) (a : Assignment) : Prop :=
  a.capsule < k ∧ a.position < n ∧ a.round < roundsNeeded n k

/-- Number of assignments that measure position `q`. -/
def timesMeasured (p : Plan) (q : Nat) : Nat := p.countP (fun a => a.position == q)

/-- The plan specification. -/
def ValidPlan (n k : Nat) (p : Plan) : Prop :=
  (∀ a ∈ p, InBounds n k a) ∧
  (∀ q, q < n → timesMeasured p q = 1) ∧
  (p.map Assignment.slot).Nodup

/-! ## Executable checker -/

/-- Duplicate-free test on lists, written out so that the Python port can follow it. -/
def nodupB {α : Type} [BEq α] : List α → Bool
  | [] => true
  | x :: xs => !xs.contains x && nodupB xs

theorem nodupB_iff {α : Type} [BEq α] [LawfulBEq α] (l : List α) : nodupB l = true ↔ l.Nodup := by
  induction l with
  | nil => simp [nodupB]
  | cons x xs ih => simp [nodupB, ih, List.nodup_cons]

/-- Check 1: every assignment in range. -/
def checkBounds (n k : Nat) (p : Plan) : Bool :=
  p.all fun a => decide (a.capsule < k) && decide (a.position < n) && decide (a.round < roundsNeeded n k)

/-- Check 2: every position `0 .. n-1` measured exactly once. -/
def checkPositions (n : Nat) (p : Plan) : Bool :=
  (List.range n).all fun q => timesMeasured p q == 1

/-- Check 3: no (round, capsule) slot used twice. -/
def checkSlots (p : Plan) : Bool := nodupB (p.map Assignment.slot)

/-- The plan validator. -/
def checkPlan (n k : Nat) (p : Plan) : Bool := checkBounds n k p && checkPositions n p && checkSlots p

theorem checkBounds_iff (n k : Nat) (p : Plan) : checkBounds n k p = true ↔ ∀ a ∈ p, InBounds n k a := by
  simp [checkBounds, InBounds, and_assoc]

theorem checkPositions_iff (n : Nat) (p : Plan) :
    checkPositions n p = true ↔ ∀ q, q < n → timesMeasured p q = 1 := by
  simp [checkPositions]

theorem checkSlots_iff (p : Plan) : checkSlots p = true ↔ (p.map Assignment.slot).Nodup :=
  nodupB_iff _

/-- The validator accepts exactly the valid plans. -/
theorem checkPlan_iff (n k : Nat) (p : Plan) : checkPlan n k p = true ↔ ValidPlan n k p := by
  simp only [checkPlan, Bool.and_eq_true, checkBounds_iff, checkPositions_iff, checkSlots_iff, ValidPlan,
    and_assoc]

instance (n k : Nat) (p : Plan) : Decidable (ValidPlan n k p) :=
  decidable_of_iff _ (checkPlan_iff n k p)

/-! ## Round-robin plan -/

/-- Position `i` goes to round `i / k` and capsule `i % k`. -/
def roundRobinPlan (n k : Nat) : Plan :=
  (List.range n).map fun i => { round := i / k, capsule := i % k, position := i }

theorem roundRobinPlan_length (n k : Nat) : (roundRobinPlan n k).length = n := by
  simp [roundRobinPlan]

/-- A position below `n` lies in a round below `⌈n / k⌉`. -/
theorem div_lt_roundsNeeded {i n k : Nat} (hk : 0 < k) (hi : i < n) : i / k < roundsNeeded n k := by
  unfold roundsNeeded
  apply Nat.lt_of_not_le
  intro h
  have h1 := (ceilDiv_le_iff (a := n) (k := i / k) hk).mp h
  have h2 := Nat.div_mul_le_self i k
  omega

/-- The round-robin plan is valid for every `k ≥ 1`. -/
theorem roundRobinPlan_valid {n k : Nat} (hk : 0 < k) : ValidPlan n k (roundRobinPlan n k) := by
  refine ⟨?bounds, ?positions, ?slots⟩
  · intro a ha
    simp only [roundRobinPlan, List.mem_map, List.mem_range] at ha
    obtain ⟨i, hi, rfl⟩ := ha
    exact ⟨Nat.mod_lt i hk, hi, div_lt_roundsNeeded hk hi⟩
  · intro q hq
    have : timesMeasured (roundRobinPlan n k) q = (List.range n).count q := by
      simp only [timesMeasured, roundRobinPlan, List.countP_map, List.count, Function.comp_def]
    simp [this, List.count_range, hq]
  · simp only [roundRobinPlan, List.map_map]
    apply List.Pairwise.map _ _ List.nodup_range
    intro i j hij heq
    simp only [Function.comp_def, Assignment.slot, Prod.mk.injEq] at heq
    apply hij
    rw [← Nat.div_add_mod i k, ← Nat.div_add_mod j k, heq.1, heq.2]

/-- The round-robin plan uses every round `r < ⌈n / k⌉`, so it has exactly `⌈n / k⌉` rounds. -/
theorem roundRobinPlan_uses_round {n k r : Nat} (hk : 0 < k) (hr : r < roundsNeeded n k) :
    ∃ a ∈ roundRobinPlan n k, a.round = r := by
  have hrk : r * k < n := roundsNeeded_minimal hk hr
  refine ⟨{ round := (r * k) / k, capsule := (r * k) % k, position := r * k }, ?_, ?_⟩
  · simp only [roundRobinPlan, List.mem_map, List.mem_range]
    exact ⟨r * k, hrk, rfl⟩
  · exact Nat.mul_div_cancel r hk

end Munro.Schedule
