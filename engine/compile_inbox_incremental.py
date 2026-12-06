#!/usr/bin/env python3
"""
全量增量 PDF 法规编译引擎 (Incremental Multi-Tier PDF Compiler: Tier 1 Native Vector + Tier 2 Apple Vision OCR)

功能：
1. 自动比对 knowledge_base/operations/ingested_files_ledger.json 与 batch_1~4_manifest.json，
   仅增量挑选 inbox/ 中尚未编译入库的新增 PDF（完全跳过已入库文件）。
2. 自动分流：
   - Tier 1 (原生矢量 PDF): 使用 ProcessPoolExecutor 多核并行 + PyMuPDF 表格框物理挖空 + pdfplumber 2D HTML 表格
     + 跨页续表缝合 + 树状单调递增条款状态机，输出 batch_5_native_manifest.json；
   - Tier 2 (纯图片/扫描版 PDF): 使用 macOS 原生 Apple Silicon Vision Framework (VNRecognizeTextRequest)
     在本地 Neural Engine 高速识别中英文页面，结合树状条款状态机输出 batch_6_ocr_manifest.json。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import pdfplumber
import pymupdf

from pdf_quality_pipeline import grid_to_html_table


def is_valid_tree_successor(cur_id: str, cand_id: str) -> bool:
    """校验 cand_id 是否是 cur_id 在国标章节树上的合法后继节点（防跨行引用误切分）。"""
    try:
        c_parts = [int(x) for x in cur_id.split(".")]
        n_parts = [int(x) for x in cand_id.split(".")]
    except ValueError:
        return True
    # 1. 第一个子节点: 4.1 -> 4.1.1
    if n_parts == c_parts + [1]:
        return True
    # 2. 同级或祖先级的下一个兄弟节点: 4.1.3 -> 4.1.4 或 4.2 或 5
    for k in range(len(c_parts)):
        if k < len(n_parts) and n_parts[:k] == c_parts[:k]:
            if n_parts[k] == c_parts[k] + 1 and all(x == 1 for x in n_parts[k + 1 :]):
                return True
            if k == 0 and len(n_parts) == 1 and c_parts[0] < n_parts[0] <= c_parts[0] + 2:
                return True
    return False

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INBOX_DIR = PROJECT_ROOT / "inbox"
KB_ROOT = PROJECT_ROOT / "knowledge_base"
OPS_DIR = KB_ROOT / "operations"
REG_ROOT = KB_ROOT / "regulations" / "CN"

STD_CITE_RE = re.compile(
    r"(GB/T|GB/Z|GB|GA/T|GA|HJ/T|HJ|JT/T|JT|QC/T|QC|XF|ISO|IEC|UN\s*R)\s*([0-9]+(?:\.[0-9]+)*)(?:\s*[-—–]\s*([0-9]{4}))?",
    re.IGNORECASE,
)

CLAUSE_HEAD_RE = re.compile(
    r"^(?:(前言|引言|参考文献|附录\s*[A-Z](?:\s*[（(][^）)]+[）)])?)|([A-Z]\.\d+(?:\.\d+)*|\d+(?:\.\d+)*))\s*(.*)$"
)


def parse_std_identity(filename: str) -> dict[str, str]:
    stem = (
        Path(filename)
        .stem.replace("GB_T_", "GB/T ")
        .replace("GB_T ", "GB/T ")
        .replace("GB∕T", "GB/T")
        .replace("GBT", "GB/T")
        .replace("_", " ")
        .replace("—", "-")
        .replace("–", "-")
    )
    m = re.search(
        r"(GB/T|GB/Z|GB|GA/T|GA|HJ/T|HJ|JT/T|JT|QC/T|QC|XF)\s*([0-9]+(?:\.[0-9]+)*)(?:\s*-\s*([0-9]{4}))?",
        stem,
        re.IGNORECASE,
    )
    if m:
        prefix = m.group(1).upper()
        num = m.group(2)
        yr = m.group(3) or "latest"
        family = f"{prefix} {num}"
        std_code = f"{family}-{yr}" if yr != "latest" else family
        agency = prefix.split("/")[0]
        dir_name = re.sub(r"[^A-Za-z0-9.\-]+", "_", f"{family}_{yr}").strip("_")
        return {
            "standard_code": std_code,
            "family_code": family,
            "edition": yr,
            "agency": agency,
            "dir_name": dir_name,
        }
    safe = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff.\-]+", "_", Path(filename).stem).strip("_")
    return {
        "standard_code": safe,
        "family_code": safe,
        "edition": "latest",
        "agency": "GB",
        "dir_name": safe,
    }


def extract_title_and_dates(first_pages_text: str, fallback_code: str) -> tuple[str, str | None, str | None]:
    lines = [ln.strip() for ln in first_pages_text.splitlines() if ln.strip()]
    title_cn = fallback_code
    # 寻找封面标准中文名称
    for ln in lines[:40]:
        if any(k in ln for k in ("中华人民共和国", "国家标准", "ICS ", "CCS ", "代替", "发布", "实施", "国家市场监督", "国家标准化")):
            continue
        if re.match(r"^(GB|JT|GA|HJ|QC|XF)", ln, re.I):
            continue
        if len(ln) >= 4 and sum(1 for c in ln if "\u4e00" <= c <= "\u9fff") >= 4:
            title_cn = re.sub(r"\s+", "", ln)[:80]
            break

    pub_m = re.search(r"(20\d{2}-\d{2}-\d{2})\s*发布", first_pages_text)
    eff_m = re.search(r"(20\d{2}-\d{2}-\d{2})\s*实施", first_pages_text)
    return title_cn, (pub_m.group(1) if pub_m else None), (eff_m.group(1) if eff_m else None)


def fix_text_artifacts(text: str) -> str:
    s = text.replace("\r\n", "\n")
    s = re.sub(r"(m/s|kg/m|mm|cm|m)\s*\n\s*2\b", r"\1²", s)
    s = re.sub(r"(m/s|kg/m|mm|cm|m)\s*\n\s*3\b", r"\1³", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def segment_into_clauses(full_md: str, std_code: str) -> list[dict[str, Any]]:
    """使用树状单调递增状态机将 Markdown 切分为结构化 clauses 列表。"""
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
            clauses.append(
                {
                    "clause_id": cur_id,
                    "title": cur_title,
                    "raw_text": body,
                }
            )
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

        m = CLAUSE_HEAD_RE.match(s)
        is_new_clause = False
        new_id = ""
        new_title = ""
        if m:
            special, num_id, rest = m.group(1), m.group(2), (m.group(3) or "").strip()
            if special:
                is_new_clause = True
                new_id = re.sub(r"\s+", "", special)[:16]
                new_title = rest or special
            elif num_id:
                # 排除纯年份如 2024 或超大数字，排除正文句子开头的编号
                first_num = num_id.split(".")[0]
                if first_num.isdigit() and int(first_num) <= 30:
                    if cur_id == "0" or not cur_id[0].isdigit() or is_valid_tree_successor(cur_id, num_id):
                        # 避免把单位/数值行误当条号（如 "10 km/h"）
                        if not re.match(r"^(km/h|m/s|mm|cm|kg|kPa|MPa|N|dB|%|℃|s|min|h|L|kW|V|A)\b", rest, re.I):
                            is_new_clause = True
                            new_id = num_id
                            new_title = rest[:48] if len(rest) <= 48 and not re.search(r"[。；;]", rest) else ""
                elif re.match(r"^[A-Z]\.\d+", num_id):
                    is_new_clause = True
                    new_id = num_id
                    new_title = rest[:48] if len(rest) <= 48 and not re.search(r"[。；;]", rest) else ""

        if is_new_clause:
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


def extract_citations(full_md: str, own_family: str) -> list[str]:
    cites = set()
    for m in STD_CITE_RE.finditer(full_md):
        pref = m.group(1).upper().replace("  ", " ")
        num = m.group(2)
        yr = m.group(3)
        fam = f"{pref} {num}"
        if fam == own_family:
            continue
        cites.add(f"{fam}-{yr}" if yr else fam)
    return sorted(cites)[:120]


def compile_single_native_pdf(pdf_path_str: str) -> dict[str, Any]:
    """Tier 1: 使用 PyMuPDF + pdfplumber 物理坐标挖空与 2D HTML 表格还原单个原生矢量 PDF。"""
    pdf_path = Path(pdf_path_str)
    ident = parse_std_identity(pdf_path.name)
    out_dir = REG_ROOT / ident["agency"] / ident["dir_name"]
    out_dir.mkdir(parents=True, exist_ok=True)

    page_chunks: list[str] = []
    tables_count = 0
    first_pages_buf = []

    doc = pymupdf.open(str(pdf_path))
    n_pages = len(doc)
    with pdfplumber.open(str(pdf_path)) as plumber_pdf:
        for p_idx in range(n_pages):
            fitz_page = doc[p_idx]
            ph = fitz_page.rect.height
            # 1. pdfplumber 提取页面表格 BBox 与网格
            tb_bboxes: list[tuple[float, float, float, float]] = []
            tb_html_items: list[tuple[float, str]] = []
            try:
                p_page = plumber_pdf.pages[p_idx]
                found_tables = p_page.find_tables()
                for tb in found_tables:
                    rows = tb.extract()
                    if not rows or len(rows) < 2:
                        continue
                    # 忽略只有 1 列的边框装饰框
                    if max(len(r) for r in rows) < 2:
                        continue
                    bbox = tb.bbox  # (x0, top, x1, bottom)
                    tb_bboxes.append(bbox)
                    html_tb = grid_to_html_table(rows)
                    if html_tb:
                        tb_html_items.append((bbox[1], html_tb))
                        tables_count += 1
            except Exception:
                pass

            # 2. PyMuPDF 提取文本块，物理挖空表格框与顶/底页眉页脚
            elements: list[tuple[float, str]] = []
            blocks = fitz_page.get_text("dict").get("blocks", [])
            for blk in blocks:
                if blk.get("type") != 0:
                    continue
                bx0, by0, bx1, by1 = blk["bbox"]
                # 边缘限定剥离页眉页脚
                if by1 < 55 or by0 > ph - 52:
                    continue
                # 表格框物理挖空
                cx, cy = (bx0 + bx1) / 2.0, (by0 + by1) / 2.0
                if any((tx0 - 2 <= cx <= tx1 + 2 and ty0 - 2 <= cy <= ty1 + 2) for tx0, ty0, tx1, ty1 in tb_bboxes):
                    continue
                blk_lines = []
                for ln in blk.get("lines", []):
                    ltxt = "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
                    if ltxt:
                        blk_lines.append(ltxt)
                if blk_lines:
                    elements.append((by0, "\n".join(blk_lines)))

            elements.extend(tb_html_items)
            elements.sort(key=lambda x: x[0])
            page_text = "\n\n".join(txt for _, txt in elements)
            if p_idx < 3:
                first_pages_buf.append(page_text)
            if page_text.strip():
                page_chunks.append(page_text)

    doc.close()
    full_md = fix_text_artifacts("\n\n".join(page_chunks))
    title_cn, pub_date, eff_date = extract_title_and_dates("\n".join(first_pages_buf), ident["standard_code"])
    clauses = segment_into_clauses(full_md, ident["standard_code"])
    citations = extract_citations(full_md, ident["family_code"])

    md_path = out_dir / f"{ident['dir_name']}.md"
    clauses_path = out_dir / "clauses.json"
    md_path.write_text(f"# {ident['standard_code']} {title_cn}\n\n" + full_md + "\n", encoding="utf-8")
    clauses_path.write_text(json.dumps(clauses, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "source_pdf": str(pdf_path),
        "standard_code": ident["standard_code"],
        "family_code": ident["family_code"],
        "agency": ident["agency"],
        "edition": ident["edition"],
        "title_cn": title_cn,
        "publish_date": pub_date,
        "effective_date": eff_date,
        "pages_count": n_pages,
        "clauses_count": len(clauses),
        "tables_count": tables_count,
        "formulas_count": 0,
        "normative_citations": citations,
        "document_md": str(md_path),
        "clauses_json": str(clauses_path),
    }


def get_new_pdfs_split() -> tuple[list[Path], list[Path]]:
    known_hashes: set[str] = set()
    known_names: set[str] = {
        "Gonggao 产品准入审查要求+同一型式判定条件2026正式版.pdf",
        "汽车标准法规目录(2022).pdf",
    }
    ledger_p = OPS_DIR / "ingested_files_ledger.json"
    if ledger_p.exists():
        ledger = json.loads(ledger_p.read_text(encoding="utf-8"))
        for k, v in ledger.get("files", ledger).items():
            if isinstance(v, dict):
                if v.get("sha256"):
                    known_hashes.add(v["sha256"])
                known_names.add(Path(k).name)
                if v.get("source_pdf"):
                    known_names.add(Path(v["source_pdf"]).name)

    for i in range(1, 5):
        mp = OPS_DIR / f"batch_{i}_manifest.json"
        if mp.exists():
            for d in json.loads(mp.read_text(encoding="utf-8")).get("documents", []):
                if d.get("source_pdf"):
                    known_names.add(Path(d["source_pdf"]).name)

    native_pdfs: list[Path] = []
    scanned_pdfs: list[Path] = []
    for p in sorted(list(INBOX_DIR.glob("*.pdf")) + list(INBOX_DIR.glob("*.PDF"))):
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
        if sha in known_hashes or p.name in known_names:
            continue
        try:
            doc = pymupdf.open(str(p))
            sample_txt = "\n".join(doc[i].get_text("text").strip() for i in range(min(5, len(doc))))
            doc.close()
            total_len = len(sample_txt)
            zh_len = sum(1 for c in sample_txt if "\u4e00" <= c <= "\u9fff")
            pua_len = sum(1 for c in sample_txt if ("\ue000" <= c <= "\uf8ff") or c == "\ufffd")
            is_english_std = "EN" in p.name or "Performance" in p.name
            if total_len >= 150 and (pua_len / max(1, total_len) <= 0.005) and (is_english_std or zh_len / max(1, total_len) >= 0.12):
                native_pdfs.append(p)
            else:
                scanned_pdfs.append(p)
        except Exception as exc:
            print(f"[SKIP BROKEN] {p.name}: {exc}")

    return native_pdfs, scanned_pdfs


def build_swift_vision_ocr_binary() -> Path:
    """编译一个极轻量级 macOS Apple Silicon 原生 Vision OCR CLI 工具 (0 外部依赖，Neural Engine 加速)。"""
    bin_path = PROJECT_ROOT / "engine" / "_vision_ocr_bin"
    if bin_path.exists():
        return bin_path

    swift_code = r"""
