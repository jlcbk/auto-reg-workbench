#!/usr/bin/env python3
"""
C 级编码乱码/坏字库文档全自动 OCR 洗白 + B 级条款欠切精细化重切引擎
(Zero-Token Automated Repair Engine for encoding_broken Tier-1 PDFs & Under-Segmented B-Grade Docs)
"""

from __future__ import annotations

import json
import os
import re
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from compile_inbox_incremental import (
    OPS_DIR,
    build_swift_vision_ocr_binary,
    compile_single_scanned_pdf,
    fix_text_artifacts,
)

# 改进版条款标题匹配：兼容多级编号 (4.1.2.3 / A.2.1)、章节标题 (4 技术要求)、特殊章 (前言/附录A)
RELAXED_CLAUSE_RE = re.compile(
    r"^(?:(前言|引言|参考文献|附录\s*[A-Z](?:\s*[（(][^）)]+[）)])?)|([A-Z]\.\d+(?:\.\d+)*|\d+(?:\.\d+){1,4})|(\d{1,2})\s+([\u4e00-\u9fff]{2,20}))\s*(.*)$"
)


def segment_clauses_relaxed(full_md: str, std_code: str) -> list[dict[str, Any]]:
    """
    改进版国标条款切分器：
    - 支持任意合法多级条款号（如 4.1、4.1.2、A.2.1），不再因前一条略微跳号而把后 20 页全部吞进一个大块；
    - 严格过滤单位行（如 10 km/h）、纯数字页码、以及明显是句内数字的伪标题。
    """
    lines = full_md.splitlines()
    clauses: list[dict[str, Any]] = []
    cur_id = "0"
    cur_title = "封面与前置信息"
    cur_buf: list[str] = []
    in_table = False

    def flush():
        nonlocal cur_buf
        body = fix_text_artifacts("\n".join(cur_buf))
        if body:
            clauses.append({"clause_id": cur_id, "title": cur_title, "raw_text": body})
        cur_buf = []

    for ln in lines:
        s = ln.strip()
        if s.startswith("<table"):
            in_table = True
        if in_table:
            cur_buf.append(ln)
            if "</table>" in s:
                in_table = False
            continue

        m = RELAXED_CLAUSE_RE.match(s)
        is_new = False
        new_id = ""
        new_title = ""
        if m:
            special, multi_id, top_num, top_title, rest = m.group(1), m.group(2), m.group(3), m.group(4), (m.group(5) or "").strip()
            if special:
                is_new = True
                new_id = re.sub(r"\s+", "", special)[:16]
                new_title = rest or special
            elif top_num and top_title:
                if 1 <= int(top_num) <= 25 and not re.search(r"[。；;，,]", top_title):
                    is_new = True
                    new_id = top_num
                    new_title = top_title
            elif multi_id:
                first_part = multi_id.split(".")[0]
                if (first_part.isdigit() and 1 <= int(first_part) <= 25) or re.match(r"^[A-Z]$", first_part):
                    # 过滤物理单位或百分比、日期、小数区间
                    if not re.match(r"^(km/h|m/s|mm|cm|kg|kPa|MPa|N|dB|%|℃|s|min|h|L|kW|V|A|~|～|-|—|×|±|\))", rest, re.I):
                        if not re.match(r"^\d+\.\d+\s*$", s):
                            is_new = True
                            new_id = multi_id
                            new_title = rest[:48] if (rest and len(rest) <= 48 and not re.search(r"[。；;]", rest)) else ""

        if is_new:
            flush()
            cur_id = new_id
            cur_title = new_title
            cur_buf = [ln]
        else:
            cur_buf.append(ln)

    flush()
    if not clauses:
        clauses.append({"clause_id": "1", "title": std_code, "raw_text": fix_text_artifacts(full_md)})
    return clauses


def is_encoding_broken(doc: dict[str, Any]) -> bool:
    md_p = Path(doc["document_md"])
    if not md_p.exists():
        return True
    txt = md_p.read_text(encoding="utf-8")
    pages = max(1, doc.get("pages_count", 1))
    total = len(txt)
    zh = sum(1 for c in txt if "\u4e00" <= c <= "\u9fff")
    pua = sum(1 for c in txt if ("\ue000" <= c <= "\uf8ff") or c == "\ufffd")
    zh_ratio = zh / max(1, total)
    garbled_ratio = pua / max(1, total)
    chars_per_page = total / pages
    return (
        garbled_ratio > 0.005
        or (total > 200 and zh_ratio < 0.12 and "EN" not in doc["standard_code"])
        or chars_per_page < 120
    )


