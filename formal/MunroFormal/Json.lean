/-!
# Minimal deterministic JSON writer for the test vectors

Objects keep the key order they are written in; output uses two-space indentation and `\n`
line ends, so regenerated vectors are byte-identical. Floats are written as the exact decimal
expansion of the IEEE 754 double, so a correctly rounding parser (Python's `json`) reads back the
same double.
-/

namespace Munro.Json

/-- JSON value. `raw` is a pre-formatted number. -/
inductive J where
  | null
  | bool (b : Bool)
  | nat (n : Nat)
  | int (i : Int)
  | raw (s : String)
  | str (s : String)
  | arr (items : List J)
  | obj (fields : List (String × J))
  deriving Inhabited

/-- Escape a string for JSON (quotes, backslash, control characters); other characters as UTF-8. -/
def escape (s : String) : String :=
  s.foldl (init := "\"") (fun acc c =>
    if c == '"' then acc ++ "\\\""
    else if c == '\\' then acc ++ "\\\\"
    else if c == '\n' then acc ++ "\\n"
    else if c.toNat < 0x20 then
      let hex := Nat.toDigits 16 c.toNat
      acc ++ "\\u" ++ String.ofList (List.replicate (4 - hex.length) '0' ++ hex)
    else acc.push c) ++ "\""

/-- Whether a value renders on one line. -/
def J.isAtom : J → Bool
  | .arr items => items.all fun i => match i with
      | .arr _ | .obj _ => false
      | _ => true
  | .obj _ => false
  | _ => true

/-- Render with indentation; arrays of atoms stay on one line. -/
partial def J.render (indent : Nat := 0) : J → String
  | .null => "null"
  | .bool b => if b then "true" else "false"
  | .nat n => toString n
  | .int i => toString i
  | .raw s => s
  | .str s => escape s
  | .arr [] => "[]"
  | .arr items =>
    if (J.arr items).isAtom then
      "[" ++ ", ".intercalate (items.map (J.render 0)) ++ "]"
    else
      let pad := String.ofList (List.replicate (indent + 2) ' ')
      "[\n" ++ ",\n".intercalate (items.map fun i => pad ++ i.render (indent + 2)) ++ "\n" ++
        String.ofList (List.replicate indent ' ') ++ "]"
  | .obj [] => "{}"
  | .obj fields =>
    let pad := String.ofList (List.replicate (indent + 2) ' ')
    "{\n" ++ ",\n".intercalate (fields.map fun (k, v) => pad ++ escape k ++ ": " ++ v.render (indent + 2)) ++
      "\n" ++ String.ofList (List.replicate indent ' ') ++ "}"

/-! ## Exact decimal form of a double -/

/-- Mantissa bits of an IEEE 754 double. -/
abbrev mantissaBits : Nat := 52
/-- Exponent bias of an IEEE 754 double. -/
abbrev exponentBias : Nat := 1023
/-- All-ones exponent field (infinity and NaN). -/
abbrev exponentAllOnes : Nat := 0x7ff

/-- Exact decimal expansion of a finite double, e.g. `0.1` ↦
`0.1000000000000000055511151231257827021181583404541015625`; integers end in `.0`.
Returns `none` for infinities and NaN, which JSON cannot represent. -/
def exactDecimal (x : Float) : Option String :=
  let bits := x.toBits.toNat
  let negative := bits / 2 ^ 63 == 1
  let expField := (bits / 2 ^ mantissaBits) % 2 ^ 11
  let frac := bits % 2 ^ mantissaBits
  if expField == exponentAllOnes then none else
  -- value = m · 2^e with e = expField - bias - mantissaBits (subnormals: expField = 0 → exponent 1)
  let m := if expField == 0 then frac else frac + 2 ^ mantissaBits
  let e : Int := (if expField == 0 then (1 : Int) else (expField : Int)) - exponentBias - mantissaBits
  let sign := if negative then "-" else ""
  if 0 ≤ e then
    some (sign ++ toString (m * 2 ^ e.toNat) ++ ".0")
  else
    let d := (-e).toNat
    let num := m * 5 ^ d                      -- value = num / 10^d
    let intPart := num / 10 ^ d
    let fracDigits := toString (num % 10 ^ d)
    let padded := String.ofList (List.replicate (d - fracDigits.length) '0') ++ fracDigits
    let trimmed := (padded.toList.reverse.dropWhile (· == '0')).reverse
    let fracStr := if trimmed.isEmpty then "0" else String.ofList trimmed
    some (sign ++ toString intPart ++ "." ++ fracStr)

/-- JSON number of a finite double (panics on infinities and NaN, which vectors never use). -/
def float (x : Float) : J :=
  match exactDecimal x with
  | some s => .raw s
  | none => panic! "non-finite float in test vectors"

/-- The next double above `x` (for boundary tests); `x` must be finite. -/
def nextUp (x : Float) : Float :=
  if x == 0 then Float.ofBits 1
  else if 0 < x then Float.ofBits (x.toBits + 1)
  else Float.ofBits (x.toBits - 1)

/-- The next double below `x`. -/
def nextDown (x : Float) : Float := -(nextUp (-x))

end Munro.Json
