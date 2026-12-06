#!/usr/bin/env python3
"""
P2 高危表格与视觉异常全库巡检探针 (P2 Table & Visual Anomaly Probe — Read-Only)

只做只读体检、不改动任何现有 OXR-1.0-v2 成果，精准定位全库 209 份标准中真正需要
「原 PDF 切图 / Gemini VLM 原图视觉精校」的极少数高危表格：
1. [A 类 · 图文表疑似漏图] 表头含 图形/图样/标志/符号/示意，但同列出现空 <td></td>；
2. [B 类 · 密集数据空单元格] 排除"备注"列后，表内空数据格占比 > 35% 或单表空格 >= 12 个（疑似跨页错位/识别丢失）；
3. [C 类 · 疑似漏表/拍平] 正文声明表题数 >= 3 且 HTML <table> 数量不足声明数 50%；
4. [D 类 · 块公式奇偶错位 / 表内残留公式命令] 奇数个 $$ 或表内残留 \\frac / \\mathrm 等。

输出：
- knowledge_base/operations/p2_table_anomaly_report.json
- docs/P2_TABLE_ANOMALY_AUDIT_REPORT.md
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REG_ROOT = PROJECT_ROOT / "knowledge_base" / "regulations"
OPS_DIR = PROJECT_ROOT / "knowledge_base" / "operations"
DOCS_DIR = PROJECT_ROOT / "docs"

IMG_HEADER_PAT = re.compile(r"图形|图样|标志|符号|示意|图标|形状|外观")
NOTE_HEADER_PAT = re.compile(r"备注|说明|附注|注$")


def analyze_table(tb_html: str) -> dict[str, Any]:
    trs = re.findall(r"<tr\b[^>]*>[\s\S]*?</tr>", tb_html, flags=re.IGNORECASE)
    if not trs:
        return {"rows": 0}
    header_tds = re.findall(r"<t[hd]\b[^>]*>([\s\S]*?)</t[hd]>", trs[0], flags=re.IGNORECASE)
    header_texts = [re.sub(r"<[^>]+>", "", c).strip() for c in header_tds]

    img_col_indices = {i for i, h in enumerate(header_texts) if IMG_HEADER_PAT.search(h)}
    note_col_indices = {i for i, h in enumerate(header_texts) if NOTE_HEADER_PAT.search(h)}

    total_data_tds = 0
    empty_non_note_tds = 0
    empty_img_col_tds = 0
    has_any_img = "<img" in tb_html.lower()

    for tr in trs[1:]:
        tds = re.findall(r"<td\b[^>]*>([\s\S]*?)</td>", tr, flags=re.IGNORECASE)
        for col_i, cell in enumerate(tds):
            total_data_tds += 1
            plain = re.sub(r"<[^>]+>", "", cell).strip()
            is_empty = (not plain) and ("<img" not in cell.lower())
            if is_empty:
                if col_i in img_col_indices:
                    empty_img_col_tds += 1
                if col_i not in note_col_indices:
                    empty_non_note_tds += 1

    # 表内残留裸 LaTeX
    raw_latex = re.findall(r"\\(?:frac|sqrt|mathrm|text|times|leqslant|geqslant|sum|int)\b", tb_html)
    empty_ratio = (empty_non_note_tds / total_data_tds) if total_data_tds > 0 else 0.0

    return {
        "rows": len(trs),
        "cols_row1": len(header_texts),
        "headers": header_texts[:8],
        "total_data_tds": total_data_tds,
        "empty_non_note_tds": empty_non_note_tds,
        "empty_ratio": round(empty_ratio, 3),
        "empty_img_col_tds": empty_img_col_tds,
        "has_any_img": has_any_img,
        "raw_latex_cnt": len(raw_latex),
    }


def main() -> None:
    # 载入 manifest 以获取标准号与原 PDF 路径
    meta_by_md: dict[str, dict[str, Any]] = {}
    for mf in sorted(OPS_DIR.glob("batch_*_manifest.json")):
        try:
            data = json.loads(mf.read_text(encoding="utf-8"))
            for d in data.get("documents", []):
                mp = d.get("document_md")
                if mp:
                    meta_by_md[str(Path(mp).resolve())] = {
                        "standard_code": d.get("standard_code", ""),
                        "source_pdf": d.get("source_pdf", ""),
                        "batch": mf.name,
                    }
        except Exception:
            pass

    a_list: list[dict[str, Any]] = []
    b_list: list[dict[str, Any]] = []
    c_list: list[dict[str, Any]] = []
    d_list: list[dict[str, Any]] = []

    all_mds = sorted(REG_ROOT.rglob("*.md"))
    total_tables_scanned = 0

    for mp in all_mds:
        txt = mp.read_text(encoding="utf-8", errors="ignore")
        meta = meta_by_md.get(str(mp.resolve()), {"standard_code": mp.stem, "source_pdf": "", "batch": "other"})
        code = meta["standard_code"] or mp.stem

        tables = list(re.finditer(r"<table[\s\S]*?</table>", txt, flags=re.IGNORECASE))
        total_tables_scanned += len(tables)

        for idx, m in enumerate(tables, 1):
            info = analyze_table(m.group(0))
            pre = txt[max(0, m.start() - 160) : m.start()].strip().splitlines()
            title = pre[-1][:60] if pre else ""

            if info.get("empty_img_col_tds", 0) >= 1:
                a_list.append({
                    "standard_code": code,
                    "table_idx": idx,
                    "title": title,
                    "empty_img_cells": info["empty_img_col_tds"],
                    "rows": info["rows"],
                    "headers": info["headers"],
                    "document_md": str(mp),
                    "source_pdf": meta["source_pdf"],
                })
            elif info.get("rows", 0) >= 4 and (
                info.get("empty_non_note_tds", 0) >= 12 and info.get("empty_ratio", 0) >= 0.30
            ):
                b_list.append({
                    "standard_code": code,
                    "table_idx": idx,
                    "title": title,
                    "empty_cells": info["empty_non_note_tds"],
                    "total_cells": info["total_data_tds"],
                    "empty_ratio": info["empty_ratio"],
                    "rows": info["rows"],
                    "document_md": str(mp),
                    "source_pdf": meta["source_pdf"],
                })

            if info.get("raw_latex_cnt", 0) >= 3:
                d_list.append({
                    "standard_code": code,
                    "issue": f"表#{idx} 残留 {info['raw_latex_cnt']} 处裸 LaTeX",
                    "title": title,
                    "document_md": str(mp),
                })

        # C 类：疑似漏表
        declared = set(re.findall(r"(?m)^[*#\s]*表\s*([A-Z]\.\d+|\d+)\b", txt))
        if len(declared) >= 3 and len(tables) < len(declared) * 0.5:
            c_list.append({
                "standard_code": code,
                "declared_tables": len(declared),
                "html_tables": len(tables),
                "document_md": str(mp),
                "source_pdf": meta["source_pdf"],
            })

        # D 类：奇数 $$
        if txt.count("$$") % 2 != 0:
            d_list.append({
                "standard_code": code,
                "issue": f"奇数个 $$ ({txt.count('$$')} 个)",
                "title": "",
                "document_md": str(mp),
            })

    report = {
        "scanned_markdown_files": len(all_mds),
        "scanned_html_tables": total_tables_scanned,
        "A_image_table_missing_cells": a_list,
        "B_dense_empty_data_tables": b_list,
        "C_suspected_missing_tables": c_list,
        "D_formula_or_latex_anomalies": d_list,
    }
    json_out = OPS_DIR / "p2_table_anomaly_report.json"
    json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 生成可读 Markdown 报告
    md_lines = [
        "# P2 全库高危表格与视觉异常只读体检报告",
        "",
        f"- 扫描范围：**{len(all_mds)}** 份 Markdown、**{total_tables_scanned}** 张二维 HTML 表格",
        f"- **A 类（图文表疑似漏图）**：**{len(a_list)}** 张表",
        f"- **B 类（密集非备注空单元格 ≥30% 且 ≥12 格）**：**{len(b_list)}** 张表",
        f"- **C 类（声明表题 ≥3 但 HTML 表不足一半）**：**{len(c_list)}** 份文档",
        f"- **D 类（奇数 `$$` 或表内残留裸 LaTeX）**：**{len(d_list)}** 项",
        "",
        "## A 类：图文表疑似漏图（最优先原 PDF 切图 / VLM 精校）",
        "",
    ]
    for x in a_list[:30]:
        md_lines.append(f"- **{x['standard_code']}** 表#{x['table_idx']} (`{x['title']}`) — 图形列空格 **{x['empty_img_cells']}** 个（{x['rows']} 行） | `{x['document_md']}`")

    md_lines += ["", "## B 类：密集空数据单元格大表（前 25 张）", ""]
    b_sorted = sorted(b_list, key=lambda x: x["empty_cells"], reverse=True)
    for x in b_sorted[:25]:
        md_lines.append(f"- **{x['standard_code']}** 表#{x['table_idx']} (`{x['title']}`) — 空格 **{x['empty_cells']}/{x['total_cells']}** ({x['empty_ratio']*100:.0f}%) | `{x['document_md']}`")

    md_lines += ["", "## C 类：疑似漏表/拍平文档", ""]
    for x in c_list:
        md_lines.append(f"- **{x['standard_code']}** — 声明 {x['declared_tables']} 表 vs HTML 仅 {x['html_tables']} 表 | `{x['document_md']}`")

    md_lines += ["", "## D 类：奇数 `$$` 与表内残留 LaTeX", ""]
    for x in d_list:
        md_lines.append(f"- **{x['standard_code']}** — {x['issue']} (`{x['title']}`) | `{x['document_md']}`")

    md_out = DOCS_DIR / "P2_TABLE_ANOMALY_AUDIT_REPORT.md"
    md_out.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print(f"✅ P2 只读体检完成！扫描 {len(all_mds)} 份标准、{total_tables_scanned} 张 HTML 表格：")
    print(f"   A 类（图文表疑似漏图）    : {len(a_list)} 张表")
    print(f"   B 类（密集空单元格大表）  : {len(b_list)} 张表")
    print(f"   C 类（疑似漏表/拍平文档） : {len(c_list)} 份文档")
    print(f"   D 类（奇数$$/表内LaTeX）  : {len(d_list)} 项")
    print(f"📄 详细报告: {md_out}")


if __name__ == "__main__":
    main()