def repair_one_ocr_doc(pdf_path_str: str, ocr_bin_str: str) -> dict[str, Any]:
    res = compile_single_scanned_pdf(pdf_path_str, ocr_bin_str)
    md_p = Path(res["document_md"])
    clauses_p = Path(res["clauses_json"])
    full_md = md_p.read_text(encoding="utf-8")
    clauses = segment_clauses_relaxed(full_md, res["standard_code"])
    clauses_p.write_text(json.dumps(clauses, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    res["clauses_count"] = len(clauses)
    return res


def main() -> None:
    m5_path = OPS_DIR / "batch_5_native_manifest.json"
    m6_path = OPS_DIR / "batch_6_ocr_manifest.json"
    m5 = json.loads(m5_path.read_text(encoding="utf-8"))
    m6 = json.loads(m6_path.read_text(encoding="utf-8"))

    broken_docs = []
    healthy_native_docs = []
    resegmented_cnt = 0

    for d in m5.get("documents", []):
        if is_encoding_broken(d):
            broken_docs.append(d)
        else:
            # 对 B 级条款欠切文档执行精细化重切
            if d.get("pages_count", 0) >= 10 and d.get("clauses_count", 0) < 20:
                md_p = Path(d["document_md"])
                clauses_p = Path(d["clauses_json"])
                if md_p.exists():
                    new_clauses = segment_clauses_relaxed(md_p.read_text(encoding="utf-8"), d["standard_code"])
                    if len(new_clauses) > d.get("clauses_count", 0):
                        clauses_p.write_text(json.dumps(new_clauses, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                        print(f"   ✂️ [B级重切] {d['standard_code']:18s}: {d['clauses_count']}条 -> {len(new_clauses)}条", flush=True)
                        d["clauses_count"] = len(new_clauses)
                        resegmented_cnt += 1
            healthy_native_docs.append(d)

    print(f"🔍 检测结果：需 OCR 洗白的 encoding_broken 假文字层文档 = {len(broken_docs)} 份 | B级重切精细化 = {resegmented_cnt} 份", flush=True)

    if broken_docs:
        t0 = time.perf_counter()
        ocr_bin = build_swift_vision_ocr_binary()
        repaired_docs: list[dict[str, Any]] = []
        workers = min(4, os.cpu_count() or 4)
        print(f"🚀 启动 {workers} 路 Apple Silicon Neural Engine 并行 OCR 洗白 {len(broken_docs)} 份乱码/坏字库标准...", flush=True)
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(repair_one_ocr_doc, d["source_pdf"], str(ocr_bin)): d for d in broken_docs}
            done = 0
            for f in as_completed(futs):
                orig = futs[f]
                done += 1
                try:
                    new_d = f.result()
                    repaired_docs.append(new_d)
                    print(f"   ✅ 洗白进度 {done}/{len(broken_docs)} | {new_d['standard_code']:18s} ({new_d['pages_count']}页, {new_d['clauses_count']}条)", flush=True)
                except Exception as exc:
                    print(f"   ❌ 洗白失败 {orig['standard_code']}: {exc}", flush=True)
                    healthy_native_docs.append(orig)

        # 更新 batch_5 和 batch_6 清单（去重）
        m5["documents"] = sorted(healthy_native_docs, key=lambda x: x["standard_code"])
        m5["total_source_pdfs"] = len(m5["documents"])
        m5["total_clauses"] = sum(x["clauses_count"] for x in m5["documents"])
        m5_path.write_text(json.dumps(m5, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        existing_m6_by_pdf = {x["source_pdf"]: x for x in m6.get("documents", [])}
        for rd in repaired_docs:
            existing_m6_by_pdf[rd["source_pdf"]] = rd
        m6["documents"] = sorted(existing_m6_by_pdf.values(), key=lambda x: x["standard_code"])
        m6["total_source_pdfs"] = len(m6["documents"])
        m6["total_clauses"] = sum(x["clauses_count"] for x in m6["documents"])
        m6_path.write_text(json.dumps(m6, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"🎉 {len(repaired_docs)} 份乱码/坏字库文档 OCR 洗白完成，耗时 {round(time.perf_counter()-t0, 1)}s！", flush=True)
    else:
        m5["documents"] = sorted(healthy_native_docs, key=lambda x: x["standard_code"])
        m5["total_clauses"] = sum(x["clauses_count"] for x in m5["documents"])
        m5_path.write_text(json.dumps(m5, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
