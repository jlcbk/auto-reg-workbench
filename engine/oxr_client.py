#!/usr/bin/env python3
"""
SoMark OXR (Optical Everything Recognition 1.3B) 双模客户端与交叉验证引擎
用途：
1. 支持直接调用 SoMark 官方免费云端 API (https://free-oxr.somark.cn/api/v1 或 https://free-oxr.somark.ai/api/v1)，
   无需注册或申请 Token (api_key="dummy")；
2. 同时支持无缝切换至局域网本地 GPU 部署的 OXR 服务（如 RTX 5060 Ti 16GB 主机 http://192.168.x.x:8000/v1），
   只需在 .env 中设置 OXR_API_BASE="http://你的局域网IP:8000/v1"；
3. 内置国标专属防死循环与公式净化补丁：
   - 自动注入 extra={"repetition_penalty": 1.08}，根治国标公式右侧点线“…………(A.8)”引发的 \\cdots 死循环；
   - 自动将公式末尾的连续点线与编号转换为标准 LaTeX \\tag{...}；
4. 支持两种工作模式：
   - 整本/分块解析 (parse_pdf_with_oxr)：适用于纯扫描版或全书方正/SPC内码乱码 PDF；
   - 单页靶向手术与交叉验证 (parse_pdf_pages_with_oxr)：仅将原生 PDF 中检出异常的疑难页（如无 CMap 横向旋转大表、
     复杂多行分式公式页）单页切片送入 OXR，或与 MinerU / pdfplumber 结果做双引擎交叉核验。
"""

import argparse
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

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = PROJECT_ROOT / "knowledge_base" / "_oxr_cache"
ENV_FILE = PROJECT_ROOT / ".env"

DEFAULT_OXR_API_BASE = "https://free-oxr.somark.cn/api/v1"
FALLBACK_OXR_API_BASE = "https://free-oxr.somark.ai/api/v1"


def get_oxr_config() -> tuple[str, str]:
    """
    获取 OXR API Base URL 与 API Key。
    优先级：环境变量 OXR_API_BASE > .env 文件 > 默认国内镜像 https://free-oxr.somark.cn/api/v1
    """
    api_base = os.environ.get("OXR_API_BASE", "").strip()
    api_key = os.environ.get("OXR_API_KEY", "").strip() or "dummy"

    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not api_base and s.startswith("OXR_API_BASE="):
                api_base = s.split("=", 1)[1].strip().strip('"').strip("'")
            elif s.startswith("OXR_API_KEY="):
                val = s.split("=", 1)[1].strip().strip('"').strip("'")
                if val:
                    api_key = val

    if not api_base:
        api_base = DEFAULT_OXR_API_BASE
    return api_base.rstrip("/"), api_key


def clean_oxr_markdown_and_formulas(md_text: str) -> str:
    """
    针对中国国家标准 (GB/T 1.1) 排版的 OXR 输出净化器：
    1. 将公式中因国标右侧引导点线产生的连续 \\cdots / \\ldots / … 替换为标准 \\tag{编号}；
    2. 剔除可能残留的重复点线串；
    3. 修复块公式内部多余的嵌套 $ 符号（如 $$\\n$...$\\n$$ -> $$\\n...\\n$$）。
    """
    if not md_text:
        return ""

    # 1. 修复 $$ \n $...$ \n $$ 内部多余的单美元符
    def _strip_inner_dollar(m: re.Match) -> str:
        inner = m.group(1).strip()
        if inner.startswith("$") and inner.endswith("$") and not inner.startswith("$$"):
            inner = inner[1:-1].strip()
        # 将末尾的 \cdots... (A.8) 或 ……(1) 转化为 \tag{A.8}
        inner = re.sub(
            r"(?:\\cdots|\\ldots|\\dots|\.|…|\s){1,}[（\(]\s*(?:\\mathrm\{|\\text\{)?([A-Za-z0-9\.\-]+)\}?[）\)]\s*$",
            r" \\tag{\1}",
            inner,
        )
        # 若仍有超长连续 \cdots 但末尾被截断，直接截除多余 \cdots
        inner = re.sub(r"(?:\\cdots\s*){4,}.*$", "", inner)
        return f"$$\n{inner}\n$$"

    text = re.sub(r"\$\$\s*\n(.*?)\n\s*\$\$", _strip_inner_dollar, md_text, flags=re.DOTALL)

    # 2. 行内公式后紧跟 ……(A.6) 的情况：$\varepsilon = ...$ ……( A.6 ) -> 转为块公式带 \tag（严格排除 $$）
    text = re.sub(
        r"^\$(?!\$)([^$\n]+)\$\s*[…\.]{2,}\s*[（\(]\s*([A-Za-z0-9\.\-]+)\s*[）\)]\s*$",
        r"$$\n\1 \\tag{\2}\n$$",
        text,
        flags=re.MULTILINE,
    )
    # 3. 兜底修正任何残留的 "$$ \tag{20}\n$$" 三重美元符错配与真嵌套空块 "$$\n\n$$\n...\n$$\n\n$$"
    text = re.sub(r"(?m)^\$\$\s*(\\tag\{[^}]+\})\s*\n\$\$\s*$", r"\1\n$$", text)
    text = re.sub(r"(?m)^\$\$\s*\n+\$\$\s*\n([^\n$][^$]*?)\n\$\$\s*\n+\$\$\s*$", r"$$\n\1\n$$", text)
    return text


