import Lean
import MunroFormal
import Physics

/-!
# Axiom audit

Fails the build if any theorem in the `Munro` namespace depends on an axiom other than the three
standard axioms of Lean's logic. This catches `sorry` (`sorryAx`), new `axiom` declarations and
tactics that add their own axioms (for example `bv_decide` or `native_decide`, which trust the
compiler). Run by `lake build` (default target `Audit`).
-/

open Lean Elab Command

/-- The axioms every proof may use. -/
def allowedAxioms : List Name := [``propext, ``Classical.choice, ``Quot.sound]

/-- Check every theorem under `Munro` and report how many were checked. -/
elab "#audit_axioms" : command => do
  let env ← getEnv
  let mut checked : Nat := 0
  for (name, info) in env.constants.toList do
    if (`Munro).isPrefixOf name then
      if let .thmInfo _ := info then
        let axioms ← collectAxioms name
        for ax in axioms do
          unless allowedAxioms.contains ax do
            throwError "axiom audit: {name} depends on {ax}"
        checked := checked + 1
  if checked == 0 then
    throwError "axiom audit: no theorems found under Munro"
  logInfo m!"axiom audit: {checked} theorems use only propext, Classical.choice and Quot.sound"

#audit_axioms
