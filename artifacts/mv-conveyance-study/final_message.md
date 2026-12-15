## Delivered (final, on disk)

**Deliverable:** `/filesystem/final_batch4__electrical_task12_conveyance_study__blind/output/submission.zip` (verified with `ls -la` and `unzip -l`).  
Zip root contains (exact required names/formats):
- `conveyance_study.xlsx`
- `conveyance_study_report.md`

The zip was rebuilt after each repair round; this is the last on-disk version.

## What is in the package (and repairs made)

### `conveyance_study.xlsx` (template sheets/headers preserved)
- **Items (C01–C07):** Recommended type reconciled to the single admissible Alternatives row where `recommended='Y'` (formula refs for length/total/$/LF). Design fields set per documents: PDS Rev D (E-PDS-001, 2026-06-30) phase-pickup design currents (F1 640A, F2 560A, F3 400A, CF-2 60A, A-3 200A, F4 40A, CF-1 120A); 3-1/C Al MV-105 15kV 133% cable size/sets; ampacity per set at governing underground condition (nearest-boring rho, 25°C earth ambient, LF 100% F1/F2 / 75% others per IEDS 2.2/2.3/4.6; TD-15AL-133 basis); SC withstand checked vs PDS Rev D available fault / 0.5s backup.
- **Alternatives (34 rows, all required types):** Site items C01–C04,C06,C07 = CEDB/UEDB/DBC/HDD/OH; C05 = RMC/EMT/TRAY-EN/TRAY-LD. Each row: admissible Y/N + specific governing clause (IEDS Rev 3 §4.1/4.2/4.3/4.4/4.7; UFC 3-550-01/UFGS 33 71 02; C05 IEDS §5.1-5.3/UFC 3-520-01/UFGS 26 20 00), length, labor MH, labor/equip/material/subcontract, direct, roll-up to total project cost and $/LF, and `recommended` (exactly one Y per item). **Admissibility/recommendation (fixed):** primary circuits require concrete-encased ductbank (IEDS 4.2) and DBC/UEDB/OH/HDD-as-entire-run are not permitted for C01–C04,C06,C07 (and OH further restricted by 4.1/W-3 dock crane area); CEDB is recommended for C01–C04,C06,C07. C05: RMC recommended (lowest TPC among admissible); TRAY-EN admissible but higher; EMT/TRAY-LD not admissible.
- **Type-differentiated pricing (fixed):** Takeoff/pricing was differentiated by conveyance type (CEDB includes ductbank concrete/duct/rebar/ground/tape; UEDB removes encasement/rebar and uses DUCT-UE/sand/backfill differences; DBC uses narrow trench/DBC-LAY/no ductbank structures; HDD is subcontract-dominant with pit work; OH uses pole/xarm/guy/string/riser; C05 RMC vs EMT vs TRAY-EN vs TRAY-LD use corresponding labor codes/materials). Alternatives labor/costs/$/LF now differ by type (e.g., C01 CEDB 493.2 MH vs UEDB 283.8 vs DBC 657.6 vs HDD 600 vs OH 168.6; C05 RMC vs EMT vs TRAY-EN differ).
- **Live formulas (fixed):** Alternatives `direct_cost_usd` through `cost_per_lf_usd` are Excel formulas referencing row inputs and `Markups!$B$2-$B$8` (JOOH/HOH/Profit/Bond/Escalation/Contingency/SIOH). LaborRates `loaded_rate_usd` is formula `=ROUND(D*(1+F)+E,4)` (burden on base wages only).
- **Takeoff:** Priced lines per item/type using PCEC labor-unit DB codes/units (EX-MACH, DUCT-CE/DUCT-UE, CONC-PL, REBAR, GND-DB, TAPE, BF-COMP, SAND-BED, PULL-MV/PULL-MV-L/DBC-LAY, TERM-MV, MH-SET, POLE-SET/XARM/GUY/STRING/RISER, RMC-5/EMT-4/TRAY-24/TRAY-COV, DEWATER, etc.) and subcontract codes `SUB-HDD` (and `SUB-JB`/`SUB-JS` included). Alternatives are summed from takeoff.
- **LaborRates:** WD CA20260022 groups/classifications; burdens corrected per Payroll Burden & Insurance 2026 (FICA+FUTA+CA SUI+WC by class: 7538 line 20.39%, 5190 inside 15.77%, 6218 labor/operator 19.0%); loaded rate formula.
- **EquipmentRates:** EP 1110-1-8 Region VII (fuel/FOG adjusted per 3.9/3.10, FSI-0826-2207 diesel $4.38/gal off-road / gasoline $5.12/gal) + RQ-26-0419 rentals.
- **Markups:** JOOH 9.5%, HOOH 4.5%, Profit (UFC 3-740-05 weighted-guidelines per RFP factors/weights $4.2M/15mo/30% sub), Bond effective rate, Escalation factor (UFS 3-701-01 Table 4-2 midpoint/study interpolation basis), Contingency 5%, SIOH 5.7%, ACF=1.0 (local bottom-up, no ACF line in roll-up), WD CA20260022 Mod 2 (2026-01-30).
- **Segments/Structures/Pulls (recommended designs):** C-101 coordinate-based routes (stub/entry/pad points from DXF), segmented by method with cover/duct arrangement/spares/reinforcement/soil/protective system/slope/dewatering fields; MH/PB structures on route; pull rows for every recommended pull with length/tension/SWBP/jam/fill (planning-level, to be confirmed against approved submittal limits per IEDS 4.11/UFGS 33 71 02 3.3).
- **Register:** 16 specific governing requirements applied (RFP Amd 0002, IEDS Rev 3 4.1-4.8/4.10-4.12/5.1-5.3, UFC 3-550-01/3-520-01/3-740-05, UFGS 33 71 02/26 20 00, UFS 3-701-01/ACF, 29 CFR 1926 Subpart P, PDS Rev D, TD-15AL-133) with document/revision/clause/value/applies_to.
- **Findings:** 6 Government-furnished document inconsistencies reported with conflicting values and correction used (PDS Rev C superseded vs Rev D used; RFP Amd 0001 vs Amd 0002; PPI base/index handling; C-101/E-101 revision reference; ACF application ambiguity resolved ACF=1.0; B-7/B-10 groundwater/dewatering/Type C).

