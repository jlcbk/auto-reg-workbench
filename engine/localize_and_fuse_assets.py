#!/usr/bin/env python3
"""
双引擎资产融合与云端插图本地化引擎 (Dual-Engine Asset Fusion & OXR Image Localizer)

功能：
1. 【OXR 临时云图全量本地化】：扫描 knowledge_base/regulations/ 下全部 Markdown，
   将 https://free-oxr.somark.{cn,ai}/api/v1/files/... 临时链接批量下载到对应标准目录的 assets/ 下，
   并改写为本地相对路径 assets/<filename>，彻底杜绝远端链接过期裂图；
2. 【MinerU 离线工程图库融合】：将 knowledge_base/_mineru_cache/ 中已提取的高清工程切图
   (images/*.jpg，如附着系数曲线、危险品标志牌、气路原理图) 同步归档至对应标准的
   assets/mineru_diagrams/ 并生成索引 index.json，实现「OXR 权威文本/表格 + MinerU 离线图库」双引擎融合。
"""

from __future__ import annotations

import json
import re
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from compile_inbox_incremental import OPS_DIR, REG_ROOT, parse_std_identity
from oxr_client import localize_oxr_images

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MINERU_CACHE_DIR = PROJECT_ROOT / "knowledge_base" / "_mineru_cache"


def localize_all_oxr_markdown_images(max_workers: int = 4) -> dict[str, Any]:
    """扫描全库 Markdown，将所有 OXR 云端图片链接下载到本地 assets/ 目录。"""
    md_files = sorted(REG_ROOT.rglob("*.md"))
    targets = []
    for p in md_files:
        txt = p.read_text(encoding="utf-8", errors="ignore")
        if "free-oxr.somark." in txt or "data:image/" in txt:
            targets.append(p)

    print(f"[AssetFusion] 扫描到 {len(targets)}/{len(md_files)} 份标准包含 OXR 云端图片链接，开始本地化...", flush=True)

    total_ok = 0
    total_fail = 0
    updated_docs = 0

    def _work(md_path: Path) -> tuple[str, int, int]:
        txt = md_path.read_text(encoding="utf-8")
        new_txt, ok, fail = localize_oxr_images(txt, md_path.parent / "assets", rel_prefix="assets")
        if new_txt != txt:
            md_path.write_text(new_txt, encoding="utf-8")
        return md_path.name, ok, fail

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = {pool.submit(_work, p): p for p in targets}
        for fut in as_completed(futs):
            name, ok, fail = fut.result()
            total_ok += ok
            total_fail += fail
            if ok > 0:
                updated_docs += 1
            if fail > 0:
                print(f"  ⚠️ {name}: 成功 {ok} 张, 失败 {fail} 张", flush=True)

    print(
        f"[AssetFusion] ✅ OXR 云图本地化完成：更新 {updated_docs} 份标准，成功持久化 {total_ok} 张图片，失败 {total_fail} 张。",
        flush=True,
    )
    return {
        "scanned_docs": len(md_files),
        "docs_with_remote_imgs": len(targets),
        "updated_docs": updated_docs,
        "images_localized": total_ok,
        "images_failed": total_fail,
    }


def fuse_mineru_diagram_assets() -> dict[str, Any]:
    """将 _mineru_cache 下各标准提取的高清工程切图融合归档至对应标准目录的 assets/mineru_diagrams/。"""
    if not MINERU_CACHE_DIR.exists():
        return {"fused_standards": 0, "total_diagrams": 0}

    fused_standards = 0
    total_diagrams = 0
    details: list[dict[str, Any]] = []

    for sub in sorted(MINERU_CACHE_DIR.iterdir()):
        if not sub.is_dir():
            continue
        img_dir = sub / "images"
        if not img_dir.exists():
            continue
        jpgs = sorted([p for p in img_dir.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png")])
        if not jpgs:
            continue

        # 映射缓存目录名到标准目录（如 GB_12676-2014_full -> CN/GB/GB_12676_2014）
        ident = parse_std_identity(sub.name + ".pdf")
        std_dir = REG_ROOT / ident["agency"] / ident["dir_name"]
        if not std_dir.exists():
            continue

        dest_dir = std_dir / "assets" / "mineru_diagrams"
        dest_dir.mkdir(parents=True, exist_ok=True)
        copied = 0
        for img in jpgs:
            dst = dest_dir / img.name
            if not dst.exists():
                shutil.copy2(img, dst)
            copied += 1

        # 从 MinerU full.md 中提取图注索引（若有）
        captions: dict[str, str] = {}
        full_md = sub / "full.md"
        if full_md.exists():
            md_txt = full_md.read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r"!\[\]\(images/([^\)]+)\)\s*\n+([^\n]{1,100})", md_txt):
                captions[m.group(1)] = m.group(2).strip()

        index_payload = {
            "standard_code": ident["standard_code"],
            "source_engine": "MinerU-Cloud-v4",
            "diagrams_count": copied,
            "files": [
                {
                    "filename": img.name,
                    "rel_path": f"assets/mineru_diagrams/{img.name}",
                    "caption_hint": captions.get(img.name, ""),
                }
                for img in jpgs
            ],
        }
        (dest_dir / "index.json").write_text(
            json.dumps(index_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        fused_standards += 1
        total_diagrams += copied
        details.append(
            {
                "standard_code": ident["standard_code"],
                "dir": str(dest_dir),
                "diagrams": copied,
            }
        )
        print(f"  🖼️ 已融合 MinerU 离线图库 -> {ident['standard_code']}: {copied} 张工程切图", flush=True)

    return {
        "fused_standards": fused_standards,
        "total_diagrams": total_diagrams,
        "details": details,
    }


def main() -> None:
    res_oxr = localize_all_oxr_markdown_images(max_workers=4)
    res_mineru = fuse_mineru_diagram_assets()
    report_path = OPS_DIR / "dual_engine_asset_fusion_report.json"
    report_path.write_text(
        json.dumps({"oxr_image_localization": res_oxr, "mineru_diagram_fusion": res_mineru}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"📄 融合报告已写入: {report_path}")


if __name__ == "__main__":
    main()