import Foundation
import Vision
import AppKit

let args = CommandLine.arguments
guard args.count >= 2 else {
    fputs("Usage: _vision_ocr_bin <img1.png> [img2.png ...]\n", stderr)
    exit(1)
}

for imgPath in args.dropFirst() {
    guard let nsImg = NSImage(contentsOfFile: imgPath),
          let cgImg = nsImg.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
        print("<<<PAGE_START>>>\(imgPath)")
        print("<<<PAGE_END>>>")
        continue
    }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.recognitionLanguages = ["zh-Hans", "en-US"]
    req.usesLanguageCorrection = true
    let handler = VNImageRequestHandler(cgImage: cgImg, options: [:])
    var lines: [(Double, Double, String)] = []
    do {
        try handler.perform([req])
        if let obs = req.results {
            for o in obs {
                if let top = o.topCandidates(1).first {
                    // Vision origin is bottom-left; sort top-to-bottom (descending y)
                    let box = o.boundingBox
                    lines.append((Double(box.origin.y), Double(box.origin.x), top.string))
                }
            }
        }
    } catch {}
    lines.sort { a, b in
        if abs(a.0 - b.0) > 0.012 { return a.0 > b.0 }
        return a.1 < b.1
    }
    print("<<<PAGE_START>>>\(imgPath)")
    for (_, _, s) in lines {
        print(s)
    }
    print("<<<PAGE_END>>>")
}
"""
    swift_src = PROJECT_ROOT / "engine" / "_vision_ocr.swift"
    swift_src.write_text(swift_code, encoding="utf-8")
    subprocess.run(["swiftc", "-O", str(swift_src), "-o", str(bin_path)], check=True)
    swift_src.unlink(missing_ok=True)
    return bin_path


def compile_single_scanned_pdf(pdf_path_str: str, ocr_bin_str: str) -> dict[str, Any]:
    """Tier 2: 将纯图片/扫描版 PDF 渲染为 200 DPI PNG，调用 Apple Vision Neural Engine OCR 并结构化切分。"""
    pdf_path = Path(pdf_path_str)
    ident = parse_std_identity(pdf_path.name)
    out_dir = REG_ROOT / ident["agency"] / ident["dir_name"]
    out_dir.mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open(str(pdf_path))
    n_pages = len(doc)
    page_texts: list[str] = []

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_p = Path(tmp_dir)
        img_paths: list[str] = []
        for i in range(n_pages):
            pix = doc[i].get_pixmap(dpi=180)
            out_png = tmp_p / f"p_{i:04d}.png"
            pix.save(str(out_png))
            img_paths.append(str(out_png))
        doc.close()

        # 分批送入 Swift Vision CLI（每批 12 页）
        for start in range(0, len(img_paths), 12):
            batch = img_paths[start : start + 12]
            proc = subprocess.run([ocr_bin_str] + batch, capture_output=True, text=True, check=True)
            blocks = proc.stdout.split("<<<PAGE_START>>>")
            for blk in blocks[1:]:
                content = blk.split("\n", 1)[1] if "\n" in blk else ""
                content = content.split("<<<PAGE_END>>>")[0].strip()
                if content:
                    page_texts.append(content)

    full_md = fix_text_artifacts("\n\n".join(page_texts))
    title_cn, pub_date, eff_date = extract_title_and_dates("\n".join(page_texts[:3]), ident["standard_code"])
    clauses = segment_into_clauses(full_md, ident["standard_code"])
    citations = extract_citations(full_md, ident["family_code"])

    md_path = out_dir / f"{ident['dir_name']}.md"
    clauses_path = out_dir / "clauses.json"
    md_path.write_text(f"# {ident['standard_code']} {title_cn}\n\n" + full_md + "\n", encoding="utf-8")
    clauses_path.write_text(json.dumps(clauses, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "source_pdf": str(pdf_path),
        "standard_code": ident["standard_code"],
        "family_code": ident["family_code"],
        "agency": ident["agency"],
        "edition": ident["edition"],
        "title_cn": title_cn,
        "publish_date": pub_date,
        "effective_date": eff_date,
        "pages_count": n_pages,
        "clauses_count": len(clauses),
        "tables_count": 0,
        "formulas_count": 0,
        "normative_citations": citations,
        "document_md": str(md_path),
        "clauses_json": str(clauses_path),
    }


def main() -> None:
    run_tier1 = "--tier1" in sys.argv or ("--tier2" not in sys.argv)
    run_tier2 = "--tier2" in sys.argv or ("--tier1" not in sys.argv)
    native_pdfs, scanned_pdfs = get_new_pdfs_split()
    print(f"📦 增量检测完成：新增原生矢量 PDF = {len(native_pdfs)} 份 | 新增纯图片/扫描版 PDF = {len(scanned_pdfs)} 份", flush=True)

    if run_tier1 and native_pdfs:
        t0 = time.perf_counter()
        docs: list[dict[str, Any]] = []
        workers = min(8, os.cpu_count() or 4)
        print(f"🚀 [Tier 1] 启动 {workers} 核并行编译 {len(native_pdfs)} 份原生矢量 PDF...", flush=True)
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(compile_single_native_pdf, str(p)): p for p in native_pdfs}
            done = 0
            for f in as_completed(futs):
                p = futs[f]
                done += 1
                try:
                    res = f.result()
                    docs.append(res)
                    if done % 15 == 0 or done == len(native_pdfs):
                        print(f"   ✅ Tier 1 进度: {done}/{len(native_pdfs)} | 最新: {res['standard_code']} ({res['clauses_count']}条, {res['tables_count']}表)", flush=True)
                except Exception as exc:
                    print(f"   ❌ Tier 1 失败: {p.name} -> {exc}", flush=True)

        docs.sort(key=lambda d: d["standard_code"])
        m5 = {
            "batch_id": "batch_5_native",
            "parser_engine": "PyMuPDF BBox Exclusion + pdfplumber 2D HTML Table + Tree-Successor State Machine",
            "total_source_pdfs": len(docs),
            "total_clauses": sum(d["clauses_count"] for d in docs),
            "total_2d_tables": sum(d["tables_count"] for d in docs),
            "elapsed_sec": round(time.perf_counter() - t0, 1),
            "documents": docs,
        }
        out5 = OPS_DIR / "batch_5_native_manifest.json"
        out5.write_text(json.dumps(m5, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"🎉 [Tier 1 完成] {len(docs)} 份原生标准编译完成，共 {m5['total_clauses']} 条条款、{m5['total_2d_tables']} 张 2D 表，耗时 {m5['elapsed_sec']}s -> {out5}", flush=True)

    if run_tier2 and scanned_pdfs:
        t0 = time.perf_counter()
        print(f"🔨 [Tier 2] 正在编译 macOS Apple Silicon Vision OCR 引擎...", flush=True)
        ocr_bin = build_swift_vision_ocr_binary()
        docs2: list[dict[str, Any]] = []
        workers2 = min(4, os.cpu_count() or 4)
        print(f"🚀 [Tier 2] 启动 {workers2} 路 Neural Engine 并行 OCR 编译 {len(scanned_pdfs)} 份扫描版 PDF...", flush=True)
        with ProcessPoolExecutor(max_workers=workers2) as ex:
            futs2 = {ex.submit(compile_single_scanned_pdf, str(p), str(ocr_bin)): p for p in scanned_pdfs}
            done2 = 0
            for f in as_completed(futs2):
                p = futs2[f]
                done2 += 1
                try:
                    res = f.result()
                    docs2.append(res)
                    print(f"   ✅ Tier 2 进度: {done2}/{len(scanned_pdfs)} | {res['standard_code']} ({res['pages_count']}页, {res['clauses_count']}条)", flush=True)
                except Exception as exc:
                    print(f"   ❌ Tier 2 失败: {p.name} -> {exc}", flush=True)

        docs2.sort(key=lambda d: d["standard_code"])
        m6 = {
            "batch_id": "batch_6_ocr",
            "parser_engine": "macOS Apple Silicon Vision Framework (VNRecognizeTextRequest Accurate) + Tree-Successor State Machine",
            "total_source_pdfs": len(docs2),
            "total_clauses": sum(d["clauses_count"] for d in docs2),
            "total_2d_tables": 0,
            "elapsed_sec": round(time.perf_counter() - t0, 1),
            "documents": docs2,
        }
        out6 = OPS_DIR / "batch_6_ocr_manifest.json"
        out6.write_text(json.dumps(m6, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"🎉 [Tier 2 完成] {len(docs2)} 份扫描版标准 OCR 编译完成，共 {m6['total_clauses']} 条条款，耗时 {m6['elapsed_sec']}s -> {out6}", flush=True)


if __name__ == "__main__":
    main()
