import MunroFormal.Seed

/-!
# Configuration range rules

The range rules of the environment file (spec section 7, interface 0.3.0) as a decidable
predicate. Physical values are IEEE 754 doubles (`Float`), exactly as the Python loader sees them
after parsing YAML; comparisons use IEEE semantics, so NaN fails every range rule.

`violations` lists the identifiers of the broken rules; `violations_eq_nil_iff` proves that it is
empty exactly when `ConfigValid` holds. `ConfigValid` implies that the configured capsules have
pairwise distinct capsule indices (`capsuleIndices_nodup`) and that every stream key of the
configuration lies in the range of the seed derivation (`streamKey_inRange`), so all random
streams of one configuration are distinct.
-/

namespace Munro.Config

open Munro.Seed

/-- The values of the environment file that carry a range rule (spec section 7). -/
structure EnvConfig where
  latitudeDeg : Float
  altitudeM : Float
  pressurePa : Float
  capsuleIds : List String
  intensityScale : Float
  muonThetaMaxDeg : Float
  n0CountsPerHour : Float
  timeAcceleration : Float
  rngSeed : Nat

/-! ## Bounds (spec section 7) -/

def latitudeMinDeg : Float := -90.0
def latitudeMaxDeg : Float := 90.0
def altitudeMinM : Float := -500.0
def altitudeMaxM : Float := 5000.0
def pressureMinPa : Float := 50000.0
def pressureMaxPa : Float := 110000.0
def intensityScaleMin : Float := 0.5
def intensityScaleMax : Float := 1.5
def muonThetaMaxMinDeg : Float := 0.0
def muonThetaMaxMaxDeg : Float := 89.0
def n0CountsPerHourMin : Float := 0.0
def timeAccelerationMin : Float := 1.0
def timeAccelerationMax : Float := 10000.0
/-- `rng_seed` is a 32-bit unsigned integer (QUESTIONS.md Q03, ADR-0006). -/
def rngSeedLimit : Nat := 2 ^ seedBits

/-! ## Rules (one per row of the table in spec section 7) -/

abbrev LatitudeOk (c : EnvConfig) : Prop := latitudeMinDeg ≤ c.latitudeDeg ∧ c.latitudeDeg ≤ latitudeMaxDeg
abbrev AltitudeOk (c : EnvConfig) : Prop := altitudeMinM ≤ c.altitudeM ∧ c.altitudeM ≤ altitudeMaxM
abbrev PressureOk (c : EnvConfig) : Prop := pressureMinPa ≤ c.pressurePa ∧ c.pressurePa ≤ pressureMaxPa
/-- At least one capsule is configured. -/
abbrev CapsulesNonEmpty (ids : List String) : Prop := ids ≠ []
/-- Every id matches `^(c[0-9]{2})?$`. -/
abbrev CapsuleIdsValid (ids : List String) : Prop := ∀ id ∈ ids, validCapsuleId id = true
/-- No id appears twice. -/
abbrev CapsuleIdsUnique (ids : List String) : Prop := ids.Nodup
/-- The empty id is allowed only as the single entry. -/
abbrev EmptyIdAlone (ids : List String) : Prop := "" ∈ ids → ids = [""]
abbrev IntensityScaleOk (c : EnvConfig) : Prop :=
  intensityScaleMin ≤ c.intensityScale ∧ c.intensityScale ≤ intensityScaleMax
abbrev MuonThetaMaxOk (c : EnvConfig) : Prop :=
  muonThetaMaxMinDeg ≤ c.muonThetaMaxDeg ∧ c.muonThetaMaxDeg ≤ muonThetaMaxMaxDeg
abbrev N0Ok (c : EnvConfig) : Prop := n0CountsPerHourMin < c.n0CountsPerHour
abbrev TimeAccelerationOk (c : EnvConfig) : Prop :=
  timeAccelerationMin ≤ c.timeAcceleration ∧ c.timeAcceleration ≤ timeAccelerationMax
abbrev RngSeedOk (c : EnvConfig) : Prop := c.rngSeed < rngSeedLimit

/-- The configuration satisfies every rule. -/
def ConfigValid (c : EnvConfig) : Prop :=
  LatitudeOk c ∧ AltitudeOk c ∧ PressureOk c ∧ CapsulesNonEmpty c.capsuleIds ∧ CapsuleIdsValid c.capsuleIds ∧
  CapsuleIdsUnique c.capsuleIds ∧ EmptyIdAlone c.capsuleIds ∧ IntensityScaleOk c ∧ MuonThetaMaxOk c ∧
  N0Ok c ∧ TimeAccelerationOk c ∧ RngSeedOk c