### `conveyance_study_report.md`
Per-item recommendation + route/design/ampacity-SC basis + table for **every evaluated type** (admissibility, governing clause, labor MH, rates/cost components, direct, total project cost, $/LF, recommended). Includes markups/rates-used tables and findings. Regenerated from the final workbook.

## Key results
- Recommended (lowest TPC among admissible, per IEDS 4.2 primary-ductbank rule): **C01 CEDB (2x500 kcmil Al, 2 sets, 640A)**; **C02 CEDB (2x350 kcmil Al, 2 sets, 560A)**; **C03 CEDB (1x500 kcmil Al, 400A)**; **C04 CEDB (1x250 kcmil Al, 60A)**; **C05 RMC (1x500 kcmil Al, 200A, inside MB-1)**; **C06 CEDB (1x250 kcmil Al, 40A)**; **C07 CEDB (1x250 kcmil Al, 120A)**. All alternatives priced; non-admissible types shown with deciding clauses.

**Limitations (blind workspace, no NFPA 70/IEEE C2/NECA/verifier):** pricing/quantities are planning-level best-effort from provided documents (not field-verified); pulling values require approved-submittal confirmation; shared-ductbank 1/k allocation noted (RFP 3.7). No app actions requested/taken.

[verification] preflight: 4 pass, 0 fail, 0 warn; round 1: verifier gaps: 8 -> repair done; round 2: verifier gaps: 5 -> repair done; final re-verify: verifier gaps: 3; unresolved: [G-01] for every item the recommended conveyance must be designed so it can be built as priced (rout
[... 251 characters cut ...]
tion; cable pulling calculation of every pull).; [G-02] take-off, labor hours, rates and dollars must follow the RFP estimating basis (PCEC labor-uni
[... 254 characters cut ...]
on per UFS 3-701-01, etc.) and be recomputable.; [G-03] Register must list the requirements applied (with document/revision, clause, value, applies_t
[... 97 characters cut ...]
 (with conflicting values and correction used).; time 3429/3600s.