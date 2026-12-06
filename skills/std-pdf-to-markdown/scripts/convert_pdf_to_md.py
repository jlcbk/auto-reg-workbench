#!/usr/bin/env python3
"""
标准 PDF → 出版级 Markdown 一体化 CLI 入口 (WorkBuddy Standalone Skill)

用法：
  python convert_pdf_to_md.py --input /path/to/standard.pdf --output /path/to/out_dir
  python convert_pdf_to_md.py --input /path/to/pdf_folder  --output /path/to/out_dir --with-mineru
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

# 确保同目录脚本可直接导入
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from mineru_engine import extract_mineru_diagrams, get_mineru_token
from oxr_engine import localize_images_and_base64, parse_pdf_with_oxr
from postprocess_md import postprocess_markdown
from probe_quality import probe_markdown_file


def convert_single_pdf(
    pdf_path: Path,
    out_root: Path,
    chunk_size: int = 10,
    max_chunk_mb: float = 7.5,
    with_mineru: bool = False,
    use_cache: bool = True,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    doc_dir = out_root / pdf_path.stem
    assets_dir = doc_dir / "assets"
    cache_dir = doc_dir / "_cache"
    doc_dir.mkdir(parents=True, exist_ok=True)

    engine_used = "OXR-1.0-v2"
    try:
        oxr_res = parse_pdf_with_oxr(
            pdf_path=pdf_path,
            cache_dir=cache_dir,
            chunk_size=chunk_size,
            max_chunk_mb=max_chunk_mb,
            use_cache=use_cache,
        )
        raw_md = Path(oxr_res["full_md_path"]).read_text(encoding="utf-8")
        total_pages = oxr_res["total_pages"]
    except Exception as exc:
        if get_mineru_token():
            print(f"⚠️ OXR 解析失败，自动降级 MinerU Cloud v4 兜底: {pdf_path.name} ({exc})", flush=True)
            m_res = extract_mineru_diagrams(pdf_path, assets_dir, cache_dir)
            raw_md = Path(m_res["full_md_path"]).read_text(encoding="utf-8")
            total_pages = 0
            engine_used = "MinerU-v4-Fallback"
        else:
            raise

    # 插图全量本地化（含云端 PNG 与 HTML 表格内联 base64 解包）
    md_local, img_ok, img_fail = localize_images_and_base64(raw_md, assets_dir, rel_prefix="assets")

    # 独立 V2 格式精修（D01~D12）
    final_md = postprocess_markdown(md_local, fallback_title=pdf_path.stem)
    out_md_path = doc_dir / f"{pdf_path.stem}.md"
    out_md_path.write_text(final_md, encoding="utf-8")

    # 可选：MinerU 离线高清工程图库融合
    mineru_diagrams = 0
    if with_mineru:
        if get_mineru_token():
            m_info = extract_mineru_diagrams(pdf_path, assets_dir, cache_dir)
            mineru_diagrams = m_info["diagrams_count"]
        else:
            print("ℹ️ 已跳过 MinerU 离线图库（未设置 MINERU_API_TOKEN 环境变量）", flush=True)

    # P2 自动质量体检
    probe = probe_markdown_file(out_md_path)
    elapsed = round(time.perf_counter() - t0, 1)
    status = "PASS" if probe["passed"] else "WARN"
    print(
        f"✅ [{status} {elapsed:5.1f}s] {pdf_path.name} -> {out_md_path} | "
        f"engine={engine_used}, pages={total_pages}, tables={probe['tables']}, imgs={img_ok}, mineru_diagrams={mineru_diagrams}",
        flush=True,
    )
    if not probe["passed"]:
        print(
            f"   ⚠️ P2 告警明细: A图文漏图={len(probe['A_image_missing'])}, "
            f"B异常空表={len(probe['B_huge_empty_tables'])}, C漏表={probe['C_missing_tables']}, D公式={probe['D_formula_issues']}",
            flush=True,
        )

    return {
        "source_pdf": str(pdf_path),
        "output_md": str(out_md_path),
        "engine": engine_used,
        "pages": total_pages,
        "tables": probe["tables"],
        "localized_images": img_ok,
        "failed_images": img_fail,
        "mineru_diagrams": mineru_diagrams,
        "elapsed_sec": elapsed,
        "p2_probe": probe,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="标准 PDF → 出版级 Markdown 双引擎转化 CLI")
    parser.add_argument("--input", required=True, help="单个 PDF 文件路径，或包含多个 PDF 的目录")
    parser.add_argument("--output", required=True, help="Markdown 与本地图片资源输出目录")
    parser.add_argument("--chunk-size", type=int, default=10, help="OXR 单片最大页数（默认 10）")
    parser.add_argument("--chunk-mb", type=float, default=7.5, help="OXR 单片最大体积 MB（默认 7.5）")
    parser.add_argument("--with-mineru", action="store_true", help="同步提取 MinerU 离线高清工程图库（需 MINERU_API_TOKEN）")
    parser.add_argument("--no-cache", action="store_true", help="忽略本地分片缓存强制重跑")
    args = parser.parse_args()

    in_path = Path(args.input).expanduser().resolve()
    out_root = Path(args.output).expanduser().resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    pdfs = [in_path] if in_path.is_file() else sorted(in_path.glob("*.pdf"))
    if not pdfs:
        print(f"❌ 未找到任何 PDF 文件: {in_path}", file=sys.stderr)
        sys.exit(1)

    cp_path = out_root / "_batch_checkpoint.json"
    cp = json.loads(cp_path.read_text(encoding="utf-8")) if cp_path.exists() else {"completed": {}}

    results = []
    for idx, pdf_p in enumerate(pdfs, 1):
        if len(pdfs) > 1 and not args.no_cache and pdf_p.name in cp["completed"]:
            print(f"[{idx}/{len(pdfs)}] [断点跳过] {pdf_p.name}", flush=True)
            results.append(cp["completed"][pdf_p.name])
            continue
        print(f"\n[{idx}/{len(pdfs)}] 开始处理: {pdf_p.name}", flush=True)
        res = convert_single_pdf(
            pdf_path=pdf_p,
            out_root=out_root,
            chunk_size=args.chunk_size,
            max_chunk_mb=args.chunk_mb,
            with_mineru=args.with_mineru,
            use_cache=not args.no_cache,
        )
        cp["completed"][pdf_p.name] = res
        cp_path.write_text(json.dumps(cp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        results.append(res)

    summary_p = out_root / "conversion_summary.json"
    summary_p.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n🎉 全部处理完成 ({len(results)} 份)！汇总报告: {summary_p}", flush=True)


if __name__ == "__main__":
    main()
