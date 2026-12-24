# PDG muon energy-loss and range tables (2024 files)

- **Citation:** D.E. Groom, N.V. Mokhov and S.I. Striganov, "Muon stopping power and range tables 10 MeV–100 TeV",
  Atomic Data and Nuclear Data Tables 78 (2001) 183–356; tables as distributed by the Particle Data Group, 2024
  edition, `https://pdg.lbl.gov/2024/AtomicNuclearProperties/MUE/`.
- **Terms:** PDG 2024 content is licensed CC BY 4.0 "except where otherwise noted". The files are not committed
  because the emulator already downloads and checks them (QUESTIONS.md Q27); the same cache is used here.
- **How obtained:** `physics/validation/reference_data.py fetch` (or `tools/build_tables.py`) downloads the files
  through `cosmic_emulator.pdg`, which refuses any file whose SHA-256 differs from the value recorded in
  `docs/physics_models.md` section 3.2.

| Material (spec §6) | File | SHA-256 |
| --- | --- | --- |
| `water` | `muE_water_liquid.txt` | `2cebc6a422ad9f8fa90b0e06a2e3c6e9ae68c2ecbe49d0717f85514b698599c2` |
| `concrete` | `muE_shielding_concrete.txt` | `03a9d6194aa8812256c2b399583d641eff6bf5e695c79a6676587792519acb57` |
| `standard_rock` | `muE_standard_rock.txt` | `a2b4e79d3e7e39d23ae302d5672793c7b429c970a74bf47780c276a94d69dc82` |

- **Units:** kinetic energy T in MeV, CSDA range in g/cm² (the checks convert to kg/m²: ×10).
- **Used by:** check V1.1 (interpolation of the emulator's range tables between the PDG rows).
