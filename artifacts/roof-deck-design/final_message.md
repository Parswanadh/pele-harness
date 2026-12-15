## Delivered (exact path)

`/filesystem/final_batch4__structural_task7_roof_deck_design__blind/output/submission.zip` (verified present, 24,095 bytes) containing at root:
- `deck_design.xlsx`
- `roof_deck_plan.dxf`
- `constraint_register.xlsx`
- `design_basis.md`

(Each also present individually in `/filesystem/final_batch4__structural_task7_roof_deck_design__blind/output/`.)

## Key results (final)

- **Governing docs (conflict resolution):** EOR-DC-RD-01 Rev 2 (31 Jul 2026) supersedes Rev 1 (T-118); LAT-2026-003 Rev 1 governs lateral model/forces; SNOW-2026-014 Rev 0 (pg=63 psf RC II, AHJ accepted 2026-04-28) governs snow (Is applied by EOR, not embedded); DC2-A-STR Rev C / A-201 Rev C geometry of record (SCR-N at grids 4–9, grid G, y=163.667 ft); OBD-DC2-A (NORDECK B-36, mechanical only, G60); UFC 3-301-01 (2023 Ch.6) deflection.
- **Snow/seismic basis (DesignBasis):** PG=63 psf, Ce=0.9, Ct=1.0, Is=1.10, Pf=43.659 psf, gamma=22.19 pcf, Lr=20 psf, qh=29.93 psf, A_ZONE=12.8 ft, SDS=0.44, Ie=1.25, R=3.25, W_seismic=26.732 psf (18.0+0.2*Pf), Fpx=195.43 kip, WIND_X=118.0 kip, WIND_Y=152.0 kip, DIAPHRAGM_CLASS=semi-rigid.
- **Drifts (peak surcharge over balanced pf, band on axis normal to face running outward from face):** MEP-PH-1 W: 104.28 psf, x 41.20–60.00 (leeward, wind from E, lu=120 ft upper roof); SCR-N S: 89.46 psf, y 147.54–163.67 (windward, wind from S, lu=163.667 ft); PARAPET N (inside north parapet): 34.01 psf, y 167.07–179.33 (windward rule 5.4.6, lu=180 ft, truncated); RTU-1 E: 98.17 psf, x 36.00–53.70 (windward, wind from E, lu=204 ft). (Recomputed per EOR §5.4.1–5.4.6/ASCE 7 drift form; corrected in final xlsx.)
- **Zoning (2 zones, 13 rectangles, 6-ft module, no overlaps, full coverage except framed openings):** Z1 (18 ga, 36/9, SCREW-10, ns=4, 4 rects, 25,704 sf) = perimeter/boundary/drift bands (S/N 36-ft bands, W middle band

[verification] preflight: 4 pass, 0 fail, 0 warn; round 1: verifier gaps: 1 -> repair done; round 2: verifier gaps: 5 -> repair done; not re-verified after the final repair: 5 gap(s); time 3570/3600s.