def call_oxr_sync_api(
    pdf_or_img_path: Path,
    api_base: str | None = None,
    api_key: str | None = None,
    keep_header_footer: bool = False,
    table_format: str = "html",
    repetition_penalty: float = 1.08,
    timeout_sec: int = 120,
) -> dict[str, Any]:
    """
    调用 OXR /parse/sync 同步解析接口（自动带 repetition_penalty 防死循环补丁与主备域名故障切换）。
    """
    cfg_base, cfg_key = get_oxr_config()
    base_url = (api_base or cfg_base).rstrip("/")
    key = api_key or cfg_key

    extra_payload = json.dumps(
        {
            "repetition_penalty": repetition_penalty,
        },
        ensure_ascii=False,
    )
    feature_cfg = json.dumps({"keep_header_footer": keep_header_footer}, ensure_ascii=False)

    endpoints_to_try = [f"{base_url}/parse/sync"]
    if base_url == DEFAULT_OXR_API_BASE:
        endpoints_to_try.append(f"{FALLBACK_OXR_API_BASE}/parse/sync")

    last_err = None
    for endpoint in endpoints_to_try:
        cmd = [
            "curl",
            "--http1.1",
            "-sS",
            "-m",
            str(timeout_sec),
            endpoint,
            "-F",
            f"file=@{pdf_or_img_path}",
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
            last_err = f"curl error ({res.returncode}): {res.stderr}"
            continue
        try:
            payload = json.loads(res.stdout)
        except json.JSONDecodeError:
            last_err = f"Invalid JSON from {endpoint}: {res.stdout[:300]}"
            continue

        if payload.get("code") == 0 and payload.get("data", {}).get("result"):
            result = payload["data"]["result"]
            outputs = result.get("outputs", {})
            if "markdown" in outputs:
                outputs["markdown"] = clean_oxr_markdown_and_formulas(outputs["markdown"])
            # 同样清理 json blocks 中的 Formula 块
            for p in outputs.get("json", {}).get("pages", []):
                for blk in p.get("blocks", []):
                    if blk.get("type") == "Formula" and blk.get("content"):
                        cleaned = clean_oxr_markdown_and_formulas(f"$$\n{blk['content']}\n$$")
                        blk["content"] = cleaned.removeprefix("$$\n").removesuffix("\n$$").strip()
            return payload["data"]
        elif payload.get("code") == 1133:
            # 远端单并发占位提示：稍等后重试
            last_err = f"OXR API busy (1133) from {endpoint}: {payload}"
            time.sleep(4)
            continue
        else:
            last_err = f"OXR API error from {endpoint}: {payload}"

    raise RuntimeError(f"OXR 解析请求失败 ({pdf_or_img_path.name}): {last_err}")


def parse_pdf_pages_with_oxr(
    pdf_path: Path,
    page_indices: list[int],
    use_cache: bool = True,
) -> dict[int, dict[str, Any]]:
    """
    【单页靶向手术 / 双引擎交叉核验模式】
    从本地 PDF 中切出指定的 0-based 页面列表 page_indices，逐页（或小批量合并）调用 OXR 进行高精度视觉解析，
    返回 {page_idx: {"markdown": str, "blocks": list, "tables_html": list[str], "formulas_latex": list[str], "time_ms": int}}。
    """
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(pdf_path))
    pdf_sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()[:12]
    doc_cache_dir = CACHE_DIR / f"{pdf_path.stem}_{pdf_sha}"
    doc_cache_dir.mkdir(parents=True, exist_ok=True)

    results: dict[int, dict[str, Any]] = {}

    for p_idx in page_indices:
        if p_idx < 0 or p_idx >= len(doc):
            continue
        page_cache_file = doc_cache_dir / f"page_{p_idx + 1:04d}.json"
        if use_cache and page_cache_file.exists():
            results[p_idx] = json.loads(page_cache_file.read_text(encoding="utf-8"))
            continue

        with tempfile.NamedTemporaryFile(suffix=f"_p{p_idx + 1}.pdf", delete=False) as tmp:
            tmp_path = Path(tmp.name)

        try:
            single = pymupdf.open()
            single.insert_pdf(doc, from_page=p_idx, to_page=p_idx)
            single.save(str(tmp_path))
            single.close()

            data = call_oxr_sync_api(tmp_path)
            outputs = data.get("result", {}).get("outputs", {})
            md_str = outputs.get("markdown", "")
            pages_json = outputs.get("json", {}).get("pages", [])
            blocks = pages_json[0].get("blocks", []) if pages_json else []

            tables_html = [b.get("content", "") for b in blocks if b.get("type") == "Table"]
            formulas_latex = [b.get("content", "") for b in blocks if b.get("type") == "Formula"]

            page_res = {
                "page_index_0based": p_idx,
                "page_number_1based": p_idx + 1,
                "processing_time_ms": data.get("metadata", {}).get("processing_time_ms", 0),
                "markdown": md_str,
                "blocks": blocks,
                "tables_html": tables_html,
                "formulas_latex": formulas_latex,
            }
            page_cache_file.write_text(json.dumps(page_res, ensure_ascii=False, indent=2), encoding="utf-8")
            results[p_idx] = page_res
        finally:
            if tmp_path.exists():
                tmp_path.unlink()

    doc.close()
    return results


