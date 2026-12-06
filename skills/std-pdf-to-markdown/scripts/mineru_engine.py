#!/usr/bin/env python3
"""
独立 MinerU Cloud v4 客户端 (Optional Offline Diagram Extractor & Fallback)

仅在设置环境变量 MINERU_API_TOKEN 并启用 --with-mineru 时调用，用于：
1. 为曲线/标志牌密集型标准批量离线裁剪高清工程图至 assets/mineru_diagrams/ + index.json；
2. OXR 动态分片极端失败时的兜底解析引擎。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path
from typing import Any

MINERU_API_BASE = "https://mineru.net/api/v4"


def get_mineru_token() -> str:
    return os.environ.get("MINERU_API_TOKEN", "").strip()


def _curl_json(method: str, url: str, token: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    cmd = ["curl", "-sS", "-m", "60", "-X", method, url, "-H", f"Authorization: Bearer {token}", "-H", "Content-Type: application/json"]
    if payload is not None:
        cmd += ["-d", json.dumps(payload, ensure_ascii=False)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"MinerU curl error ({res.returncode}): {res.stderr.strip()}")
    return json.loads(res.stdout)


def extract_mineru_diagrams(pdf_path: Path, out_assets_dir: Path, cache_dir: Path) -> dict[str, Any]:
    """调用 MinerU Cloud v4 解析单份 PDF，并将高清工程切图归档至 out_assets_dir/mineru_diagrams/。"""
    token = get_mineru_token()
    if not token:
        raise RuntimeError("未设置环境变量 MINERU_API_TOKEN，无法调用 MinerU Cloud v4。")

    work_dir = cache_dir / f"mineru_{pdf_path.stem}"
    work_dir.mkdir(parents=True, exist_ok=True)
    full_md = work_dir / "full.md"

    if not full_md.exists():
        req = _curl_json(
            "POST",
            f"{MINERU_API_BASE}/file-urls/batch",
            token,
            {"enable_formula": True, "enable_table": True, "language": "ch", "files": [{"name": pdf_path.name, "is_ocr": True}]},
        )
        if req.get("code") != 0:
            raise RuntimeError(f"MinerU 申请上传链接失败: {req}")
        batch_id = req["data"]["batch_id"]
        upload_url = req["data"]["file_urls"][0]

        up = subprocess.run(["curl", "-sS", "-m", "180", "-X", "PUT", "-T", str(pdf_path), upload_url], capture_output=True, text=True)
        if up.returncode != 0:
            raise RuntimeError(f"MinerU 上传 PDF 失败: {up.stderr.strip()}")

        zip_url = None
        for _ in range(120):
            time.sleep(3)
            st = _curl_json("GET", f"{MINERU_API_BASE}/extract-results/batch/{batch_id}", token)
            items = st.get("data", {}).get("extract_result", [])
            if items and items[0].get("state") == "done":
                zip_url = items[0].get("full_zip_url")
                break
            if items and items[0].get("state") == "failed":
                raise RuntimeError(f"MinerU 解析失败: {items[0]}")
        if not zip_url:
            raise RuntimeError("MinerU 等待解析超时")

        zip_path = work_dir / "result.zip"
        subprocess.run(["curl", "-fsSL", "-m", "180", "-o", str(zip_path), zip_url], check=True)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(work_dir)
        zip_path.unlink(missing_ok=True)

    img_src = work_dir / "images"
    dest_dir = out_assets_dir / "mineru_diagrams"
    copied = 0
    files_meta: list[dict[str, str]] = []
    if img_src.exists():
        dest_dir.mkdir(parents=True, exist_ok=True)
        captions: dict[str, str] = {}
        if full_md.exists():
            md_txt = full_md.read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r"!\[\]\(images/([^\)]+)\)\s*\n+([^\n]{1,100})", md_txt):
                captions[m.group(1)] = m.group(2).strip()
        for img in sorted(img_src.iterdir()):
            if img.suffix.lower() in (".jpg", ".jpeg", ".png"):
                shutil.copy2(img, dest_dir / img.name)
                files_meta.append({"filename": img.name, "rel_path": f"assets/mineru_diagrams/{img.name}", "caption_hint": captions.get(img.name, "")})
                copied += 1
        (dest_dir / "index.json").write_text(json.dumps({"diagrams_count": copied, "files": files_meta}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {"full_md_path": str(full_md), "diagrams_count": copied, "diagrams_dir": str(dest_dir)}
