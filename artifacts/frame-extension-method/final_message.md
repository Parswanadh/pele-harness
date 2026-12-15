## Delivered (graded archive)

`/filesystem/field_eng__constructability_4d__blind/output/submission.zip` (rebuilt after final fixes; contains exactly the 6 required files at root):

- `construction_sequence.csv` (294 rows)
- `stability_check.csv` (42 rows)
- `occupancy_report.csv` (42 rows)
- `temporary_works.json` (42 zone-lifts)
- `constraint_register.csv` (82 rows)
- `method_note.md` (prose, 849 words)

All source deliverables are also present in `/filesystem/field_eng__constructability_4d__blind/output/`.

## Key results (corpus-driven, verified by code)

- **Governing document/conflict:** TWP-09 Rev C (2026-04-20) applied; Rev B is superseded and not cited for values (TWP-09 §1.1). OSHA 29 CFR 1926 Subpart L/CC/Q, ASCE 37-14, ACI 347R-14 indexed as adopted.
- **Programme (re-simulated, resource-feasible):** 294/294 issued activities scheduled (IDs/durations/crane hours preserved; `finish_day = start_day + duration_days`). Added 7.2 predecessor `L(n-1)-{zone}.SCST` to `L(n)-{zone}.COL` (n=3,4) in addition to issued preds (per §3.1) to enforce “no two zone-lifts of the same zone in progress at the same time / level above cannot start until level below finished.” Max finish = **day 196** (<= 250-day deadline). 0 violations for: crane 10 hr/day, 8 gangs, shoring yard 3600 sf (incl. 25% reshore hold until pour+28d), scaffold yard 120 ft face, laydown 16 units, stair-core shoring max 1/day.
- **Shoring/reshoring (per zone-lift):** SP-16 @ 3.5 ft grid (posts=ceil(area/12.25)); `design_load_per_post_lb = design_load_psf * 3.5^2` (372.6→4564.35 pump/unoccupied, 387.6→4748.1 pump/occupied-below incl. 15 psf protective deck, 397.6→4870.6 bucket/unoccupied) — all <= 6000 lb, extension 13.826/13.836 ft <= 16 ft. Reshore required (early strike): RS-16 @ 8 ft (posts=ceil(area/64)), install_day = STRK start, remove_day = POUR finish + 28 days (full strength, §6.3/6.4).
- **Scaffold:** SF-5 (5.0 ft base, 7.0 ft bay, 6.5 ft frames). L2 h/b=3.75 (no ties); L3 h/b=7.084 tie at 19.5 ft; L4 h/b=10.416 ties at 19.5 & 45.5 ft (closest horizontal members to 4:1 / 26 ft interval, top within 4:1 of top, §4.4). Planks/bay: light 3, medium 3, heavy 5 (satisfies §4.1 4× max intended load + self-weight; PL-95 1500 lb). Platform widths 28.5/28.5/47.5 in (>=18 in); guardrails 42 in (38–45), all open sides/ends, front edge gap 6 in (<14 in) no front guardrail. Access: hook-on ladder (L2, <35 ft), stair tower (L3/L4 >35 ft). Fall protection = guardrail. Bearing pressure <= 2000 psf with sized timber mud sills.
- **Lateral/stability:** `temporary_bracing` for all 42 zone-lifts (XB-1, 4000 lb ultimate/bay); `braced_bays = ceil(demand/4000)`, `capacity_lb = bays*4000`, verdict = pass. Demand = max(12 psf × wind-exposed face area, 0.02 × design_load_psf × slab area) per §6.2/ASCE 37-14 (wind values used 17,011/21,251/25,491 lb by level).
- **Crane:** Position selected per zone-lift (CP-W/C-C/CP-E) for smallest feasible radius with capacity >= pick and radius <= demarcated; Option 3, min approach 10 ft, demarcated 140 ft (<= 155-10=145 ft). Rated capacities taken from chart (≤40 ft = 38,000 lb; linear interpolation otherwise), within 2% tolerance.
- **Occupancy/egress:** 6 occupied-below zones at L2 (Z-A-N/S, Z-B-N/S, Z-C-N/S) carried protective deck + medium duty (§5.4). Stair cores Z-A-N, Z-B-S, Z-E-S limited to max 1 shored per day (§7.3). `occupancy_report.csv` reconciled exactly to declared sequence (days/totals/laydown).
- **Constraint register:** 82 rows documenting governing/parameter/hard site limits (deadline, crane, crews, yard, laydown, 7.2, 7.3), scaffold (4.1–4.8), duty (5.1–5.4), falsework/reshoring/lateral (6.1–6.4), sequencing/site (8.1–8.4), crane encroachment (9.2), and adopted OSHA/ASCE references with values/units and bound items.

**Checks performed:** CSV/JSON schema and completeness (294/42/42/42), ID/duration/finish consistency, occupancy-vs-sequence reconciliation, 7.2 no-overlap, resource/age constraints, tolerance checks (dlp, demand, crane radius/cap, heights/ratios, tie member alignment, workspace volume), and zip contents verified (`unzip -l`). No external app actions required/taken. Attribution (LivingBIM DOI 10.5281/zenodo.17934615, CC BY 4.0) included in the method note.

[verification] preflight: 3 pass, 0 fail, 0 warn; round 1: verifier empty reply (not verified); time 2296/3600s.