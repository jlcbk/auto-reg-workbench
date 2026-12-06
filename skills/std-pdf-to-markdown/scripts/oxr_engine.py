#!/usr/bin/env python3
"""
独立 OXR-1.0 视觉文档解析引擎 (Standalone OXR-1.0 Engine)

零外部项目依赖，仅需 pymupdf 与系统 curl：
1. 动态按体积装箱分片 (<= 7.5 MB/片 且 <= 10 页/片)，极端超大单页自动 200 DPI JPEG 压缩；
2. 单片级磁盘断点续传缓存 (<cache_dir>/chunks/chunk_XXXX_YYYY.json)；
3. 内置 repetition_penalty=1.08 防公式点线死循环、三重/嵌套 $$ 错配防护与主备域名自动切换；
4. 内置 OXR 云端临时图片下载与 HTML 表格内联 base64 图片自动解包落地。
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import pymupdf

DEFAULT_OXR_API_BASE = "https://free-oxr.somark.cn/api/v1"
FALLBACK_OXR_API_BASE = "https://free-oxr.somark.ai/api/v1"


def get_oxr_config() -> tuple[str, str]:
    api_base = os.environ.get("OXR_API_BASE", "").strip() or DEFAULT_OXR_API_BASE
    api_key = os.environ.get("OXR_API_KEY", "").strip() or "dummy"
    return api_base.rstrip("/"), api_key


def clean_oxr_formulas(md_text: str) -> str:
    """清理 OXR 输出中因引导点线产生的 \\cdots、多余花括号以及三重/嵌套 $$ 错配。"""
    if not md_text:
        return ""

    def _strip_inner_dollar(m: re.Match) -> str:
        inner = m.group(1).strip()
        if inner.startswith("$") and inner.endswith("$") and not inner.startswith("$$"):
            inner = inner[1:-1].strip()
        inner = re.sub(
            r"(?:\\cdots|\\ldots|\\dots|\.|…|\s){1,}[（\(]\s*(?:\\mathrm\{|\\text\{)?([A-Za-z0-9\.\-]+)\}?[）\)]\s*$",
            r" \\tag{\1}",
            inner,
        )
        inner = re.sub(r"(?:\\cdots\s*){4,}.*$", "", inner)
        return f"$$\n{inner}\n$$"

    text = re.sub(r"\$\$\s*\n(.*?)\n\s*\$\$", _strip_inner_dollar, md_text, flags=re.DOTALL)
    text = re.sub(
        r"^\$(?!\$)([^$\n]+)\$\s*[…\.]{2,}\s*[（\(]\s*([A-Za-z0-9\.\-]+)\s*[）\)]\s*$",
        r"$$\n\1 \\tag{\2}\n$$",
        text,
        flags=re.MULTILINE,
    )
    text = re.sub(r"(?m)^\$\$\s*(\\tag\{[^}]+\})\s*\n\$\$\s*$", r"\1\n$$", text)
    text = re.sub(r"(?m)^\$\$\s*\n+\$\$\s*\n([^\n$][^$]*?)\n\$\$\s*\n+\$\$\s*$", r"$$\n\1\n$$", text)
    return text


def call_oxr_sync_api(
    pdf_path: Path,
    api_base: str | None = None,
    api_key: str | None = None,
    keep_header_footer: bool = False,
    repetition_penalty: float = 1.08,
    timeout_sec: int = 180,
) -> dict[str, Any]:
    cfg_base, cfg_key = get_oxr_config()
    base_url = (api_base or cfg_base).rstrip("/")
    key = api_key or cfg_key

    extra_payload = json.dumps({"repetition_penalty": repetition_penalty}, ensure_ascii=False)
    feature_cfg = json.dumps({"keep_header_footer": keep_header_footer}, ensure_ascii=False)

    endpoints = [f"{base_url}/parse/sync"]
    if base_url == DEFAULT_OXR_API_BASE:
        endpoints.append(f"{FALLBACK_OXR_API_BASE}/parse/sync")

    last_err = None
    for endpoint in endpoints:
        cmd = [
            "curl",
            "--http1.1",
            "-sS",
            "-m",
            str(timeout_sec),
            endpoint,
            "-F",
            f"file=@{pdf_path}",
            "-F",
            f"api_key={key}",
            "-F",
            "output_formats=markdown",
            "-F",
            "output_formats=json",
            "-F",
            f"feature_config={feature_cfg}",
            "-F",
            f"extra={extra_payload}",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            last_err = f"curl error ({res.returncode}): {res.stderr.strip()}"
            continue
        try:
            payload = json.loads(res.stdout)
        except json.JSONDecodeError:
            last_err = f"Invalid JSON from {endpoint}: {res.stdout[:240]}"
            continue

        if payload.get("code") == 0 and payload.get("data", {}).get("result"):
            outputs = payload["data"]["result"].get("outputs", {})
            if "markdown" in outputs:
                outputs["markdown"] = clean_oxr_formulas(outputs["markdown"])
            return payload["data"]
        if payload.get("code") == 1133:
            last_err = f"OXR API busy (1133): {payload}"
            time.sleep(4)
            continue
        last_err = f"OXR API error from {endpoint}: {payload}"

    raise RuntimeError(f"OXR 解析请求失败 ({pdf_path.name}): {last_err}")


def _save_pdf_range(doc: pymupdf.Document, start_p: int, end_p: int, out_path: Path) -> int:
    chunk_doc = pymupdf.open()
    chunk_doc.insert_pdf(doc, from_page=start_p, to_page=end_p)
    chunk_doc.save(str(out_path), garbage=4, deflate=True)
    chunk_doc.close()
    return out_path.stat().st_size


def _save_recompressed_single_page(doc: pymupdf.Document, page_idx: int, out_path: Path, dpi: int = 200) -> int:
    page = doc[page_idx]
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    jpg_bytes = pix.tobytes("jpeg", jpg_quality=85)
    img_pdf = pymupdf.open()
    rect = pymupdf.Rect(0, 0, page.rect.width, page.rect.height)
    new_p = img_pdf.new_page(width=rect.width, height=rect.height)
    new_p.insert_image(rect, stream=jpg_bytes)
    img_pdf.save(str(out_path), garbage=4, deflate=True)
    img_pdf.close()
    return out_path.stat().st_size


def _plan_dynamic_chunks(doc: pymupdf.Document, max_chunk_pages: int = 10, max_chunk_mb: float = 7.5) -> list[tuple[int, int]]:
    total_pages = len(doc)
    max_bytes = int(max_chunk_mb * 1024 * 1024)
    if total_pages == 0:
        return []

    src_size = Path(doc.name).stat().st_size if doc.name and Path(doc.name).exists() else 0
    if src_size > 0 and src_size <= max_bytes:
        return [(s, min(s + max_chunk_pages - 1, total_pages - 1)) for s in range(0, total_pages, max_chunk_pages)]

    page_sizes: list[int] = []
    with tempfile.NamedTemporaryFile(suffix="_probe.pdf", delete=False) as tmp:
        probe_path = Path(tmp.name)
    try:
        for i in range(total_pages):
            page_sizes.append(_save_pdf_range(doc, i, i, probe_path))
    finally:
        probe_path.unlink(missing_ok=True)

    chunks: list[tuple[int, int]] = []
    start = 0
    while start < total_pages:
        cur_bytes = page_sizes[start]
        end = start
        while end + 1 < total_pages and (end - start + 1) < max_chunk_pages:
            nxt_bytes = page_sizes[end + 1]
            if int((cur_bytes + nxt_bytes) * 1.10) > max_bytes:
                break
            cur_bytes += nxt_bytes
            end += 1
        chunks.append((start, end))
        start = end + 1
    return chunks


def parse_pdf_with_oxr(
    pdf_path: Path,
    cache_dir: Path,
    chunk_size: int = 10,
    max_chunk_mb: float = 7.5,
    use_cache: bool = True,
) -> dict[str, Any]:
    """按体积动态分片 + 单片断点续传解析整本 PDF。"""
    doc = pymupdf.open(str(pdf_path))
    total_pages = len(doc)
    pdf_sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()[:12]
    target_dir = cache_dir / f"{pdf_path.stem}_{pdf_sha}"
    chunks_dir = target_dir / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)

    full_md_path = target_dir / "full.md"
    full_json_path = target_dir / "content_blocks.json"

    if use_cache and full_md_path.exists() and full_json_path.exists():
        doc.close()
        return {
            "cache_dir": str(target_dir),
            "full_md_path": str(full_md_path),
            "full_json_path": str(full_json_path),
            "total_pages": total_pages,
            "from_cache": True,
        }

    chunk_ranges = _plan_dynamic_chunks(doc, max_chunk_pages=chunk_size, max_chunk_mb=max_chunk_mb)
    max_bytes = int(max_chunk_mb * 1024 * 1024)
    all_md_parts: list[str] = []
    all_pages_blocks: list[dict[str, Any]] = []
    t0 = time.perf_counter()

    for idx, (start_p, end_p) in enumerate(chunk_ranges, 1):
        chunk_cache = chunks_dir / f"chunk_{start_p + 1:04d}_{end_p + 1:04d}.json"
        if use_cache and chunk_cache.exists():
            cached = json.loads(chunk_cache.read_text(encoding="utf-8"))
            all_md_parts.append(cached.get("markdown", ""))
            all_pages_blocks.extend(cached.get("pages", []))
            print(f"[OXR] [断点命中 {idx}/{len(chunk_ranges)}] {pdf_path.name} 第 {start_p + 1}~{end_p + 1}/{total_pages} 页", flush=True)
            continue

        with tempfile.NamedTemporaryFile(suffix=f"_{start_p}_{end_p}.pdf", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            sz = _save_pdf_range(doc, start_p, end_p, tmp_path)
            if sz > max_bytes and start_p == end_p:
                sz = _save_recompressed_single_page(doc, start_p, tmp_path, dpi=200)
                print(f"[OXR] 单页超限已自动 200DPI 压降至 {sz / 1024 / 1024:.2f} MB: 第 {start_p + 1} 页", flush=True)

            print(
                f"[OXR] 正在解析 [{idx}/{len(chunk_ranges)}] {pdf_path.name} 第 {start_p + 1}~{end_p + 1}/{total_pages} 页 ({sz / 1024 / 1024:.2f} MB)...",
                flush=True,
            )

            data = None
            last_exc = None
            for attempt in range(4):
                try:
                    data = call_oxr_sync_api(tmp_path, timeout_sec=180)
                    break
                except Exception as exc:
                    last_exc = exc
                    wait_s = 4 * (attempt + 1)
                    print(f"[OXR] 分片第 {attempt + 1} 次失败，{wait_s}s 后重试: {exc}", flush=True)
                    time.sleep(wait_s)
            if data is None:
                raise RuntimeError(f"分片 {start_p + 1}~{end_p + 1} 重试 4 次仍失败: {last_exc}")

            outputs = data.get("result", {}).get("outputs", {})
            chunk_md = outputs.get("markdown", "")
            chunk_pages = []
            for offset, p_obj in enumerate(outputs.get("json", {}).get("pages", [])):
                p_obj["global_page_num_1based"] = start_p + offset + 1
                chunk_pages.append(p_obj)

            chunk_cache.write_text(
                json.dumps(
                    {
                        "start_page_1based": start_p + 1,
                        "end_page_1based": end_p + 1,
                        "chunk_bytes": sz,
                        "markdown": chunk_md,
                        "pages": chunk_pages,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            all_md_parts.append(chunk_md)
            all_pages_blocks.extend(chunk_pages)
        finally:
            tmp_path.unlink(missing_ok=True)

    doc.close()
    full_md = "\n\n".join(all_md_parts)
    full_md_path.write_text(full_md, encoding="utf-8")
    full_json_path.write_text(
        json.dumps(
            {
                "source_pdf": str(pdf_path),
                "total_pages": total_pages,
                "chunks_count": len(chunk_ranges),
                "elapsed_sec": round(time.perf_counter() - t0, 2),
                "pages": all_pages_blocks,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        "cache_dir": str(target_dir),
        "full_md_path": str(full_md_path),
        "full_json_path": str(full_json_path),
        "total_pages": total_pages,
        "from_cache": False,
    }


def localize_images_and_base64(
    md_text: str,
    assets_dir: Path,
    rel_prefix: str = "assets",
    timeout_sec: int = 30,
) -> tuple[str, int, int]:
    """将 OXR 云端临时 PNG 链接与 HTML 表格内联 base64 图片全部下载/解包到本地 assets/ 目录。"""
    url_pat = re.compile(r"!\[([^\]]*)\]\((https?://free-oxr\.somark\.(?:cn|ai)/[^\s\)]+)\)")
    matches = list(url_pat.finditer(md_text))
    if not matches and "data:image/" not in md_text:
        return md_text, 0, 0

    assets_dir.mkdir(parents=True, exist_ok=True)
    ok_cnt = 0
    fail_cnt = 0
    url_to_local: dict[str, str] = {}

    for m in matches:
        url = m.group(2)
        if url in url_to_local:
            continue
        raw_name = url.rstrip("/").split("/")[-1].split("?")[0]
        if not raw_name or "." not in raw_name:
            raw_name = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16] + ".png"
        local_path = assets_dir / raw_name

        if local_path.exists() and local_path.stat().st_size > 200:
            url_to_local[url] = f"{rel_prefix}/{raw_name}"
            ok_cnt += 1
            continue

        candidates = [url]
        if "free-oxr.somark.cn" in url:
            candidates.append(url.replace("free-oxr.somark.cn", "free-oxr.somark.ai"))
        elif "free-oxr.somark.ai" in url:
            candidates.append(url.replace("free-oxr.somark.ai", "free-oxr.somark.cn"))

        downloaded = False
        for cu in candidates:
            res = subprocess.run(["curl", "--http1.1", "-fsSL", "-m", str(timeout_sec), "-o", str(local_path), cu], capture_output=True)
            if res.returncode == 0 and local_path.exists() and local_path.stat().st_size > 200:
                downloaded = True
                break
            local_path.unlink(missing_ok=True)

        if downloaded:
            url_to_local[url] = f"{rel_prefix}/{raw_name}"
            ok_cnt += 1
        else:
            fail_cnt += 1

    rewritten = url_pat.sub(
        lambda m: f"![{m.group(1)}]({url_to_local[m.group(2)]})" if m.group(2) in url_to_local else m.group(0),
        md_text,
    )

    b64_pat = re.compile(r'src="data:image/(png|jpeg|jpg|webp);base64,([A-Za-z0-9+/=\s]+)"')

    def _repl_b64(m: re.Match) -> str:
        nonlocal ok_cnt, fail_cnt
        ext = "jpg" if m.group(1) in ("jpeg", "jpg") else m.group(1)
        raw_b64 = re.sub(r"\s+", "", m.group(2))
        try:
            img_bytes = base64.b64decode(raw_b64)
            fname = f"table_img_{hashlib.sha1(img_bytes).hexdigest()[:12]}.{ext}"
            fpath = assets_dir / fname
            if not fpath.exists():
                fpath.write_bytes(img_bytes)
            ok_cnt += 1
            return f'src="{rel_prefix}/{fname}"'
        except Exception:
            fail_cnt += 1
            return m.group(0)

    rewritten = b64_pat.sub(_repl_b64, rewritten)
    return rewritten, ok_cnt, fail_cnt
