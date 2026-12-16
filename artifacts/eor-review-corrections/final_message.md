**Delivered:** `/filesystem/dc_structural__eor_revision__blind/output/submission.zip` (20 KB, 7 top-level files, all present and parse-checked).

**Contents (exact required names):**
- `disposition_register.csv` (34 rows = 16 BP-2 + 18 BP-3 EOR comments)
- `sheet_index.csv` (56 rows; regenerated in AEC discipline order for BP-2/BP-3)
- `revision_log.csv` (45 rows; one per sheet in the issue for both packages)
- `issue_plan.csv` (45 rows; delivered PDF bundling for both packages)
- `continuation_sheet.md` (FC Fig 18-1 format for BP-2 Amendment 0003; BP-3 pre-advertisement statement)
- `constraint_register.xlsx` (22 governing/applied rows using template columns)
- `design_basis.md` (required single fenced JSON block + narratives a/b/c)

**Key decisions/results:**
- **BP-2 (N40085-26-R-2041, advertised 2026-07-06, bid 2026-09-28):** Issue state `AMENDMENT`, change number `0003` (CO memo control; two amendments already issued; three-cipher form). Revision mark “3”, date AUG 2026. Overflow `NONE` (8-row block; max existing row 2, mark 3 uses row 3). 22 sheets in issue (2 added: M-503, S-202; 20 replaced including GI-001 index). 5 bundles (<=50 MB/50 sheets, no discipline breakup). Production 21 calendar days (22 sheets / 4 per day + 5 bundles x 3 days), start 2026-08-31, finish 2026-09-20, delay D=0 (before 2026-09-28 bid opening). Ledger (recomputed): bundles $24,000 + sheets $27,800.38 (incl. $4,800.38 incorporated markup extent @ $26/sq in) + added sheets $12,800 + revision marks $5,280 + overflow $0 + non-concurrence $0 + delay $0 = **$69,880.38**.
- **BP-3 (N40085-26-R-3018, pending advertisement):** Issue state `PRE_ADVERTISEMENT_REISSUE`, no change number. CO memo (2026-08-26) controls advertisement date = 2026-11-09 (supersedes schedule export 2026-10-12); bid opening 2026-12-07. Corrections incorporated before advertisement (no continuation sheet/amendment number). 30-calendar-day pre-advertisement BCOES backcheck-start window applied (ER 415-1-11 §§6.e(2), 6.g) anchored to 2026-11-09 => backcheck start by 2026-10-10; comments resolved prior to bid opening. 23 sheets in issue (2 added: A-402, M-502; 21 replaced including GI-001). 3 bundles. Production 15 calendar days, finish 2026-09-14, D=0. No revision-block entries (pre-ad reissue). Overflow `NONE`. Ledger: bundles $14,400 + sheets $28,764.48 (incl. $4,614.48 incorporated markup extent) + added sheets $12,800 + revision marks $0 + overflow $0 + non-concurrence $0 + delay $0 = **$55,964.48**.
- **Void/unauthenticated markups (recorded, not change-driving):** EOR-2-019 (J. Vandermeer, S-501, no timestamp), EOR-3-020 (J. Vandermeer, S-501, no timestamp), EOR-3-022 (C. Ballantyne, not on reviewer roster), EOR-2-033/EOR-3-036 (closed at 60% review, not reopened), plus sheet-only unauthenticated/orphan/non-authorized sticky/strikeout annotations on BP-2 S-501/GI-002/M-301/S-201 and BP-3 S-501/A-001/E-501/S-101 (listed in `design_basis.md` void_markups with grounds).
- **Transitive impact sweep:** Changed views drove reissue of referencing sheets (discipline-crossing) and GI-001 drawing index update; added-sheet callouts included (M-503 from M-401, S-202 from S-101, A-402 from A-101, M-502 from M-101).
- **Layer conflict (narrative a):** Resolved by FC 1-300-09N Ch.12 CAD-standards precedence (Chapter 12 > latest DoD A/E/C CAD/Graphics > NCS); contract-drawing revision graphics use AEC CAD Std R6.2 layers `G-ANNO-REVC` (clouds) and `G-ANNO-REVS` (marks/text), not record-drawing Z-ANNO layers.
- **Title-block defects reported (evidence from issued PDFs):** BP-2 C-102 CHK_EQUALS_DES, BP-2 S-301 CHK_EQUALS_DRW, BP-3 A-501 CHK_EQUALS_DES, BP-3 T-101 CHK_EQUALS_DRW (recorded in JSON and narrative; to be corrected before issue).
- **No non-concurrences taken** (all valid directive/confirmable comments incorporated as changes/clarifications; avoids $2,400/comment + 1 day processing cost). No solicitation extension (D=0 for both packages).

**App actions:** None taken (no mail/tracker/case tools or instructions in this workspace; deliverable is the submission package only). All work performed from the provided project corpus.

[verification] preflight: 4 pass, 0 fail, 0 warn; round 1: verifier gaps: 3 -> repair done; round 2: verifier gaps: 8 -> repair done; not re-verified after the final repair: 8 gap(s); time 3570/3600s.