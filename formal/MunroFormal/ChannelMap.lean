/-!
# Channel map of the muon tracker

Spec section 4: `channel_id = 26 * plane + 13 * layer + bar` with
`plane ∈ {0, 1, 2}`, `layer ∈ {0, 1}`, `bar ∈ {0, …, 12}`.

`encode` and `decode` are mutually inverse, so the map is a bijection between
`Fin 3 × Fin 2 × Fin 13` and `Fin 78` (`channel_id` 0..77).
-/

namespace Munro.ChannelMap

/-- Number of tracker planes (spec section 4). -/
abbrev numPlanes : Nat := 3
/-- Number of layers per plane (spec section 4). -/
abbrev numLayers : Nat := 2
/-- Number of bars per layer (spec section 4). -/
abbrev numBars : Nat := 13
/-- Number of channels, `numPlanes * numLayers * numBars`. -/
abbrev numChannels : Nat := numPlanes * numLayers * numBars

/-- Channel stride of one layer: `numBars` (13). -/
abbrev layerStride : Nat := numBars
/-- Channel stride of one plane: `numLayers * numBars` (26). -/
abbrev planeStride : Nat := numLayers * numBars

theorem numChannels_eq : numChannels = 78 := rfl
theorem planeStride_eq : planeStride = 26 := rfl
theorem layerStride_eq : layerStride = 13 := rfl

/-- `channel_id = 26 * plane + 13 * layer + bar`. -/
def encode (plane : Fin numPlanes) (layer : Fin numLayers) (bar : Fin numBars) : Fin numChannels :=
  ⟨planeStride * plane.val + layerStride * layer.val + bar.val, by
    have := plane.isLt; have := layer.isLt; have := bar.isLt
    simp only [numChannels, planeStride, layerStride, numPlanes, numLayers, numBars] at *
    omega⟩

/-- Inverse of `encode`: `(channel_id / 26, channel_id % 26 / 13, channel_id % 13)`. -/
def decode (channel : Fin numChannels) : Fin numPlanes × Fin numLayers × Fin numBars :=
  have h := channel.isLt
  (⟨channel.val / planeStride, by simp only [numChannels, planeStride, numPlanes, numLayers, numBars] at *; omega⟩,
   ⟨channel.val % planeStride / layerStride, by simp only [planeStride, layerStride, numLayers, numBars]; omega⟩,
   ⟨channel.val % layerStride, by simp only [layerStride, numBars]; omega⟩)

/-- `decode ∘ encode = id`. -/
theorem decode_encode (plane : Fin numPlanes) (layer : Fin numLayers) (bar : Fin numBars) :
    decode (encode plane layer bar) = (plane, layer, bar) := by
  have := plane.isLt; have := layer.isLt; have := bar.isLt
  simp only [decode, encode, Prod.mk.injEq, Fin.ext_iff]
  simp only [planeStride, layerStride, numPlanes, numLayers, numBars] at *
  omega

/-- `encode ∘ decode = id`. -/
theorem encode_decode (channel : Fin numChannels) :
    encode (decode channel).1 (decode channel).2.1 (decode channel).2.2 = channel := by
  have := channel.isLt
  simp only [decode, encode, Fin.ext_iff]
  simp only [numChannels, planeStride, layerStride, numPlanes, numLayers, numBars] at *
  omega

/-- `encode` is injective: distinct bars never share a channel. -/
theorem encode_injective {p₁ p₂ : Fin numPlanes} {l₁ l₂ : Fin numLayers} {b₁ b₂ : Fin numBars}
    (h : encode p₁ l₁ b₁ = encode p₂ l₂ b₂) : p₁ = p₂ ∧ l₁ = l₂ ∧ b₁ = b₂ := by
  have h' := congrArg decode h
  simp only [decode_encode, Prod.mk.injEq] at h'
  exact h'

/-! ## Unchecked versions on natural numbers (used by the vector generator)

The Python implementation takes plain integers. These versions reject inputs
outside the declared ranges and agree with `encode`/`decode` inside them. -/

/-- `encode` on natural numbers; `none` outside the ranges. -/
def encodeNat (plane layer bar : Nat) : Option Nat :=
  if h : plane < numPlanes ∧ layer < numLayers ∧ bar < numBars then
    some (encode ⟨plane, h.1⟩ ⟨layer, h.2.1⟩ ⟨bar, h.2.2⟩).val
  else none

/-- `decode` on natural numbers; `none` for `channel ≥ 78`. -/
def decodeNat (channel : Nat) : Option (Nat × Nat × Nat) :=
  if h : channel < numChannels then
    let (p, l, b) := decode ⟨channel, h⟩
    some (p.val, l.val, b.val)
  else none

theorem decodeNat_isSome_iff (channel : Nat) : (decodeNat channel).isSome ↔ channel < numChannels := by
  unfold decodeNat; split <;> simp_all

theorem encodeNat_isSome_iff (plane layer bar : Nat) :
    (encodeNat plane layer bar).isSome ↔ plane < numPlanes ∧ layer < numLayers ∧ bar < numBars := by
  unfold encodeNat; split <;> simp_all

end Munro.ChannelMap