def _save_pdf_range(doc: pymupdf.Document, start_p: int, end_p: int, out_path: Path) -> int:
    """将 doc 的 [start_p, end_p] 闭区间页面保存为压缩 PDF，返回字节数。"""
    chunk_doc = pymupdf.open()
    chunk_doc.insert_pdf(doc, from_page=start_p, to_page=end_p)
    chunk_doc.save(str(out_path), garbage=4, deflate=True)
    chunk_doc.close()
    return out_path.stat().st_size


def _save_recompressed_single_page(doc: pymupdf.Document, page_idx: int, out_path: Path, dpi: int = 200) -> int:
    """
    极端大单页兜底：将单页按 200 DPI 渲染为高质 JPEG (q=85) 并封装为单页 PDF，
    把 10MB+ 彩扫单页压降至 ~400KB，对 OCR 识别精度零损失。
    """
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


def _plan_dynamic_chunks(
    doc: pymupdf.Document,
    max_chunk_pages: int = 10,
    max_chunk_mb: float = 7.5,
) -> list[tuple[int, int]]:
    """
    按页数上限与字节体积上限 (默认 7.5 MB) 动态规划 PDF 分片区间，
    彻底解决 50~100MB+ 高清彩扫 PDF 撞 OXR 网关上传限制导致 Broken pipe 的问题。
    """
    total_pages = len(doc)
    max_bytes = int(max_chunk_mb * 1024 * 1024)
    if total_pages == 0:
        return []

    # 先快速估算单页体积（若整本本身 <= max_chunk_mb，直接按 max_chunk_pages 切分即可，零额外 IO）
    src_size = Path(doc.name).stat().st_size if doc.name and Path(doc.name).exists() else 0
    if src_size > 0 and src_size <= max_bytes:
        return [
            (s, min(s + max_chunk_pages - 1, total_pages - 1))
            for s in range(0, total_pages, max_chunk_pages)
        ]

    # 大文件逐页实测体积并装箱
    page_sizes: list[int] = []
    with tempfile.NamedTemporaryFile(suffix="_probe.pdf", delete=False) as tmp:
        probe_path = Path(tmp.name)
    try:
        for i in range(total_pages):
            page_sizes.append(_save_pdf_range(doc, i, i, probe_path))
    finally:
        if probe_path.exists():
            probe_path.unlink()

    chunks: list[tuple[int, int]] = []
    start = 0
    while start < total_pages:
        cur_bytes = page_sizes[start]
        end = start
        while end + 1 < total_pages and (end - start + 1) < max_chunk_pages:
            nxt_bytes = page_sizes[end + 1]
            # 预留 10% PDF 结构头开销余量
            if int((cur_bytes + nxt_bytes) * 1.10) > max_bytes:
                break
            cur_bytes += nxt_bytes
            end += 1
        chunks.append((start, end))
        start = end + 1
    return chunks


