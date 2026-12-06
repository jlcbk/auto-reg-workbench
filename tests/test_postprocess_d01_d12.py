"""Executable regression tests enforcing D01-D12 rules from PDF_TO_MD_DEFECT_LEDGER_AND_SOP.md
and verifying parity with skills/std-pdf-to-markdown/scripts/.
"""

from __future__ import annotations

import base64
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENGINE_DIR = PROJECT_ROOT / "engine"
SKILL_SCRIPTS_DIR = PROJECT_ROOT / "skills" / "std-pdf-to-markdown" / "scripts"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from oxr_client import localize_oxr_images  # noqa: E402
from postprocess_ocr_markdown import (  # noqa: E402
    latex_to_clean_engineering_text,
    lift_table_bottom_notes_outside,
    normalize_heading_hierarchy,
    normalize_inline_latex_and_tables,
    restore_html_table_subscripts_and_footnotes,
    strip_toc_and_watermarks,
)
from probe_p2_table_anomalies import analyze_table  # noqa: E402


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestPostprocessD01ToD12(unittest.TestCase):
    # D01 / Watermarks & TOC
    def test_strip_toc_and_watermarks(self) -> None:
        raw = (
            "# GB 12676—2014\n"
            "使用方：内部测试单位\n"
            "水印制作：库七七 www.kqqw.com\n"
            "# 目次\n"
            "前言 …………………… 1\n"
            "1 范围 ………………… 2\n"
            "## 前言\n"
            "本文件按照 GB/T 1.1 起草。\n"
        )
        out = strip_toc_and_watermarks(raw)
        self.assertNotIn("使用方", out)
        self.assertNotIn("库七七", out)
        self.assertNotIn("目次", out)
        self.assertNotIn("……", out)
        self.assertIn("## 前言", out)
        self.assertIn("本文件按照", out)

    # D02: Inline & HTML table LaTeX -> clean engineering text
    def test_d02_latex_to_clean_engineering_text(self) -> None:
        expr = r"\leqslant {0.15v} + \frac{{100}}{30}\times \frac{{v}^{2}}{130}"
        clean = latex_to_clean_engineering_text(expr)
        self.assertIn("≤", clean)
        self.assertIn("(100/30)", clean)
        self.assertIn("(v²/130)", clean)
        self.assertNotIn("\\frac", clean)
        self.assertEqual(latex_to_clean_engineering_text(r"M_{2}"), "M2")
        self.assertEqual(latex_to_clean_engineering_text(r"23^\circ C"), "23℃")
        self.assertEqual(latex_to_clean_engineering_text(r"1.5\,\mathrm{m/s^{2}}"), "1.5 m/s²")

    # D05: Base64 image unpacking inside HTML tables
    def test_d05_unpacks_inline_base64_images_to_assets(self) -> None:
        png_1x1 = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
        b64 = base64.b64encode(png_1x1).decode("ascii")
        md = f'<table><tr><td><img src="data:image/png;base64,{b64}"/></td></tr></table>'
        with tempfile.TemporaryDirectory() as tmp:
            assets_dir = Path(tmp) / "assets"
            localized, ok, fail = localize_oxr_images(md, assets_dir, rel_prefix="assets")
            self.assertEqual(ok, 1)
            self.assertEqual(fail, 0)
            self.assertNotIn("data:image/png;base64", localized)
            self.assertIn("assets/table_img_", localized)
            self.assertEqual(len(list(assets_dir.glob("table_img_*.png"))), 1)

    # D06 & D09: HTML table <sub>, <sup> footnotes a-z, protected img attrs, idempotency
    def test_d06_d09_subscripts_and_footnotes_a_to_z_idempotent(self) -> None:
        tb = (
            '<table>'
            '<tr><th>参数 a_1</th><th>厚度a</th><th>限值</th><th>图示</th></tr>'
            '<tr><td>E_R</td><td>17 100^g</td><td>20 000^z</td><td><img src="assets/table_img_1.png"/></td></tr>'
            '<tr><td colspan="4">a 反光膜贴覆在基板上的厚度。</td></tr>'
            '</table>'
        )
        once = restore_html_table_subscripts_and_footnotes(tb)
        self.assertIn("a<sub>1</sub>", once)
        self.assertIn("E<sub>R</sub>", once)
        self.assertIn("厚度<sup>a</sup>", once)
        self.assertIn("17 100<sup>g</sup>", once)
        self.assertIn("20 000<sup>z</sup>", once)
        self.assertIn('src="assets/table_img_1.png"', once)  # Must never corrupt img attrs
        twice = restore_html_table_subscripts_and_footnotes(once)
        self.assertEqual(once, twice)

    # D07: Bare LaTeX symbols immediately followed by CJK characters
    def test_d07_bare_latex_before_chinese_chars(self) -> None:
        md = r"检验结果：\surd为合格，\bigcirc为可选，范围 10\sim20，单位 \mathrmHz，\textdegree。"
        out = normalize_inline_latex_and_tables(md)
        self.assertIn("√为合格", out)
        self.assertIn("○为可选", out)
        self.assertIn("10～20", out)
        self.assertIn("Hz", out)
        self.assertIn("°", out)
        self.assertNotIn(r"\surd", out)
        self.assertNotIn(r"\bigcirc", out)

    # D10: Lift full-width bottom notes outside </table> and dedup echoed notes
    def test_d10_lift_table_bottom_notes_and_dedup_echo(self) -> None:
        md = (
            "<table>"
            "<tr><th>车型</th><th>长</th></tr>"
            "<tr><td>货车</td><td>12000</td></tr>"
            '<tr><td colspan="2">注1：本栏数值仅适用于半挂牵引车实际测量场景。</td></tr>'
            "</table>\n\n"
            "注1：本栏数值仅适用于半挂牵引车实际测量场景。\n\n"
            "4.2 后续正文\n"
        )
        out = normalize_inline_latex_and_tables(md)
        self.assertNotIn('colspan="2"', out)
        self.assertEqual(out.count("仅适用于半挂牵引车实际测量场景"), 1)
        self.assertIn("> 注1：本栏数值仅适用于半挂牵引车实际测量场景。", out)

    # D11: Numeric footnotes & 1-4 level heading hierarchy + strip `#` from long prose
    def test_d11_numeric_footnotes_and_heading_hierarchy(self) -> None:
        md = (
            "# GB 21670—2025 乘用车制动系统\n"
            "# 6 试验方法\n"
            "# 6.1 一般要求\n"
            "# 6.1.4 制动试验\n"
            "# 6.1.4.1 冷态效能\n"
            "# 6.1.4.2 本条为没有标题的长正文条款，包含句号并且字数明显超过阈值，不应被渲染为大号标题。\n"
            "# F.1 附录子节标题\n"
            "详见说明^7)。\n"
            "[^26]: 7）如有必要，可在试验前进行磨合。\n"
        )
        step1 = normalize_inline_latex_and_tables(md)
        out = normalize_heading_hierarchy(step1, "GB 21670—2025", "乘用车制动系统")
        self.assertIn("## 6 试验方法", out)
        self.assertIn("### 6.1 一般要求", out)
        self.assertIn("#### 6.1.4 制动试验", out)
        self.assertIn("##### 6.1.4.1 冷态效能", out)
        self.assertIn("\n6.1.4.2 本条为没有标题的长正文条款", out)
        self.assertIn("### F.1 附录子节标题", out)
        self.assertIn("详见说明<sup>7)</sup>。", out)
        self.assertIn("> <sup>7)</sup> 如有必要，可在试验前进行磨合。", out)

    # D12: Triple $$ and nested $$ block math repair without merging adjacent separate formulas
    def test_d12_block_formula_triple_and_nested_repair(self) -> None:
        nested = "计算如下：\n$$\n\n$$\nS = 0.1v + \\frac{v^2}{150}\n$$\n\n$$\n\n下一段"
        out = normalize_inline_latex_and_tables(nested)
        self.assertEqual(out.count("$$"), 2)

        triple_tag = "$$\nF = m a\n$$ \\tag{20}\n$$\n"
        out2 = normalize_inline_latex_and_tables(triple_tag)
        self.assertEqual(out2.count("$$"), 2)
        self.assertIn(r"\tag{20}", out2)

    # P2 Probe: A-class missing image cell and D-class raw LaTeX detection
    def test_p2_table_anomaly_probe_detects_missing_img_and_raw_latex(self) -> None:
        tb = (
            "<table>"
            "<tr><th>编号</th><th>图形</th><th>公式</th></tr>"
            r"<tr><td>01</td><td></td><td>\frac{1}{2} + \times + \mathrm{A}</td></tr>"
            "</table>"
        )
        info = analyze_table(tb)
        self.assertEqual(info["empty_img_col_tds"], 1)
        self.assertGreaterEqual(info["raw_latex_cnt"], 3)

    # Standalone skill parity check (postprocess_md.py & probe_quality.py)
    def test_standalone_skill_scripts_parity(self) -> None:
        skill_post = _load_module("skill_postprocess_md", SKILL_SCRIPTS_DIR / "postprocess_md.py")
        skill_probe = _load_module("skill_probe_quality", SKILL_SCRIPTS_DIR / "probe_quality.py")

        sample = (
            "# GB TEST 测试标准\n"
            "使用方：测试\n"
            "# 5.1.1.1 小标题\n"
            "结果：\\surd通过，见^7)。\n"
            "<table><tr><th>a_1</th></tr><tr><td>$M_{2}$</td></tr></table>\n"
        )
        cleaned = skill_post.postprocess_markdown(sample, fallback_title="GB_TEST")
        self.assertNotIn("使用方", cleaned)
        self.assertIn("##### 5.1.1.1 小标题", cleaned)
        self.assertIn("√通过", cleaned)
        self.assertIn("<sup>7)</sup>", cleaned)
        self.assertIn("a<sub>1</sub>", cleaned)
        self.assertIn("M2", cleaned)

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.md"
            p.write_text(cleaned, encoding="utf-8")
            res = skill_probe.probe_markdown_file(p)
            self.assertTrue(res["passed"])


if __name__ == "__main__":
    unittest.main()
