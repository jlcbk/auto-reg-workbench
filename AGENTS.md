# Homologation Repo Instructions (Domain-Only)

## Verification
Run `.venv/bin/python scripts/ci_check.py` before finishing. Canonical enums/types live in `engine/domain_types.py`.

## Irreducible Domain Judgment Rules
1. **《附3》industry naming**: Strip the chapter-5 prefix `5.` in user-facing labels (`5.47` → `第47项`, `5.47.1` → `第47项(47.1)`, `5.A3` → `第A3项`).
2. **Dual-version default**: When a《附3》test item has both legacy and latest editions (e.g., `5.47.2` vs `5.47.3`, `5.48.1.1` vs `5.48.1.2`), default to the latest edition unless the user explicitly specifies the legacy standard.
3. **Substantive vs. editorial diffing**: Treat clause renumbering, edition-year bumps (e.g., `2008`→`2025`), item reordering, and GB/T 1.1 phrasing tweaks (`本标准`→`本文件`, `应符合`→`应满足`) as **substantively unchanged** (not changes). Flag only true engineering/exemption shifts using `ChangeType` (`added`, `deleted`, `tightened`, `relaxed`, `scope_expanded`, `method_changed`), e.g., software-version exemption relaxation ("不影响...允许不同") or tightening ("相同或增加"→"相同").
4. **Cross-ministry envelope**: For commercial vehicles, reconcile MIIT (`GB`/`附3`), MOT (`JT/T`), MPS (`GA`), and MEE (`HJ`) by taking the strictest applicable envelope.
5. **External consultation feedback**: When drafting industry feedback for tightening/breaking changes, keep tone professional and constructive: cite exact standard/clause, propose concrete wording or transition period, and justify via engineering feasibility or test consistency.
