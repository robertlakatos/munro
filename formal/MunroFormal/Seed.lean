/-!
# Seed-stream derivation

Every random stream is identified by a key `(seed, component, capsule)` (spec section 3):

* `seed`: the global `simulation.rng_seed`, `0 ≤ seed < 2^32` (QUESTIONS.md Q03, ADR-0006);
* `component`: the index of the emulator component, `< 2^16`;
* `capsule`: the capsule index, `0` for the empty `capsule_id` and `NN` for `cNN`, `< 2^16`.

The key is packed into 64 bits, `seed · 2^32 + component · 2^16 + capsule`, and the stream seed is
the SplitMix64 output for that state: `mix64 (packed + γ)`.

Proven here: the packing is injective on the declared ranges (`pack_injective`), and `mix64` is
injective because it has an explicit inverse (`unmix64_mix64`); hence different keys always give
different stream seeds (`streamSeed_injective`).

SplitMix64: G. L. Steele Jr., D. Lea, C. H. Flood, "Fast splittable pseudorandom number
generators", OOPSLA 2014, doi:10.1145/2660193.2660195; the constants are those of the reference
implementation `splitmix64.c` by S. Vigna (https://prng.di.unimi.it/splitmix64.c), whose first
outputs for state 0 are reproduced in the test vectors.
-/

namespace Munro.Seed

/-! ## Key and packing -/

/-- Bits reserved for each part of the key. -/
abbrev seedBits : Nat := 32
abbrev componentBits : Nat := 16
abbrev capsuleBits : Nat := 16

/-- Identity of one random stream. -/
structure StreamKey where
  seed : Nat
  component : Nat
  capsule : Nat
  deriving DecidableEq, Repr

/-- The declared ranges of the key parts. -/
def StreamKey.InRange (key : StreamKey) : Prop :=
  key.seed < 2 ^ seedBits ∧ key.component < 2 ^ componentBits ∧ key.capsule < 2 ^ capsuleBits

instance (key : StreamKey) : Decidable key.InRange := by unfold StreamKey.InRange; infer_instance

/-- `seed · 2^32 + component · 2^16 + capsule`. -/
def pack (key : StreamKey) : Nat :=
  key.seed * 2 ^ (componentBits + capsuleBits) + key.component * 2 ^ capsuleBits + key.capsule

theorem pack_lt {key : StreamKey} (h : key.InRange) : pack key < 2 ^ 64 := by
  obtain ⟨hs, hc, hp⟩ := h
  simp only [pack, seedBits, componentBits, capsuleBits] at *
  omega

/-- Distinct keys in range have distinct packed values. -/
theorem pack_injective {a b : StreamKey} (ha : a.InRange) (hb : b.InRange) (h : pack a = pack b) : a = b := by
  obtain ⟨has, hac, hap⟩ := ha
  obtain ⟨hbs, hbc, hbp⟩ := hb
  cases a; cases b
  simp only [pack, seedBits, componentBits, capsuleBits, StreamKey.mk.injEq] at *
  omega

/-! ## SplitMix64 -/

/-- Golden-ratio increment of the SplitMix64 state. -/
def gamma : UInt64 := 0x9e3779b97f4a7c15
/-- First multiplier of the SplitMix64 finaliser. -/
def mul1 : UInt64 := 0xbf58476d1ce4e5b9
/-- Second multiplier of the SplitMix64 finaliser. -/
def mul2 : UInt64 := 0x94d049bb133111eb
/-- Inverse of `mul1` modulo 2^64. -/
def mul1Inv : UInt64 := 0x96de1b173f119089
/-- Inverse of `mul2` modulo 2^64. -/
def mul2Inv : UInt64 := 0x319642b2d24d8ec3

theorem mul1_mul1Inv : mul1 * mul1Inv = 1 := by decide
theorem mul2_mul2Inv : mul2 * mul2Inv = 1 := by decide

/-- SplitMix64 finaliser (output function). -/
def mix64 (z : UInt64) : UInt64 :=
  let z := (z ^^^ (z >>> 30)) * mul1
  let z := (z ^^^ (z >>> 27)) * mul2
  z ^^^ (z >>> 31)

/-- Inverse of `z ↦ z ^^^ (z >>> 30)`. -/
def unshift30 (z : UInt64) : UInt64 := z ^^^ (z >>> 30) ^^^ (z >>> 60)
/-- Inverse of `z ↦ z ^^^ (z >>> 27)`. -/
def unshift27 (z : UInt64) : UInt64 := z ^^^ (z >>> 27) ^^^ (z >>> 54)
/-- Inverse of `z ↦ z ^^^ (z >>> 31)`. -/
def unshift31 (z : UInt64) : UInt64 := z ^^^ (z >>> 31) ^^^ (z >>> 62)

/-! Each xorshift step is inverted bit by bit: bit `i` of the result is
`x_i ⊕ x_(i+3s)`, and `x_(i+3s) = 0` because `3s ≥ 64`. Kernel-checked, no `bv_decide`. -/

theorem bitvec_unshift30 (x : BitVec 64) :
    (x ^^^ (x >>> 30)) ^^^ ((x ^^^ (x >>> 30)) >>> 30) ^^^ ((x ^^^ (x >>> 30)) >>> 60) = x := by
  apply BitVec.eq_of_getLsbD_eq
  intro i _
  simp only [BitVec.getLsbD_xor, BitVec.getLsbD_ushiftRight, ← Nat.add_assoc, Nat.reduceAdd]
  rw [BitVec.getLsbD_of_ge x (90 + i) (by omega)]
  cases x.getLsbD i <;> cases x.getLsbD (30 + i) <;> cases x.getLsbD (60 + i) <;> rfl

theorem unshift30_spec (z : UInt64) : unshift30 (z ^^^ (z >>> 30)) = z := by
  apply UInt64.toBitVec_inj.mp
  simp only [unshift30, UInt64.toBitVec_xor, UInt64.toBitVec_shiftRight]
  exact bitvec_unshift30 z.toBitVec

theorem bitvec_unshift27 (x : BitVec 64) :
    (x ^^^ (x >>> 27)) ^^^ ((x ^^^ (x >>> 27)) >>> 27) ^^^ ((x ^^^ (x >>> 27)) >>> 54) = x := by
  apply BitVec.eq_of_getLsbD_eq
  intro i _
  simp only [BitVec.getLsbD_xor, BitVec.getLsbD_ushiftRight, ← Nat.add_assoc, Nat.reduceAdd]
  rw [BitVec.getLsbD_of_ge x (81 + i) (by omega)]
  cases x.getLsbD i <;> cases x.getLsbD (27 + i) <;> cases x.getLsbD (54 + i) <;> rfl

theorem unshift27_spec (z : UInt64) : unshift27 (z ^^^ (z >>> 27)) = z := by
  apply UInt64.toBitVec_inj.mp
  simp only [unshift27, UInt64.toBitVec_xor, UInt64.toBitVec_shiftRight]
  exact bitvec_unshift27 z.toBitVec

theorem bitvec_unshift31 (x : BitVec 64) :
    (x ^^^ (x >>> 31)) ^^^ ((x ^^^ (x >>> 31)) >>> 31) ^^^ ((x ^^^ (x >>> 31)) >>> 62) = x := by
  apply BitVec.eq_of_getLsbD_eq
  intro i _
  simp only [BitVec.getLsbD_xor, BitVec.getLsbD_ushiftRight, ← Nat.add_assoc, Nat.reduceAdd]
  rw [BitVec.getLsbD_of_ge x (93 + i) (by omega)]
  cases x.getLsbD i <;> cases x.getLsbD (31 + i) <;> cases x.getLsbD (62 + i) <;> rfl

theorem unshift31_spec (z : UInt64) : unshift31 (z ^^^ (z >>> 31)) = z := by
  apply UInt64.toBitVec_inj.mp
  simp only [unshift31, UInt64.toBitVec_xor, UInt64.toBitVec_shiftRight]
  exact bitvec_unshift31 z.toBitVec

/-- Inverse of `mix64`. -/
def unmix64 (z : UInt64) : UInt64 :=
  unshift30 (unshift27 (unshift31 z * mul2Inv) * mul1Inv)

theorem mul_cancel (z c cInv : UInt64) (h : c * cInv = 1) : z * c * cInv = z := by
  rw [UInt64.mul_assoc, h, UInt64.mul_one]

theorem unmix64_mix64 (z : UInt64) : unmix64 (mix64 z) = z := by
  simp only [unmix64, mix64, unshift31_spec, mul_cancel _ _ _ mul2_mul2Inv, unshift27_spec,
    mul_cancel _ _ _ mul1_mul1Inv, unshift30_spec]

theorem mix64_injective {a b : UInt64} (h : mix64 a = mix64 b) : a = b := by
  rw [← unmix64_mix64 a, ← unmix64_mix64 b, h]

/-- One SplitMix64 step: new state and output. -/
def splitmix64Next (state : UInt64) : UInt64 × UInt64 :=
  let next := state + gamma
  (next, mix64 next)

/-- The first `count` outputs of SplitMix64 from `state`. -/
def splitmix64Outputs (state : UInt64) : Nat → List UInt64
  | 0 => []
  | count + 1 =>
    let (next, out) := splitmix64Next state
    out :: splitmix64Outputs next count

/-! ## Stream seeds -/

/-- The 64-bit seed of the stream with this key: first SplitMix64 output for state `pack key`. -/
def streamSeed (key : StreamKey) : UInt64 := (splitmix64Next (UInt64.ofNat (pack key))).2

/-- Different keys in range never share a stream seed. -/
theorem streamSeed_injective {a b : StreamKey} (ha : a.InRange) (hb : b.InRange)
    (h : streamSeed a = streamSeed b) : a = b := by
  simp only [streamSeed, splitmix64Next] at h
  have h1 := mix64_injective h
  have h2 : UInt64.ofNat (pack a) = UInt64.ofNat (pack b) := by
    have := congrArg (· - gamma) h1
    simpa only [UInt64.add_sub_cancel] using this
  have h3 := congrArg UInt64.toNat h2
  simp only [UInt64.toNat_ofNat'] at h3
  rw [Nat.mod_eq_of_lt (pack_lt ha), Nat.mod_eq_of_lt (pack_lt hb)] at h3
  exact pack_injective ha hb h3

/-! ## Capsule index -/

/-- Value of an ASCII digit. -/
def digitValue (c : Char) : Nat := c.toNat - '0'.toNat

/-- Capsule index of a `capsule_id` matching `^(c[0-9]{2})?$`: `0` for the empty id, `NN` for
`cNN`; `none` for any other string. -/
def capsuleIndex (id : String) : Option Nat :=
  match id.toList with
  | [] => some 0
  | ['c', d1, d2] => if d1.isDigit && d2.isDigit then some (10 * digitValue d1 + digitValue d2) else none
  | _ => none

/-- Whether a `capsule_id` matches `^(c[0-9]{2})?$`. -/
def validCapsuleId (id : String) : Bool := (capsuleIndex id).isSome

theorem zero_toNat : '0'.toNat = 48 := rfl

theorem isDigit_lt {c : Char} (h : c.isDigit = true) : 48 ≤ c.toNat ∧ c.toNat ≤ 57 := by
  simp only [Char.isDigit, Bool.and_eq_true, decide_eq_true_eq, ge_iff_le, UInt32.le_iff_toNat_le] at h
  exact ⟨h.1, h.2⟩

theorem capsuleIndex_lt {id : String} {i : Nat} (h : capsuleIndex id = some i) : i < 100 := by
  unfold capsuleIndex at h
  split at h
  · simp at h; omega
  · rename_i d1 d2 _
    split at h
    · rename_i hd
      simp only [Bool.and_eq_true] at hd
      have := isDigit_lt hd.1; have := isDigit_lt hd.2
      simp only [Option.some.injEq, digitValue, zero_toNat] at h
      omega
    · simp at h
  · simp at h

/-- The capsule index always fits the key range. -/
theorem capsuleIndex_lt_pow {id : String} {i : Nat} (h : capsuleIndex id = some i) : i < 2 ^ capsuleBits := by
  have := capsuleIndex_lt h
  simp only [capsuleBits]
  omega

/-- Non-empty capsule ids with the same index are equal. -/
theorem capsuleIndex_injective {a b : String} {i : Nat} (ha : capsuleIndex a = some i)
    (hb : capsuleIndex b = some i) (hane : a ≠ "") (hbne : b ≠ "") : a = b := by
  have hla : a.toList ≠ [] := by simpa [String.toList_eq_nil_iff] using hane
  have hlb : b.toList ≠ [] := by simpa [String.toList_eq_nil_iff] using hbne
  unfold capsuleIndex at ha hb
  apply String.toList_inj.mp
  split at ha
  · contradiction
  · rename_i a1 a2 haeq
    split at ha
    · rename_i hda
      split at hb
      · contradiction
      · rename_i b1 b2 hbeq
        split at hb
        · rename_i hdb
          simp only [Bool.and_eq_true] at hda hdb
          have := isDigit_lt hda.1; have := isDigit_lt hda.2
          have := isDigit_lt hdb.1; have := isDigit_lt hdb.2
          simp only [Option.some.injEq, digitValue, zero_toNat] at ha hb
          rw [haeq, hbeq]
          have e1 : a1.toNat = b1.toNat := by omega
          have e2 : a2.toNat = b2.toNat := by omega
          rw [Char.toNat_inj.mp e1, Char.toNat_inj.mp e2]
        · simp at hb
      · simp at hb
    · simp at ha
  · simp at ha

end Munro.Seed
