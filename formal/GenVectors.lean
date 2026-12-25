import MunroFormal

/-!
# Test-vector generator

`lake exe gen_vectors [OUT_DIR]` writes the JSON test vectors of the discrete core to `OUT_DIR`
(default `../tests/vectors`, i.e. `tests/vectors/` of the repository when run from `formal/`).
Every expected value is computed by the Lean definitions whose properties are proven in
`MunroFormal/`; the Python implementation must reproduce every value exactly.
-/

open Munro Munro.Json

/-- Header shared by all vector files. -/
def header (source description : String) : List (String × J) :=
  [("generator", .str "lake exe gen_vectors"), ("source", .str source), ("description", .str description)]

/-- Stop generation if a case meant to be invalid (or valid) is not. -/
def expect (ok : Bool) (what : String) : IO Unit :=
  unless ok do throw (IO.userError s!"gen_vectors: unexpected result for {what}")

/-! ## channel_map.json -/

def channelMap : IO J := do
  let mut encode : List J := []
  for p in List.range ChannelMap.numPlanes do
    for l in List.range ChannelMap.numLayers do
      for b in List.range ChannelMap.numBars do
        match ChannelMap.encodeNat p l b with
        | some c => encode := encode ++ [.obj [("plane", .nat p), ("layer", .nat l), ("bar", .nat b), ("channel_id", .nat c)]]
        | none => throw (IO.userError "encode failed in range")
  let invalidEncode := [(3, 0, 0), (0, 2, 0), (0, 0, 13), (3, 2, 13), (255, 0, 0), (0, 255, 0), (0, 0, 255)]
  for (p, l, b) in invalidEncode do expect (ChannelMap.encodeNat p l b).isNone s!"encode {p} {l} {b}"
  let decode := (List.range ChannelMap.numChannels).filterMap fun c =>
    (ChannelMap.decodeNat c).map fun (p, l, b) =>
      J.obj [("channel_id", .nat c), ("plane", .nat p), ("layer", .nat l), ("bar", .nat b)]
  let invalidDecode := [78, 79, 100, 255, 256, 65535]
  for c in invalidDecode do expect (ChannelMap.decodeNat c).isNone s!"decode {c}"
  return .obj (header "formal/MunroFormal/ChannelMap.lean"
      "channel_id = 26*plane + 13*layer + bar; encode and decode are mutually inverse on 0..77" ++ [
    ("num_channels", .nat ChannelMap.numChannels),
    ("encode", .arr encode),
    ("encode_invalid", .arr (invalidEncode.map fun (p, l, b) => .obj [("plane", .nat p), ("layer", .nat l), ("bar", .nat b)])),
    ("decode", .arr decode),
    ("decode_invalid", .arr (invalidDecode.map .nat))])

/-! ## capsules_needed.json -/

def capsulesNeeded : J :=
  let ns := [0, 1, 2, 3, 10, 37, 100]
  let tPoss := [0, 1800, 3600]
  let tMoves := [0, 120]
  let tWindows := [0, 3600, 7200, 86400]
  let cases := ns.flatMap fun n => tPoss.flatMap fun tp => tMoves.flatMap fun tm => tWindows.map fun tw =>
    J.obj [("n", .nat n), ("t_pos_s", .nat tp), ("t_move_s", .nat tm), ("t_window_s", .nat tw),
      ("capsules_needed", .nat (CapsuleCount.capsulesNeeded n tp tm tw))]
  let rounds := (List.range 13).flatMap fun n => (List.range 6).map fun k =>
    J.obj [("n", .nat n), ("k", .nat k), ("rounds_needed", .nat (CapsuleCount.roundsNeeded n k))]
  .obj (header "formal/MunroFormal/CapsuleCount.lean"
      "capsules_needed = ceil(n*(t_pos_s+t_move_s)/t_window_s), rounds_needed = ceil(n/k); natural numbers, division by zero gives 0" ++ [
    ("capsules_needed", .arr cases),
    ("rounds_needed", .arr rounds)])

/-! ## plans.json and check_plan.json -/

def planJson (p : Schedule.Plan) : J :=
  .arr (p.map fun a => .arr [.nat a.round, .nat a.capsule, .nat a.position])

