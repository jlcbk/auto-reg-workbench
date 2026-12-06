#!/usr/bin/env python3
"""
国家标准人工过码辅助下载器 (Human-in-the-Loop Standard Download Assistant)

设计原则：
1. 纯人工过码：在可见的 Google Chrome 窗口中打开国家标准全文公开系统下载/预览页，
   由用户在浏览器窗口中亲手识别并填写验证码（完全不含任何自动识别或绕过验证码的逻辑）。
2. 新老双版本全收：沿用纯标准族号（不带年代号）搜索，自动筛选保留：
   - 状态为「即将实施」的新版 + 「现行」的现行版
   - 以及《附3》待补清单 (fu3_missing_standards_download_list.json) 中明确点名的历史年份版本
   - 严格校验标准主干一致，防止搜短号时误混入无关标准。
3. 2x Retina 清晰度 + 断点续传：
   - 浏览器上下文启用 device_scale_factor=2，保障在线预览页截图清晰度，利于后续 OCR 与公式还原；
   - 自动跳过 inbox/ 中已存在的文件，支持随时 Ctrl+C 中断后下次续跑。

用法：
  # 默认按《附3》待补清单批量下载强制性国标 GB（最优先，78 项）
  .venv/bin/python engine/manual_std_downloader.py --group gb

  # 下载推荐性国标 GB/T（47 项，含 GB/T 2977 / GB/T 2978）
  .venv/bin/python engine/manual_std_downloader.py --group gbt

  # 同时下载 GB + GB/T 全部待补标准
  .venv/bin/python engine/manual_std_downloader.py --group all

  # 单独下载某一个标准族的新老全部版本（如 GB 21670）
  .venv/bin/python engine/manual_std_downloader.py --family "GB 21670"
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = PROJECT_ROOT / "knowledge_base" / "operations" / "fu3_missing_standards_download_list.json"
DEFAULT_OUT_DIR = PROJECT_ROOT / "inbox"

SEARCH_URL = "https://openstd.samr.gov.cn/bzgk/std/std_list"
DOWNLOAD_PAGE_URL = "http://c.gb688.cn/bzgk/gb/showGb"


def same_family(std_no: str, family: str) -> bool:
    """精确比对标准主干，避免搜 GB 4094 时误混入 GB 4094.2 或 GB 40940。"""
    base = re.split(r"[-—–]", std_no)[0].strip().replace(" ", "")
    return base.upper() == family.strip().replace(" ", "").upper()


def safe_filename(std_no: str) -> str:
    clean = std_no.strip().replace("—", "-").replace("–", "-")
    return re.sub(r"[\s/\\]+", "_", clean) + ".pdf"


def load_tasks_from_manifest(group: str) -> list[tuple[str, set[str]]]:
    """从 fu3_missing_standards_download_list.json 聚合每个标准族及其所需的年份集合。"""
    if not MANIFEST_PATH.exists():
        raise FileNotFoundError(f"未找到待补清单文件: {MANIFEST_PATH}")
    data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    items = []
    if group in ("gb", "all"):
        items.extend(data.get("openstd_gb_mandatory", []))
    if group in ("gbt", "all"):
        items.extend(data.get("openstd_gbt_recommended", []))

    fam_years: dict[str, set[str]] = defaultdict(set)
    for it in items:
        fam = it["search_keyword"].strip()
        yr = it.get("year")
        if yr:
            fam_years[fam].add(str(yr))
        else:
            fam_years[fam]  # ensure key exists

    return sorted(fam_years.items(), key=lambda x: x[0])


def search_standard_family(page, std_family: str) -> list[dict]:
    url = f"{SEARCH_URL}?p.p1=0&p.p90=circulation_date&p.p91=desc&p.p2={std_family}"
    page.goto(url, wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(1500)

    results = page.evaluate(
        r"""() => {
            const buttons = document.querySelectorAll('button[onclick*="showInfo"]');
            return Array.from(buttons).map(btn => {
                const row = btn.closest('tr');
                const tds = row ? row.querySelectorAll('td') : [];
                const onclick = btn.getAttribute('onclick') || '';
                const hcno = onclick.match(/showInfo\('([^']+)'/)?.[1];
                return {
                    hcno,
                    std_no: tds[1]?.textContent.trim() || '',
                    name: tds[4]?.textContent.trim() || '',
                    status: tds[6]?.textContent.trim() || '',
                };
            });
        }"""
    )
    return [r for r in results if r.get("hcno")]


def capture_viewer_pages_to_pdf(page, output_path: Path) -> bool:
    """当站点进入在线预览模式时，按 2x 清晰度逐页截取 .page 合成 PDF。"""
    total_pages = page.evaluate("() => document.querySelectorAll('.page').length")
    if not total_pages:
        return False

    print(f"  🖼️ 检测到在线预览模式，共 {total_pages} 页，正在以 2x 清晰度逐页保存...")
    images: list[Image.Image] = []
    with tempfile.TemporaryDirectory() as tmp_dir:
        for i in range(total_pages):
            page.evaluate(
                f"""() => {{
                    const el = document.getElementById('{i}');
                    if (el) el.scrollIntoView();
                }}"""
            )
            page.wait_for_timeout(700)
            locator = page.locator(f'[id="{i}"]')
            if locator.count() == 0:
                continue
            tmp_png = Path(tmp_dir) / f"page_{i:04d}.png"
            locator.first.screenshot(path=str(tmp_png))
            img = Image.open(tmp_png)
            if img.mode == "RGBA":
                img = img.convert("RGB")
            images.append(img)
            if (i + 1) % 10 == 0 or i == total_pages - 1:
                print(f"     已保存 {i + 1}/{total_pages} 页")

    if not images:
        return False

    images[0].save(output_path, save_all=True, append_images=images[1:], resolution=200.0)
    return True


def run_manual_download(tasks: list[tuple[str, set[str]]], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    print("=" * 72)
    print(f"📚 国家标准人工过码辅助下载器启动 | 待处理标准族: {len(tasks)} 个")
    print(f"📂 下载保存目录: {output_dir}")
    print("💡 操作方式: 脚本自动搜索并打开下载页 → 您在浏览器窗口中手动输入验证码并确认 → 终端按回车继续")
    print("=" * 72)

    with sync_playwright() as p:
        # 优先复用本机已安装的 Google Chrome，无需额外下载 Chromium
        try:
            browser = p.chromium.launch(channel="chrome", headless=False)
        except Exception:
            browser = p.chromium.launch(headless=False)

        context = browser.new_context(
            accept_downloads=True,
            device_scale_factor=2,
            viewport={"width": 1280, "height": 900},
        )
        page = context.new_page()

        # 监听浏览器原生 PDF 下载事件，直接存到 inbox/
        latest_download: dict[str, Path | None] = {"path": None}
        current_target_filename = {"name": ""}

        def _on_download(download):
            target_name = current_target_filename["name"] or download.suggested_filename
            dest = output_dir / target_name
            download.save_as(str(dest))
            latest_download["path"] = dest
            print(f"  ✅ [浏览器自动下载完成] 已保存: {dest.name} ({dest.stat().st_size / 1024 / 1024:.2f} MB)")

        page.on("download", _on_download)

        for idx, (std_family, wanted_years) in enumerate(tasks, 1):
            print(f"\n[{idx}/{len(tasks)}] 正在搜索标准族: {std_family} (关注年份: {sorted(wanted_years) or '全部有效版'})")
            try:
                results = search_standard_family(page, std_family)
            except Exception as exc:
                print(f"  ⚠️ 搜索失败，跳过: {exc}")
                continue

            # 筛选：精确主干匹配 + (即将实施/现行 或 命中《附3》明确年份)
            targets = [
                r
                for r in results
                if same_family(r["std_no"], std_family)
                and (
                    r["status"] in ("即将实施", "现行")
                    or any(yr in r["std_no"] for yr in wanted_years)
                )
            ]
            if not targets:
                print(f"  ⚠️ 未在公开系统找到匹配版本，跳过。")
                continue

            for t in targets:
                std_no = t["std_no"]
                fname = safe_filename(std_no)
                dest_path = output_dir / fname
                if dest_path.exists() and dest_path.stat().st_size > 10_000:
                    print(f"  ⏭️ 已存在，跳过: {fname} ({t['status']})")
                    continue

                print(f"  ➡️ 准备下载: {std_no} | {t['name']} | 状态: {t['status']}")
                latest_download["path"] = None
                current_target_filename["name"] = fname

                dl_url = f"{DOWNLOAD_PAGE_URL}?type=download&hcno={t['hcno']}&request_locale=zh"
                try:
                    page.goto(dl_url, wait_until="networkidle", timeout=30000)
                except Exception as exc:
                    print(f"  ⚠️ 打开下载页超时或失败: {exc}")
                    continue

                # 检查是否存在验证码输入框（若无则可能是采标无全文或环保外链）
                has_verify = page.locator("#verifyCode").count() > 0
                if not has_verify:
                    print(f"  ℹ️ 该页面未出现下载/预览验证框（可能为采标无全文或需去环保部官网下载），自动跳过。")
                    continue

                print("  👉 请在弹出的 Chrome 窗口中【手动输入验证码并点击确认】！")
                user_cmd = input("     完成后按 [回车] 保存/继续（输入 s 跳过本条，输入 q 退出）: ").strip().lower()
                if user_cmd == "q":
                    print("👋 已安全退出，已下载的文件全部保留在 inbox/ 中。")
                    browser.close()
                    return
                if user_cmd == "s":
                    continue

                page.wait_for_timeout(1200)
                if latest_download["path"] and latest_download["path"].exists():
                    continue

                # 若未触发文件下载，检查是否进入了在线图片预览模式
                if capture_viewer_pages_to_pdf(page, dest_path):
                    print(f"  ✅ [在线预览高清合成完成] 已保存: {dest_path.name} ({dest_path.stat().st_size / 1024 / 1024:.2f} MB)")
                else:
                    print("  ⚠️ 未检测到文件下载或在线预览页面（若浏览器弹出新标签页下载，请确认已保存到 inbox/）。")

        browser.close()
    print("\n🎉 本批次人工辅助下载流程结束！")


def main() -> None:
    parser = argparse.ArgumentParser(description="国家标准人工过码辅助下载器（新老双版本全收 + 2x 高清预览保存）")
    parser.add_argument("--group", choices=["gb", "gbt", "all"], default="gb", help="按《附3》待补清单分组下载 (默认: gb)")
    parser.add_argument("--family", default="", help="仅下载指定单个标准族的新老版本，例如 'GB 21670'")
    parser.add_argument("-o", "--output", default=str(DEFAULT_OUT_DIR), help=f"保存目录 (默认: {DEFAULT_OUT_DIR})")
    args = parser.parse_args()

    if args.family.strip():
        tasks = [(args.family.strip(), set())]
    else:
        tasks = load_tasks_from_manifest(args.group)

    run_manual_download(tasks, Path(args.output))


if __name__ == "__main__":
    main()
