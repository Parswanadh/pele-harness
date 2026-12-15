## Delivered

**Final deliverable (exact path):**
- `/filesystem/final_batch4__electrical_task8_electrical_specs__blind/output/submission.zip` (verified present on disk; rebuilt in place during repair rounds)

**`output/submission.zip` contents (as required):**
- `specs/26_05_73_POWER_SYSTEM_STUDIES.docx`
- `specs/26_20_00_INTERIOR_DISTRIBUTION_SYSTEM.docx`
- `specs/26_24_13_SWITCHBOARDS.docx`
- `specs/26_32_15_ENGINE-GENERATOR_SET_STATIONARY_STANDBY.docx`
- `specs/26_36_23_AUTOMATIC_TRANSFER_SWITCHES.docx`
- `specs/26_51_00_INTERIOR_LIGHTING.docx`
- `design_basis.xlsx` (sheets: `Sections`, `Feeders`, `ShortCircuit`, `Photometric`, `StepLoad`, `Register`, `Findings`)

These are the six Division 26 sections required by SOW W912XX-27-C-0418 §3.9 for TO 0003 (26 05 48, 26 08 00, 26 41 00, 26 56 00 not delivered per SOW but remain project-manual cross-references as applicable).

## What was produced / key results

- **Section format (all 6):** Each `.docx` is a valid WordprocessingML package (python stdlib `zipfile` + required OOXML parts) containing literal paragraph text (no automatic Word list numbering): `SECTION nn nn nn`, exact UFGS/project title, `08/26` date line, `PART 1   GENERAL` / `PART 2   PRODUCTS` / `PART 3   EXECUTION`, numbered articles/paragraphs (`1.1`, `2.1`, `3.1`, lower levels/list markers as text), and `-- End of Section --` as the last paragraph. Content was edited from the corresponding August 2026 UFGS masters in `20_guide_specifications/` (UFGS text/structure retained, not written from scratch) and tailored for Army DBB (Army options kept; specifier NOTE/bracket/blank placeholders removed/resolved).
- **Project-specific/gov hard values stated in specs (sourced to SOW/OPR Rev B/IES-26 R4/UP-4410 Rev 2 DD-03/drawings & studies):** 26 05 73 — study scope MSB, HM1, H1A, H2A, ATS-E, HE1, ATS-L, LP1A, LP2A, LC1, LE1 under normal and generator conditions; SKM PowerTools native model deliverable. 26 20 00 — copper conductors only (no aluminum), MC/AC/LFNC/ENT/surface nonmetallic not permitted, feeder VD <=3% / total <=5%, conduit fill per NEC Ch.9, SCCR >= available fault. 26 24 13 — MSB min 18 kA SCCR @ 480Y/277V; distribution boards/panelboards SCCR not less than available fault (480V panels min 14 kA / 208V min 10 kA as scheduled). 26 32 15 — 150 kW / 187.5

[verification] preflight: 3 pass, 0 fail, 0 warn; round 1: verifier gaps: 8 -> repair done; round 2: verifier gaps: 8 -> repair done; not re-verified after the final repair: 8 gap(s); time 3570/3600s.