def plans : IO J := do
  let mut cases : List J := []
  for n in [0, 1, 2, 5, 7, 12] do
    for k in [1, 2, 3, 5, 8] do
      let p := Schedule.roundRobinPlan n k
      expect (Schedule.checkPlan n k p) s!"round robin {n} {k}"
      cases := cases ++ [.obj [("n", .nat n), ("k", .nat k), ("rounds_needed", .nat (CapsuleCount.roundsNeeded n k)),
        ("plan", planJson p)]]
  return .obj (header "formal/MunroFormal/Schedule.lean"
      "round-robin plans: position i -> (round i/k, capsule i%k); plan entries are [round, capsule, position]" ++ [
    ("round_robin", .arr cases)])

def checkPlan : IO J := do
  let a (r c q : Nat) : Schedule.Assignment := { round := r, capsule := c, position := q }
  let rr := Schedule.roundRobinPlan 7 3
  let cases : List (String × Nat × Nat × Schedule.Plan × Bool) := [
    ("round_robin_n7_k3", 7, 3, rr, true),
    ("empty_plan_no_positions", 0, 1, [], true),
    ("permuted_valid_plan", 6, 3, [a 1 0 5, a 1 2 3, a 1 1 4, a 0 2 0, a 0 0 2, a 0 1 1], true),
    ("one_capsule_per_round", 3, 1, [a 0 0 2, a 1 0 0, a 2 0 1], true),
    ("empty_plan_with_positions", 3, 1, [], false),
    ("missing_position", 7, 3, rr.dropLast, false),
    ("duplicate_position", 7, 3, rr.dropLast ++ [a 2 0 0], false),
    ("capsule_out_of_range", 4, 2, [a 0 0 0, a 0 2 1, a 1 0 2, a 1 1 3], false),
    ("position_out_of_range", 2, 2, [a 0 0 0, a 0 1 1, a 1 0 2], false),
    ("round_out_of_range", 4, 2, [a 0 0 0, a 0 1 1, a 1 0 2, a 2 0 3], false),
    ("capsule_twice_in_round", 4, 2, [a 0 0 0, a 0 0 1, a 1 0 2, a 1 1 3], false),
    ("zero_capsules", 1, 0, [a 0 0 0], false),
    ("all_rules_broken", 2, 1, [a 0 0 0, a 0 0 0, a 5 3 9], false)
  ]
  let mut out : List J := []
  for (name, n, k, p, expected) in cases do
    let valid := Schedule.checkPlan n k p
    expect (valid == expected) name
    out := out ++ [.obj [("name", .str name), ("n", .nat n), ("k", .nat k), ("plan", planJson p),
      ("valid", .bool valid),
      ("checks", .obj [("bounds", .bool (Schedule.checkBounds n k p)),
        ("positions", .bool (Schedule.checkPositions n p)), ("slots", .bool (Schedule.checkSlots p))])]]
  return .obj (header "formal/MunroFormal/Schedule.lean"
      "checkPlan = bounds (capsule < k, position < n, round < ceil(n/k)) and positions (each 0..n-1 exactly once) and slots (no (round, capsule) twice)" ++ [
    ("cases", .arr out)])

/-! ## seed_streams.json -/

def u64 (x : UInt64) : J := .nat x.toNat