def localize_oxr_images(
    md_text: str,
    assets_dir: Path,
    rel_prefix: str = "assets",
    timeout_sec: int = 30,
) -> tuple[str, int, int]:
    """
    将 OXR Markdown 中的临时云端图片链接 (https://free-oxr.somark.{cn,ai}/api/v1/files/...)
    批量下载到本地 assets_dir 并改写为相对路径 (assets/<filename>)，防止远端链接过期裂图。
    返回: (rewritten_md, downloaded_or_cached_count, failed_count)
    """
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
        # 提取稳定文件名（取 URL 末尾文件名，若无扩展名默认 .png）
        raw_name = url.rstrip("/").split("/")[-1].split("?")[0]
        if not raw_name or "." not in raw_name:
            raw_name = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16] + ".png"
        local_path = assets_dir / raw_name

        if local_path.exists() and local_path.stat().st_size > 200:
            url_to_local[url] = f"{rel_prefix}/{raw_name}"
            ok_cnt += 1
            continue

        # 使用 curl 下载（若 .cn 失败自动尝试 .ai 镜像）
        candidate_urls = [url]
        if "free-oxr.somark.cn" in url:
            candidate_urls.append(url.replace("free-oxr.somark.cn", "free-oxr.somark.ai"))
        elif "free-oxr.somark.ai" in url:
            candidate_urls.append(url.replace("free-oxr.somark.ai", "free-oxr.somark.cn"))

        downloaded = False
        for cu in candidate_urls:
            cmd = ["curl", "--http1.1", "-fsSL", "-m", str(timeout_sec), "-o", str(local_path), cu]
            res = subprocess.run(cmd, capture_output=True)
            if res.returncode == 0 and local_path.exists() and local_path.stat().st_size > 200:
                downloaded = True
                break
            if local_path.exists():
                local_path.unlink(missing_ok=True)

        if downloaded:
            url_to_local[url] = f"{rel_prefix}/{raw_name}"
            ok_cnt += 1
        else:
            fail_cnt += 1

    def _repl(m: re.Match) -> str:
        alt, url = m.group(1), m.group(2)
        if url in url_to_local:
            return f"![{alt}]({url_to_local[url]})"
        return m.group(0)

    rewritten = url_pat.sub(_repl, md_text)

    # 同步剥离 OXR 嵌在 HTML <table> 里的内联 base64 图片 (data:image/png;base64,...)，落地至 assets/
    b64_pat = re.compile(r'src="data:image/(png|jpeg|jpg|webp);base64,([A-Za-z0-9+/=\s]+)"')

    def _repl_b64(m: re.Match) -> str:
        nonlocal ok_cnt, fail_cnt
        ext = "jpg" if m.group(1) in ("jpeg", "jpg") else m.group(1)
        raw_b64 = re.sub(r"\s+", "", m.group(2))
        try:
            img_bytes = base64.b64decode(raw_b64)
            assets_dir.mkdir(parents=True, exist_ok=True)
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


