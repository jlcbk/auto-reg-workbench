#!/usr/bin/env python3
"""
独立 P2 四类质量探针与原 PDF 200 DPI 精准切图助手 (Standalone Quality Probe)

用法：
1. 质量体检（单文件或目录）：
   python probe_quality.py --input /path/to/out_dir
2. 遇到 A 类图文表漏图时，按 200 DPI 提取原 PDF 指定页的全部嵌入图：
   python probe_quality.py --extract-page /path/to/std.pdf 19 /path/to/out/assets
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import pymupdf

IMG_HEADER_PAT = re.compile(r"图形|图样|标志|符号|示意|图标|形状|外观")
NOTE_HEADER_PAT = re.compile(r"备注|说明|附注|注$")


def probe_markdown_file(md_path: Path) -> dict[str, Any]:
    txt = md_path.read_text(encoding="utf-8", errors="ignore")
    tables = list(re.finditer(r"<table[\s\S]*?</table>", txt, flags=re.IGNORECASE))
    a_hits, b_hits, d_hits = [], [], []

    for idx, m in enumerate(tables, 1):
        tb = m.group(0)
        trs = re.findall(r"<tr\b[^>]*>[\s\S]*?</tr>", tb, flags=re.IGNORECASE)
        if not trs:
            continue
        headers = [re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<t[hd]\b[^>]*>([\s\S]*?)</t[hd]>", trs[0], flags=re.I)]
        img_cols = {i for i, h in enumerate(headers) if IMG_HEADER_PAT.search(h)}
        note_cols = {i for i, h in enumerate(headers) if NOTE_HEADER_PAT.search(h)}

        empty_img = empty_non_note = total_data = 0
        for tr in trs[1:]:
            for ci, cell in enumerate(re.findall(r"<td\b[^>]*>([\s\S]*?)</td>", tr, flags=re.I)):
                total_data += 1
                if not re.sub(r"<[^>]+>", "", cell).strip() and "<img" not in cell.lower():
                    if ci in img_cols:
                        empty_img += 1
                    if ci not in note_cols:
                        empty_non_note += 1

        if empty_img >= 1:
            a_hits.append({"table_idx": idx, "empty_img_cells": empty_img, "rows": len(trs)})
        elif len(trs) >= 4 and empty_non_note >= 600:
            b_hits.append({"table_idx": idx, "empty_cells": empty_non_note, "total_cells": total_data})

        raw_latex = re.findall(r"\\(?:frac|sqrt|mathrm|text|times|leqslant|geqslant|sum|int)\b", tb)
        if len(raw_latex) >= 3:
            d_hits.append(f"表#{idx} 残留 {len(raw_latex)} 处裸 LaTeX")

    declared = set(re.findall(r"(?m)^[*#\s]*表\s*([A-Z]\.\d+|\d+)\b", txt))
    c_missing = len(declared) >= 3 and len(tables) < len(declared) * 0.5
    if txt.count("$$") % 2 != 0:
        d_hits.append(f"奇数个 $$ ({txt.count('$$')} 个)")

    return {
        "file": str(md_path),
        "chars": len(txt),
        "tables": len(tables),
        "A_image_missing": a_hits,
        "B_huge_empty_tables": b_hits,
        "C_missing_tables": c_missing,
        "D_formula_issues": d_hits,
        "passed": not (a_hits or b_hits or c_missing or d_hits),
    }


def extract_page_images(pdf_path: Path, page_1based: int, out_dir: Path, dpi: int = 200) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(pdf_path))
    page = doc[page_1based - 1]
    infos = sorted(page.get_image_info(xrefs=True), key=lambda x: x["bbox"][1])
    saved = []
    for i, info in enumerate(infos, 1):
        op = out_dir / f"p{page_1based}_img_{i:02d}.png"
        page.get_pixmap(clip=pymupdf.Rect(info["bbox"]), dpi=dpi).save(str(op))
        saved.append(str(op))
    doc.close()
    return saved


def main() -> None:
    parser = argparse.ArgumentParser(description="P2 四类质量探针与原 PDF 切图工具")
    parser.add_argument("--input", type=str, help="待体检的 Markdown 文件或输出目录")
    parser.add_argument("--extract-page", nargs=3, metavar=("PDF", "PAGE", "OUT_DIR"), help="按 200 DPI 提取 PDF 指定页的嵌入图")
    args = parser.parse_args()

    if args.extract_page:
        pdf_p, p_str, out_p = args.extract_page
        saved = extract_page_images(Path(pdf_p), int(p_str), Path(out_p))
        print(f"✅ 已从 {pdf_p} 第 {p_str} 页提取 {len(saved)} 张原图: {saved}")
        return

    if not args.input:
        parser.error("请提供 --input 或 --extract-page")

    target = Path(args.input)
    md_files = [target] if target.is_file() else sorted(target.rglob("*.md"))
    results = [probe_markdown_file(p) for p in md_files if "_cache" not in p.parts]
    passed = sum(1 for r in results if r["passed"])
    print(f"🔍 P2 质量体检完成：{passed}/{len(results)} 份全部通过")
    for r in results:
        if not r["passed"]:
            print(f"  ⚠️ {Path(r['file']).name}: A={len(r['A_image_missing'])}, B={len(r['B_huge_empty_tables'])}, C={r['C_missing_tables']}, D={r['D_formula_issues']}")
    if target.is_dir():
        rp = target / "p2_quality_report.json"
        rp.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"📄 详细质检报告: {rp}")


if __name__ == "__main__":
    main()
