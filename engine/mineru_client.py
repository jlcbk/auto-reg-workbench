#!/usr/bin/env python3
"""
MinerU 在线解析客户端 (MinerU Cloud API v4)
用途：
将本地 inbox/ 中的 PDF 文档（尤其是含复杂合并单元格表格、跨页图表、公式或扫描件的标准草案/检验报告）
委托给 MinerU 在线 API (https://mineru.net/api/v4) 进行高精度版面分析、表格还原 (HTML/Markdown) 与公式识别，
并将解析结果包自动下载解压至 knowledge_base/_mineru_cache/，供后续条款编译器直接消费。

配置方式：
在项目根目录创建 .env 文件或设置环境变量：
MINERU_API_TOKEN="your_mineru_api_token_here"
"""

import argparse
import io
import json
import os
import time
import urllib.request
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = PROJECT_ROOT / "knowledge_base" / "_mineru_cache"
ENV_FILE = PROJECT_ROOT / ".env"

MINERU_API_BASE = "https://mineru.net/api/v4"


def load_api_token() -> str:
    token = os.environ.get("MINERU_API_TOKEN", "").strip()
    if token:
        return token
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s.startswith("MINERU_API_TOKEN=") or s.startswith("MINERU_API_KEY="):
                return s.split("=", 1)[1].strip().strip('"').strip("'")
    raise RuntimeError(
        "未检测到 MINERU_API_TOKEN！请在项目根目录 .env 文件中写入:\n"
        "MINERU_API_TOKEN=你的Token"
    )


def api_request(url: str, token: str, method: str = "GET", payload: dict | None = None) -> dict:
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def upload_file_to_presigned_url(presigned_url: str, file_path: Path) -> None:
    import subprocess
    res = subprocess.run(
        ["curl", "-sS", "-f", "-X", "PUT", "-T", str(file_path), presigned_url],
        capture_output=True,
        text=True,
        timeout=300,
    )
    if res.returncode != 0:
        raise RuntimeError(f"上传文件失败 ({file_path.name}): {res.stderr}")


def poll_and_download_batch(batch_id: str, token: str, poll_interval: int = 5) -> dict[str, Path]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[MinerU] 3/4 等待云端解析完成 (batch_id={batch_id})...")
    status_url = f"{MINERU_API_BASE}/extract-results/batch/{batch_id}"
    while True:
        status_res = api_request(status_url, token, method="GET")
        if status_res.get("code") != 0:
            raise RuntimeError(f"查询 MinerU 任务状态失败: {status_res}")

        extract_list = status_res["data"].get("extract_result", [])
        states = [item.get("state") for item in extract_list]
        done_count = sum(1 for s in states if s == "done")
        failed = [item for item in extract_list if item.get("state") == "failed"]

        progress_str = ", ".join(
            f"{item.get('file_name')}:{item.get('state')}"
            + (
                f"({item['extract_progress']['extracted_pages']}/{item['extract_progress']['total_pages']})"
                if item.get("extract_progress")
                else ""
            )
            for item in extract_list
        )
        print(f"         [进度 {done_count}/{len(extract_list)}] {progress_str}", flush=True)

        if failed:
            raise RuntimeError(f"MinerU 解析失败项: {failed}")
        if extract_list and done_count == len(extract_list):
            break
        time.sleep(poll_interval)

    print("[MinerU] 4/4 正在下载并解压 MinerU 结构化解析结果包 (Markdown + HTML表格 + layout JSON)...")
    out_dirs: dict[str, Path] = {}
    for item in extract_list:
        fname = item["file_name"]
        zip_url = item["full_zip_url"]
        target_dir = CACHE_DIR / Path(fname).stem
        target_dir.mkdir(parents=True, exist_ok=True)

        with urllib.request.urlopen(zip_url, timeout=180) as zresp:
            zbytes = zresp.read()
        with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
            zf.extractall(target_dir)

        out_dirs[fname] = target_dir
        print(f"         -> 已保存至: {target_dir}", flush=True)

    return out_dirs


def parse_pdfs_with_mineru(
    pdf_paths: list[Path],
    is_ocr: bool = False,
    enable_formula: bool = True,
    enable_table: bool = True,
    poll_interval: int = 5,
) -> dict[str, Path]:
    """
    批量将本地 PDF 提交给 MinerU v4 在线服务，等待解析完成并解压至本地缓存目录。
    返回: {原文件名: 解压后的结果目录路径}
    """
    token = load_api_token()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    files_req = [
        {"name": p.name, "is_ocr": is_ocr, "data_id": p.stem}
        for p in pdf_paths
    ]
    batch_payload = {
        "enable_formula": enable_formula,
        "enable_table": enable_table,
        "language": "ch",
        "files": files_req,
    }

    print(f"[MinerU] 1/4 正在申请批量上传链接 ({len(pdf_paths)} 个文件)...")
    res = api_request(f"{MINERU_API_BASE}/file-urls/batch", token, method="POST", payload=batch_payload)
    if res.get("code") != 0:
        raise RuntimeError(f"MinerU 申请上传链接失败: {res}")

    batch_id = res["data"]["batch_id"]
    file_urls = res["data"]["file_urls"]

    print(f"[MinerU] 2/4 正在上传本地 PDF 文件 (batch_id={batch_id})...")
    for p, upload_url in zip(pdf_paths, file_urls):
        print(f"         -> 上传: {p.name} ({p.stat().st_size / 1024:.1f} KB)")
        upload_file_to_presigned_url(upload_url, p)

    return poll_and_download_batch(batch_id, token, poll_interval=poll_interval)


def main() -> None:
    parser = argparse.ArgumentParser(description="使用 MinerU 在线 API 解析 PDF 文档")
    parser.add_argument("files", nargs="*", help="要解析的本地 PDF 文件路径")
    parser.add_argument("--batch-id", help="直接轮询已提交的 batch_id 并下载结果")
    parser.add_argument("--ocr", action="store_true", help="强制开启 OCR（针对扫描版 PDF）")
    args = parser.parse_args()

    if args.batch_id:
        token = load_api_token()
        poll_and_download_batch(args.batch_id, token)
        return

    if not args.files:
        parser.error("请提供要解析的 PDF 文件路径或 --batch-id")

    paths = [Path(f).resolve() for f in args.files]
    for p in paths:
        if not p.exists():
            raise FileNotFoundError(f"找不到文件: {p}")

    parse_pdfs_with_mineru(paths, is_ocr=args.ocr)


if __name__ == "__main__":
    main()
