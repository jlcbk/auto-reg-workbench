#!/usr/bin/env python3
"""
全库标准 V2 彻底重构引擎 (Full-Library Standards Rebuild Engine V2)

按最新固化 SOP (docs/PDF_TO_MD_DEFECT_LEDGER_AND_SOP.md, D01~D12) 对全库 Batch 1 ~ Batch 6
共 161 份标准执行彻底统一重构：
1. 全部 161 份标准统一走 OXR-1.0 动态分片视觉解析 (<=7.5MB/片 + 极端单页 200DPI 压缩 + 单片断点续传)，
   已命中 _oxr_cache 的 64 份毫秒复用，其余 97 份 (3,351 页) 严格单并发顺序重解析；极端失败自动降级 MinerU 兜底；
2. 每份产出立刻执行全套 V2 精修：云图与内联 base64 本地化 -> 去水印/去目次 -> D12 块公式去嵌套/修奇偶 ->
   HTML 表格公式工程化 -> <sub>/<sup> 角标与 a~z 表脚注/数字页底脚注还原 -> 表底长注释外提整行展示与去重 ->
   1~4 级与附录子节标题规范化 -> clauses.json 重新精准切分；
3. 原位无损更新各 batch manifest（保留 Batch 1~4 原有英文名/替代关系/中英对齐等扩展字段），
   每完成 1 份即实时写入断点账本 (rebuild_v2_checkpoint.json)，支持任意时刻中断续跑；
4. 全量完成后自动执行 ingest_and_audit_regulations.py 重建 homologation.db 并输出全库质检汇总。
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from compile_inbox_incremental import OPS_DIR, extract_citations, extract_title_and_dates
from oxr_client import localize_oxr_images, parse_pdf_with_oxr
from postprocess_ocr_markdown import (
    normalize_heading_hierarchy,
    normalize_inline_latex_and_tables,
    strip_toc_and_watermarks,
)
from upgrade_tier2_to_oxr import clean_oxr_markdown, segment_oxr_markdown

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CHECKPOINT_PATH = OPS_DIR / "rebuild_v2_checkpoint.json"
SUMMARY_PATH = OPS_DIR / "rebuild_v2_summary.json"

MANIFEST_ORDER = [
    "batch_1_manifest.json",
    "batch_2_manifest.json",
    "batch_3_manifest.json",
    "batch_4_manifest.json",
    "batch_5_native_manifest.json",
    "batch_6_ocr_manifest.json",
]


def load_checkpoint() -> dict[str, Any]:
    if CHECKPOINT_PATH.exists():
        try:
            return json.loads(CHECKPOINT_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"completed": {}, "failed": {}}


def save_checkpoint(cp: dict[str, Any]) -> None:
    CHECKPOINT_PATH.write_text(json.dumps(cp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def rebuild_one_doc(doc_meta: dict[str, Any], batch_name: str) -> dict[str, Any]:
    pdf_path = Path(doc_meta["source_pdf"])
    md_path = Path(doc_meta["document_md"])
    clauses_path = Path(doc_meta["clauses_json"])
    std_code = doc_meta.get("standard_code") or md_path.stem
    family_code = doc_meta.get("family_code") or doc_meta.get("std_family", "").replace("_", " ") or std_code.split("-")[0]

    md_path.parent.mkdir(parents=True, exist_ok=True)
    clauses_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. OXR-1.0 动态分片解析（自动命中 _oxr_cache 与 chunks 断点）
    oxr_res = None
    last_err = None
    parser_engine = "OXR-1.0-v2"
    for attempt in range(2):
        try:
            oxr_res = parse_pdf_with_oxr(pdf_path, chunk_size=10, use_cache=True, max_chunk_mb=7.5)
            break
        except Exception as exc:
            last_err = exc
            time.sleep(4 * (attempt + 1))

    if oxr_res:
        raw_md = Path(oxr_res["full_md_path"]).read_text(encoding="utf-8")
        total_pages = oxr_res["total_pages"]
        from_cache = oxr_res.get("from_cache", False)
    else:
        # 极端兜底：MinerU Cloud v4
        from mineru_client import parse_pdfs_with_mineru
        import pymupdf

        print(f"  ⚠️ [Fallback] OXR 失败，切换 MinerU 兜底: {pdf_path.name} ({last_err})", flush=True)
        m_res = parse_pdfs_with_mineru([pdf_path])
        entry = m_res.get(pdf_path.name)
        if not entry or not Path(entry["full_md_path"]).exists():
            raise RuntimeError(f"OXR 与 MinerU 双引擎均失败 ({pdf_path.name}): {last_err}")
        raw_md = Path(entry["full_md_path"]).read_text(encoding="utf-8")
        with pymupdf.open(str(pdf_path)) as _d:
            total_pages = len(_d)
        parser_engine = "MinerU-v4-Fallback"
        from_cache = False

    # 2. 全套 V2 清洗、插图本地化与格式精修 (D01~D12)
    clean_md = clean_oxr_markdown(raw_md)
    clean_md, img_ok, img_fail = localize_oxr_images(clean_md, md_path.parent / "assets", rel_prefix="assets")

    title_cn = doc_meta.get("title_cn", "")
    if not title_cn or "使用方" in title_cn:
        title_cn, pub_d, eff_d = extract_title_and_dates(clean_md[:3500], std_code)
        if title_cn:
            doc_meta["title_cn"] = title_cn
        if pub_d and not doc_meta.get("publish_date"):
            doc_meta["publish_date"] = pub_d
        if eff_d and not doc_meta.get("effective_date"):
            doc_meta["effective_date"] = eff_d

    clean_md = strip_toc_and_watermarks(clean_md)
    clean_md = normalize_inline_latex_and_tables(clean_md)
    clean_md = normalize_heading_hierarchy(clean_md, std_code, title_cn)

    header = "" if clean_md.lstrip().startswith("# ") else f"# {std_code} {title_cn}\n\n"
    final_md = header + clean_md + "\n"
    md_path.write_text(final_md, encoding="utf-8")

    # 3. 重新精准切分 clauses.json
    clauses = segment_oxr_markdown(final_md, std_code)
    clauses_path.write_text(json.dumps(clauses, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 4. 原位更新元数据（保留所有原有扩展字段）
    updated = dict(doc_meta)
    updated["pages_count"] = total_pages
    updated["clauses_count"] = len(clauses)
    updated["tables_count"] = final_md.count("<table")
    updated["formulas_count"] = len(re.findall(r"\$\$[\s\S]*?\$\$|\$[^$\n]{3,}\$", final_md))
    updated["localized_images_count"] = img_ok
    updated["failed_images_count"] = img_fail
    updated["parser_engine"] = parser_engine
    if "normative_citations" in updated or batch_name in ("batch_5_native_manifest.json", "batch_6_ocr_manifest.json"):
        updated["normative_citations"] = extract_citations(final_md, family_code)

    return {
        "updated_meta": updated,
        "from_cache": from_cache,
        "pages": total_pages,
        "clauses": len(clauses),
        "tables": updated["tables_count"],
        "imgs_ok": img_ok,
        "engine": parser_engine,
    }


def main() -> None:
    t_all = time.perf_counter()
    cp = load_checkpoint()
    completed_map: dict[str, Any] = cp.setdefault("completed", {})
    failed_map: dict[str, Any] = cp.setdefault("failed", {})

    # 统计总任务数
    manifests_data: list[tuple[Path, str, dict[str, Any]]] = []
    total_docs = 0
    for mname in MANIFEST_ORDER:
        mp = OPS_DIR / mname
        if not mp.exists():
            continue
        data = json.loads(mp.read_text(encoding="utf-8"))
        manifests_data.append((mp, mname, data))
        total_docs += len(data.get("documents", []))

    print(f"🚀 启动全库标准 V2 彻底重构引擎：共 {len(manifests_data)} 个批次，总计 {total_docs} 份标准！", flush=True)

    done_cnt = 0
    fresh_oxr_cnt = 0
    cached_cnt = 0
    fail_cnt = 0

    for mp, mname, data in manifests_data:
        docs = data.get("documents", [])
        changed = False
        print(f"\n========== 批次 {mname} ({len(docs)} 份) ==========", flush=True)
        for i, d in enumerate(docs):
            done_cnt += 1
            code = d.get("standard_code") or Path(d.get("document_md", "")).stem
            key = f"{mname}::{code}"

            if key in completed_map:
                cached_cnt += 1
                print(f"[{done_cnt:3d}/{total_docs}] [断点跳过] {code}", flush=True)
                continue

            t0 = time.perf_counter()
            try:
                res = rebuild_one_doc(d, mname)
                docs[i] = res["updated_meta"]
                changed = True
                elapsed = round(time.perf_counter() - t0, 1)
                if res["from_cache"]:
                    cached_cnt += 1
                    tag = "缓存精修"
                else:
                    fresh_oxr_cnt += 1
                    tag = "全新OXR"
                print(
                    f"[{done_cnt:3d}/{total_docs}] ✅ [{tag} {elapsed:5.1f}s] {code:24s} | "
                    f"{res['pages']:3d}页 | {res['clauses']:4d}条 | {res['tables']:2d}表 | {res['imgs_ok']:2d}图",
                    flush=True,
                )
                completed_map[key] = {
                    "standard_code": code,
                    "engine": res["engine"],
                    "pages": res["pages"],
                    "clauses": res["clauses"],
                    "tables": res["tables"],
                    "elapsed_sec": elapsed,
                }
                failed_map.pop(key, None)
                save_checkpoint(cp)
                # 每完成 1 份即写回 manifest，防止中断丢状态
                data["documents"] = docs
                if "total_clauses" in data:
                    data["total_clauses"] = sum(x.get("clauses_count", 0) for x in docs)
                if "total_2d_tables" in data:
                    data["total_2d_tables"] = sum(x.get("tables_count", 0) for x in docs)
                mp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            except Exception as exc:
                fail_cnt += 1
                print(f"[{done_cnt:3d}/{total_docs}] ❌ 失败 {code}: {exc}", flush=True)
                failed_map[key] = {"standard_code": code, "error": str(exc)}
                save_checkpoint(cp)

    # 全量完成后：统一再跑一次全库后处理（覆盖 GB 7258 等独立文件）+ 重建 SQLite 数据库
    print("\n🔄 全部批次处理完毕，正在执行全库最终精修与 homologation.db 重建入库...", flush=True)
    py = sys.executable
    subprocess.run([py, str(PROJECT_ROOT / "engine" / "postprocess_ocr_markdown.py"), "--all"], check=False)
    subprocess.run([py, str(PROJECT_ROOT / "engine" / "ingest_and_audit_regulations.py")], check=False)

    summary = {
        "total_docs": total_docs,
        "completed_docs": len(completed_map),
        "fresh_oxr_rebuilt": fresh_oxr_cnt,
        "cache_refreshed": cached_cnt,
        "failed_docs": fail_cnt,
        "failed_details": failed_map,
        "total_elapsed_sec": round(time.perf_counter() - t_all, 1),
    }
    SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n🎉 全库 V2 彻底重构完成！汇总: {json.dumps(summary, ensure_ascii=False)}", flush=True)


if __name__ == "__main__":
    main()
