"""Executable regression tests replacing prose rules in PROJECT_ENGINEERING_EXPERIENCE_PLAYBOOK.md."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent.parent / "engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from domain_types import QualityAuditScorecard  # noqa: E402
from pdf_quality_pipeline import (  # noqa: E402
    audit_compiled_quality,
    clean_cell_text,
    grid_to_html_table,
    is_clause_subheading_line,
    is_valid_next_clause_id,
    normalize_col_count,
    repair_inline_formulas_and_symbols,
    unwrap_clause_paragraphs,
)


class TestPdfQualityPipelineInvariants(unittest.TestCase):
    # --- Playbook Experience 2: Vector 2D table reconstruction & cell cleanup ---

    def test_clean_cell_text_stitches_2017_decimals_and_unit_superscripts(self) -> None:
        self.assertEqual(clean_cell_text("≤5.\n0", is_2017=True), "≤5.0")
        self.assertEqual(clean_cell_text("m/s\n2"), "m/s²")
        self.assertEqual(clean_cell_text("kg/m 3"), "kg/m³")
        self.assertEqual(clean_cell_text("首行\na 注释条目"), "首行<br/>a 注释条目")

    def test_grid_to_html_table_reconstructs_colspan_rowspan_and_fullwidth_notes(self) -> None:
        rows = [
            ["车辆类型", "限值", None],
            ["M1", "≥60", "≥55"],
            [None, "≥50", "≥45"],
            ["注1：本表通栏注释应跨全列。", None, None],
        ]
        html = grid_to_html_table(rows)
        self.assertIn('<th colspan="2">限值</th>', html)
        self.assertIn('<td rowspan="2">M1</td>', html)
        self.assertIn('<td colspan="3">注1：本表通栏注释应跨全列。</td>', html)

    def test_normalize_col_count_pads_and_aligns_merged_rows(self) -> None:
        self.assertEqual(normalize_col_count([["A", None]], 3), [["A", None, None]])
        self.assertEqual(normalize_col_count([["A", "C"]], 3), [["A", None, "C"]])

    # --- Playbook Experience 3: Monotonic tree-successor clause state machine ---

    def test_is_valid_next_clause_id_allows_child_sibling_and_ancestor_next(self) -> None:
        seen = {"4.1": {}, "4.1.1": {}}
        self.assertTrue(is_valid_next_clause_id("4.1", "4.1.1", {}))
        self.assertTrue(is_valid_next_clause_id("4.1.1", "4.1.2", seen))
        self.assertTrue(is_valid_next_clause_id("4.1.2", "4.2", seen))
        self.assertTrue(is_valid_next_clause_id("4.1.2.1", "4.1.3", seen))
        self.assertTrue(is_valid_next_clause_id("4.1.2.1", "5.1", seen))

    def test_is_valid_next_clause_id_blocks_duplicates_backtracking_and_skips(self) -> None:
        seen = {"7.10.2.1": {}, "7.10.2.4": {}}
        # Duplicate overwrite blocked (GB 7258-2026 7.10.2.4 inline ref to 7.10.2.1)
        self.assertFalse(is_valid_next_clause_id("7.10.2.4", "7.10.2.1", seen))
        # Backtracking blocked even if unseen
        self.assertFalse(is_valid_next_clause_id("7.10.2.4", "7.10.2.2", {}))
        # Sibling skip blocked
        self.assertFalse(is_valid_next_clause_id("4.1.1", "4.8", {}))
        self.assertFalse(is_valid_next_clause_id("4.1.1", "4.1.3", {}))

    # --- Playbook Experience 5: Paragraph unwrapping 3 boundary guards ---

    def test_is_clause_subheading_line_distinguishes_headings_from_normative_prose(self) -> None:
        self.assertTrue(is_clause_subheading_line("漏水检查"))
        self.assertTrue(is_clause_subheading_line("车速表指示误差（最大设计车速不大于40 km/h 的机动车除外）"))
        self.assertFalse(is_clause_subheading_line("机动车应设置符合规定的车辆识别代号。"))
        self.assertFalse(is_clause_subheading_line("外廓尺寸，限值"))

    def test_unwrap_clause_paragraphs_guards_unclosed_parens_and_subheadings(self) -> None:
        # Unclosed paren before "5）" must NOT split as numbered list item
        raw = "漏水检查\n总面积不小于（4×10\n5）mm²的散热区域应无渗漏。\n表 1 限值（续）\n1）附加条件"
        unwrapped = unwrap_clause_paragraphs(raw)
        lines = unwrapped.splitlines()
        self.assertEqual(lines[0], "漏水检查")
        self.assertIn("（4×10 5）mm²", lines[1])
        self.assertEqual(len(lines), 3)  # unclosed paren prevented "5）" from splitting into a new line
        self.assertNotIn("表 1 限值（续）", unwrapped)
        self.assertEqual(lines[-1], "1）附加条件")

    # --- Playbook Experience 6: Formula repair & Python 3.14 escape safety ---

    def test_repair_inline_formulas_restores_formula_1_and_mfdd(self) -> None:
        sample1 = "车速表指示车速 V1（单位为千米每小时）与实际车速 V2（单位为千米每小时）之间应符合公式（1）的要求：0 ≤ V1 - V2 ≤ (V2 / 10) + 4 ……（1）"
        fixed1 = repair_inline_formulas_and_symbols(sample1)
        self.assertIn(r"\leqslant", fixed1)
        self.assertIn(r"\tag{1}", fixed1)

        sample2 = "充分发出的平均减速度 MFDD 见公式（2）：散乱字符……之间车辆行驶的距离，单位为米（m）。"
        fixed2 = repair_inline_formulas_and_symbols(sample2)
        self.assertIn(r"\mathrm{MFDD}", fixed2)
        self.assertIn(r"\tag{2}", fixed2)

    # --- Playbook Section 3: 7-metric quality audit gate ---

    def test_audit_compiled_quality_zero_defect_and_defect_detection(self) -> None:
        clean_clauses = {
            "2": {"raw_text": "规范性引用文件\n下列文件对于本文件的应用是必不可少的。\nGB 1589 汽车外廓尺寸限值"},
            "4.1": {"raw_text": "外廓尺寸\n<table><tr><td>OK</td></tr></table>"},
            "4.2": {"raw_text": "符合公式（1）：\n$$\n0 \\leqslant x\n$$"},
        }
        clean_report = audit_compiled_quality("CLEAN-TEST", clean_clauses)
        sc = QualityAuditScorecard.from_audit_dict(clean_report)
        self.assertTrue(sc.passed, f"Unexpected defects: {sc.defect_violations()}")
        self.assertEqual(sc.tables_2d_injected, 1)

        dirty_clauses = {
            "2": {"raw_text": "规范性引用文件\n下列文件适用。\n使用磨损极限"},
            "4.1": {"raw_text": "≥60 ≥55 单位 m/s\n2"},
            "4.3": {"raw_text": "包含公式（1）但没有美元块\n左括号未闭合（测试\n续行）"},
        }
        dirty_report = audit_compiled_quality("DIRTY-TEST", dirty_clauses)
        dirty_sc = QualityAuditScorecard.from_audit_dict(dirty_report)
        self.assertFalse(dirty_sc.passed)
        self.assertEqual(dirty_sc.missing_clause_ids, 1)  # 4.2 missing
        self.assertEqual(dirty_sc.chapter2_orphan_lines, 1)
        self.assertEqual(dirty_sc.flattened_table_leaks, 1)
        self.assertEqual(dirty_sc.dangling_superscripts, 1)
        self.assertEqual(dirty_sc.unformatted_formulas, 1)
        self.assertEqual(dirty_sc.broken_paren_splits, 1)


if __name__ == "__main__":
    unittest.main()