def parse_pdf_with_oxr(
    pdf_path: Path,
    chunk_size: int = 10,
    use_cache: bool = True,
    max_chunk_mb: float = 7.5,
) -> dict[str, Any]:
    """
    【整本 PDF 解析模式（按体积动态分片 <= max_chunk_mb + 分片级断点续传）】
    将整本扫描版或特殊内码乱码 PDF 按页数与字节体积动态分片提交给 OXR，
    每完成 1 片即落盘断点缓存 (chunks/chunk_XXXX_YYYY.json)，最终汇总生成 full.md 与 content_blocks.json。
    """
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(pdf_path))
    total_pages = len(doc)
    pdf_sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()[:12]
    target_dir = CACHE_DIR / f"{pdf_path.stem}_{pdf_sha}"
    target_dir.mkdir(parents=True, exist_ok=True)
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
            print(
                f"[OXR] [断点命中 {idx}/{len(chunk_ranges)}] {pdf_path.name} 第 {start_p + 1}~{end_p + 1}/{total_pages} 页",
                flush=True,
            )
            continue

        with tempfile.NamedTemporaryFile(suffix=f"_{start_p}_{end_p}.pdf", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            sz = _save_pdf_range(doc, start_p, end_p, tmp_path)
            if sz > max_bytes and start_p == end_p:
                # 极端超大单页（如 >7.5MB 彩扫页）：自动 200 DPI JPEG 重采样压缩
                sz = _save_recompressed_single_page(doc, start_p, tmp_path, dpi=200)
                print(
                    f"[OXR] 单页过大，已自动 200DPI 压缩为 {sz / 1024 / 1024:.2f} MB: 第 {start_p + 1} 页",
                    flush=True,
                )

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

            # 立刻落盘分片断点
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
            if tmp_path.exists():
                tmp_path.unlink()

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
        "chunks_count": len(chunk_ranges),
        "from_cache": False,
    }


def cross_verify_table_page(pdf_path: Path, page_idx_0based: int, native_tables_html: list[str]) -> dict[str, Any]:
    """
    【双引擎表格交叉验证器】
    对原生 pdfplumber 提取出的复杂二维表格页，调用 OXR 视觉引擎进行交叉验证，
    比对两者的表格数量、行数、单元格文本覆盖率，返回一致性评分与修复建议。
    """
    oxr_res = parse_pdf_pages_with_oxr(pdf_path, [page_idx_0based])[page_idx_0based]
    oxr_tables = oxr_res["tables_html"]

    def _extract_cjk_alnum(html_list: list[str]) -> str:
        raw = " ".join(html_list)
        no_tags = re.sub(r"<[^>]+>", "", raw)
        return "".join(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", no_tags))

    native_chars = _extract_cjk_alnum(native_tables_html)
    oxr_chars = _extract_cjk_alnum(oxr_tables)

    # 如果 pdfplumber 提取出的字符远少于 OXR（例如横向无 CMap 页 native_chars 为 0，而 oxr_chars > 100）
    needs_oxr_override = (len(oxr_chars) > 50 and len(native_chars) < len(oxr_chars) * 0.4)

    return {
        "page_1based": page_idx_0based + 1,
        "native_tables_count": len(native_tables_html),
        "oxr_tables_count": len(oxr_tables),
        "native_char_count": len(native_chars),
        "oxr_char_count": len(oxr_chars),
        "needs_oxr_override": needs_oxr_override,
        "recommended_tables_html": oxr_tables if needs_oxr_override else native_tables_html,
        "oxr_markdown": oxr_res["markdown"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="SoMark OXR 文档解析与单页靶向验证客户端")
    parser.add_argument("pdf_path", help="本地 PDF 文件路径")
    parser.add_argument("--pages", help="仅解析指定页码（1-based，逗号分隔，如 '3,5,50'）")
    parser.add_argument("--no-cache", action="store_true", help="禁用本地缓存强制重新请求")
    args = parser.parse_args()

    path = Path(args.pdf_path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"找不到文件: {path}")

    if args.pages:
        p_list = [int(x.strip()) - 1 for x in args.pages.split(",") if x.strip()]
        res = parse_pdf_pages_with_oxr(path, p_list, use_cache=not args.no_cache)
        for p_idx, item in res.items():
            print(f"=== Page {p_idx + 1} ({item['processing_time_ms']} ms | tables={len(item['tables_html'])} | formulas={len(item['formulas_latex'])}) ===")
            print(item["markdown"][:1500])
    else:
        info = parse_pdf_with_oxr(path, use_cache=not args.no_cache)
        print(json.dumps(info, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