def seedStreams : IO J := do
  let reference := J.obj [("state", .nat 0), ("outputs", .arr ((Seed.splitmix64Outputs 0 5).map u64))]
  let mixInputs : List UInt64 := [0, 1, 2, 0x8000000000000000, 0xffffffffffffffff, 0x123456789abcdef0]
  for z in mixInputs do expect (Seed.unmix64 (Seed.mix64 z) == z) s!"unmix64 {z}"
  let mix := mixInputs.map fun z => J.obj [("input", u64 z), ("output", u64 (Seed.mix64 z))]
  let maxSeed := 2 ^ Seed.seedBits - 1
  let maxPart := 2 ^ Seed.componentBits - 1
  let keys : List Seed.StreamKey :=
    [⟨0, 0, 0⟩, ⟨0, 0, 1⟩, ⟨0, 1, 0⟩, ⟨1, 0, 0⟩, ⟨maxSeed, maxPart, maxPart⟩, ⟨maxSeed, 0, 0⟩, ⟨0, maxPart, 0⟩,
     ⟨0, 0, maxPart⟩] ++
    ((List.range 4).flatMap fun component => (List.range 4).map fun capsule => ⟨20261123, component, capsule⟩)
  let mut valid : List J := []
  for key in keys do
    expect (decide key.InRange) s!"key in range {key.seed}"
    valid := valid ++ [.obj [("seed", .nat key.seed), ("component", .nat key.component), ("capsule", .nat key.capsule),
      ("packed", .nat (Seed.pack key)), ("stream_seed", u64 (Seed.streamSeed key))]]
  let invalidKeys : List Seed.StreamKey :=
    [⟨2 ^ Seed.seedBits, 0, 0⟩, ⟨0, 2 ^ Seed.componentBits, 0⟩, ⟨0, 0, 2 ^ Seed.capsuleBits⟩, ⟨2 ^ 64 - 1, 0, 0⟩]
  for key in invalidKeys do expect (!decide key.InRange) s!"key out of range {key.seed}"
  let validIds := ["", "c00", "c01", "c02", "c09", "c10", "c42", "c99"]
  let invalidIds := ["c", "c1", "c001", "c100", "C01", "c0a", "ca0", "x01", " c01", "c01 ", "c-1", "c+1", "01",
    "c\u0661\u0662", "c\uff10\uff11", "c01\n", "\nc01", "c01\x00"]
  let mut ids : List J := []
  for id in validIds do
    match Seed.capsuleIndex id with
    | some i => ids := ids ++ [.obj [("capsule_id", .str id), ("capsule_index", .nat i)]]
    | none => throw (IO.userError s!"valid id rejected: {id}")
  for id in invalidIds do expect (Seed.capsuleIndex id).isNone s!"invalid id accepted: {id}"
  return .obj (header "formal/MunroFormal/Seed.lean"
      "packed = seed*2^32 + component*2^16 + capsule (seed < 2^32, component < 2^16, capsule < 2^16); stream_seed = mix64(packed + 0x9e3779b97f4a7c15 mod 2^64), the first SplitMix64 output for state packed" ++ [
    ("splitmix64_reference", reference),
    ("mix64", .arr mix),
    ("streams", .arr valid),
    ("streams_invalid", .arr (invalidKeys.map fun k =>
      .obj [("seed", .nat k.seed), ("component", .nat k.component), ("capsule", .nat k.capsule)])),
    ("capsule_index", .arr ids),
    ("capsule_index_invalid", .arr (invalidIds.map .str))])

/-! ## config_rules.json -/

open Config in
def configJson (c : EnvConfig) : J :=
  .obj [
    ("site", .obj [("latitude_deg", float c.latitudeDeg), ("altitude_m", float c.altitudeM)]),
    ("atmosphere", .obj [("pressure_pa", float c.pressurePa)]),
    ("capsules", .arr (c.capsuleIds.map fun id => .obj [("capsule_id", .str id)])),
    ("cosmic_ray", .obj [("intensity_scale", float c.intensityScale), ("muon_theta_max_deg", float c.muonThetaMaxDeg)]),
    ("neutron", .obj [("n0_counts_per_hour", float c.n0CountsPerHour)]),
    ("simulation", .obj [("time_acceleration", float c.timeAcceleration), ("rng_seed", .nat c.rngSeed)])]

open Config in
/-- The example file of spec section 7. -/
def baseConfig : EnvConfig := {
  latitudeDeg := 47.5, altitudeM := 150.0, pressurePa := 101325.0, capsuleIds := ["c01", "c02"],
  intensityScale := 1.0, muonThetaMaxDeg := 80.0, n0CountsPerHour := 1000.0, timeAcceleration := 100.0,
  rngSeed := 20261123 }