/-- Every rule with its identifier and result, in table order. -/
def ruleResults (c : EnvConfig) : List (String × Bool) := [
  ("site.latitude_deg", decide (LatitudeOk c)),
  ("site.altitude_m", decide (AltitudeOk c)),
  ("atmosphere.pressure_pa", decide (PressureOk c)),
  ("capsules.non_empty", decide (CapsulesNonEmpty c.capsuleIds)),
  ("capsules.capsule_id_pattern", decide (CapsuleIdsValid c.capsuleIds)),
  ("capsules.unique", decide (CapsuleIdsUnique c.capsuleIds)),
  ("capsules.empty_id_alone", decide (EmptyIdAlone c.capsuleIds)),
  ("cosmic_ray.intensity_scale", decide (IntensityScaleOk c)),
  ("cosmic_ray.muon_theta_max_deg", decide (MuonThetaMaxOk c)),
  ("neutron.n0_counts_per_hour", decide (N0Ok c)),
  ("simulation.time_acceleration", decide (TimeAccelerationOk c)),
  ("simulation.rng_seed", decide (RngSeedOk c))
]

/-- Identifiers of the broken rules, in table order. -/
def violations (c : EnvConfig) : List String :=
  (ruleResults c).filterMap fun r => if r.2 then none else some r.1

/-- The executable checker. -/
def checkConfig (c : EnvConfig) : Bool := (violations c).isEmpty

theorem violations_eq_nil_iff (c : EnvConfig) : violations c = [] ↔ ConfigValid c := by
  simp only [violations, ruleResults, ConfigValid, List.filterMap_eq_nil_iff, List.forall_mem_cons,
    List.not_mem_nil, false_imp_iff, imp_true_iff, and_true, ite_eq_left_iff, reduceCtorEq, imp_false,
    decide_eq_true_eq, Classical.not_not]

instance (c : EnvConfig) : Decidable (ConfigValid c) :=
  decidable_of_iff _ (violations_eq_nil_iff c)

theorem checkConfig_iff (c : EnvConfig) : checkConfig c = true ↔ ConfigValid c := by
  simp [checkConfig, List.isEmpty_iff, violations_eq_nil_iff]

/-! ## Consequences for the random streams -/

theorem capsule_rules_of_valid {c : EnvConfig} (h : ConfigValid c) :
    CapsuleIdsValid c.capsuleIds ∧ CapsuleIdsUnique c.capsuleIds ∧ EmptyIdAlone c.capsuleIds :=
  ⟨h.2.2.2.2.1, h.2.2.2.2.2.1, h.2.2.2.2.2.2.1⟩

theorem rngSeed_lt_of_valid {c : EnvConfig} (h : ConfigValid c) : c.rngSeed < rngSeedLimit :=
  h.2.2.2.2.2.2.2.2.2.2.2

/-- The capsules of a valid configuration have pairwise distinct capsule indices. -/
theorem capsuleIndices_nodup {c : EnvConfig} (h : ConfigValid c) : (c.capsuleIds.map capsuleIndex).Nodup := by
  obtain ⟨hvalid, huniq, halone⟩ := capsule_rules_of_valid h
  by_cases hempty : "" ∈ c.capsuleIds
  · rw [halone hempty]; simp
  · show List.Pairwise (· ≠ ·) (c.capsuleIds.map capsuleIndex)
    rw [List.pairwise_map]
    refine List.Pairwise.imp_of_mem ?_ huniq
    intro a b ha hb hab hidx
    have hsa := hvalid a ha
    simp only [validCapsuleId, Option.isSome_iff_exists] at hsa
    obtain ⟨i, hi⟩ := hsa
    have hane : a ≠ "" := fun e => hempty (e ▸ ha)
    have hbne : b ≠ "" := fun e => hempty (e ▸ hb)
    exact hab (capsuleIndex_injective hi (hidx ▸ hi) hane hbne)

/-- Every stream key of a valid configuration is inside the range of the seed derivation. -/
theorem streamKey_inRange {c : EnvConfig} (h : ConfigValid c) {id : String} {i component : Nat}
    (hid : capsuleIndex id = some i) (hcomp : component < 2 ^ componentBits) :
    (StreamKey.mk c.rngSeed component i).InRange :=
  ⟨rngSeed_lt_of_valid h, hcomp, capsuleIndex_lt_pow hid⟩

end Munro.Config