open Config in
def configRules : IO J := do
  let b := baseConfig
  -- (name, config, expected violations)
  let floatBounds : List (String × String × Float × Float × (EnvConfig → Float → EnvConfig)) := [
    ("latitude", "site.latitude_deg", latitudeMinDeg, latitudeMaxDeg, fun c x => { c with latitudeDeg := x }),
    ("altitude", "site.altitude_m", altitudeMinM, altitudeMaxM, fun c x => { c with altitudeM := x }),
    ("pressure", "atmosphere.pressure_pa", pressureMinPa, pressureMaxPa, fun c x => { c with pressurePa := x }),
    ("intensity_scale", "cosmic_ray.intensity_scale", intensityScaleMin, intensityScaleMax,
      fun c x => { c with intensityScale := x }),
    ("muon_theta_max", "cosmic_ray.muon_theta_max_deg", muonThetaMaxMinDeg, muonThetaMaxMaxDeg,
      fun c x => { c with muonThetaMaxDeg := x }),
    ("time_acceleration", "simulation.time_acceleration", timeAccelerationMin, timeAccelerationMax,
      fun c x => { c with timeAcceleration := x })]
  let mut cases : List (String × EnvConfig × List String) := [("spec_example", b, [])]
  for (name, rule, lo, hi, set) in floatBounds do
    cases := cases ++ [
      (s!"{name}_at_minimum", set b lo, []), (s!"{name}_at_maximum", set b hi, []),
      (s!"{name}_just_below_minimum", set b (nextDown lo), [rule]),
      (s!"{name}_just_above_maximum", set b (nextUp hi), [rule])]
  cases := cases ++ [
    ("n0_smallest_positive", { b with n0CountsPerHour := nextUp 0.0 }, []),
    ("n0_zero", { b with n0CountsPerHour := 0.0 }, ["neutron.n0_counts_per_hour"]),
    ("n0_negative", { b with n0CountsPerHour := -1.0 }, ["neutron.n0_counts_per_hour"]),
    ("rng_seed_zero", { b with rngSeed := 0 }, []),
    ("rng_seed_max", { b with rngSeed := 2 ^ 32 - 1 }, []),
    ("rng_seed_2_pow_32", { b with rngSeed := 2 ^ 32 }, ["simulation.rng_seed"]),
    ("rng_seed_uint64_max", { b with rngSeed := 2 ^ 64 - 1 }, ["simulation.rng_seed"]),
    ("single_empty_capsule_id", { b with capsuleIds := [""] }, []),
    ("many_capsules", { b with capsuleIds := ["c00", "c01", "c42", "c99"] }, []),
    ("no_capsules", { b with capsuleIds := [] }, ["capsules.non_empty"]),
    ("bad_capsule_id", { b with capsuleIds := ["c01", "c1"] }, ["capsules.capsule_id_pattern"]),
    ("duplicate_capsule_id", { b with capsuleIds := ["c01", "c02", "c01"] }, ["capsules.unique"]),
    ("empty_id_with_others", { b with capsuleIds := ["", "c01"] }, ["capsules.empty_id_alone"]),
    ("two_empty_ids", { b with capsuleIds := ["", ""] }, ["capsules.unique", "capsules.empty_id_alone"]),
    ("many_violations", { b with latitudeDeg := 91.0, pressurePa := 0.0, capsuleIds := ["C01"], rngSeed := 2 ^ 40 },
      ["site.latitude_deg", "atmosphere.pressure_pa", "capsules.capsule_id_pattern", "simulation.rng_seed"])]
  let mut out : List J := []
  for (name, c, expected) in cases do
    let got := violations c
    expect (got == expected) name
    out := out ++ [.obj [("name", .str name), ("config", configJson c), ("valid", .bool (checkConfig c)),
      ("violations", .arr (got.map .str))]]
  return .obj (header "formal/MunroFormal/Config.lean"
      "range rules of the environment file (spec section 7); violations are rule ids in table order; floats are exact decimal expansions of IEEE 754 doubles" ++ [
    ("rules", .arr ((ruleResults baseConfig).map fun r => .str r.1)),
    ("cases", .arr out)])

/-! ## main -/

def writeVector (dir : System.FilePath) (name : String) (value : J) : IO Unit := do
  IO.FS.writeFile (dir / name) (value.render ++ "\n")
  IO.println s!"wrote {dir / name}"

def main (args : List String) : IO UInt32 := do
  let dir : System.FilePath := args.headD "../tests/vectors"
  IO.FS.createDirAll dir
  writeVector dir "channel_map.json" (← channelMap)
  writeVector dir "capsules_needed.json" capsulesNeeded
  writeVector dir "plans.json" (← plans)
  writeVector dir "check_plan.json" (← checkPlan)
  writeVector dir "seed_streams.json" (← seedStreams)
  writeVector dir "config_rules.json" (← configRules)
  writeVector dir "physics_muon_flux.json" (← Phys.Vectors.muonFlux)
  writeVector dir "physics_zenith_sampler.json" (← Phys.Vectors.zenithSampler)
  writeVector dir "physics_muon_energy_loss.json" (← Phys.Vectors.energyLoss)
  writeVector dir "physics_highland.json" (← Phys.Vectors.highlandVectors)
  writeVector dir "physics_neutron_calibration.json" (← Phys.Vectors.neutronCalibration)
  writeVector dir "physics_neutron_corrections.json" (← Phys.Vectors.neutronCorrections)
  writeVector dir "physics_neutron_footprint.json" (← Phys.Vectors.neutronFootprint)
  writeVector dir "physics_neutron_shielding.json" (← Phys.Vectors.neutronShielding)
  return 0
