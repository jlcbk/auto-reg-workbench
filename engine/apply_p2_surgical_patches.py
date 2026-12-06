#!/usr/bin/env python3
"""
P2 精准外科补丁引擎 (Repeatable & Idempotent P2 Surgical Patcher)

针对 P2 全库探针 (probe_p2_table_anomalies.py) 精确锁定的极少数视觉漏图与 D 类公式尾巴，
从原始 PDF 200 DPI 无损提取原图并精准修补，支持任意次幂等重放（重跑全库后处理后可一键重放，永不丢失）：
1. [A 类] GB 13392—2023：补齐表 B.1 (04~07, 15~18, 21) + 修正 09/14 底色幻觉 + 补齐表 B.2 (p24 01~02)；
2. [A 类] GB 30678—2014：按 p8~p13 精确 1-to-1 映射无损提取 16 张客车安全标志/信息符号原图并回填表 2~表 4；
3. [A 类] GB/T 4094.2—2017：按 p4/p6 精确提取电动汽车操纵件标志图标并回填表 1 & 表 3；
4. [B 类] GB/T 18487.5—2024：将 OXR 误识为 760 格空表的 2 张充电控制时序图 (p29 图 A.3, p32 图 A.5) 替换为原 PDF 高清图；
5. [D 类] GB/T 18387—2017：补齐第 277 行缺失的闭合 $$ 块公式分隔符。
"""

from __future__ import annotations

import re
from pathlib import Path

import pymupdf

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INBOX = PROJECT_ROOT / "inbox"
REG_ROOT = PROJECT_ROOT / "knowledge_base" / "regulations"


def extract_page_images_sorted(pdf_path: Path, page_1based: int, out_dir: Path, names: list[str], dpi: int = 200) -> list[str]:
    """从 PDF 指定页按从上到下顺序提取嵌入图片并保存为 200 DPI PNG，返回成功保存的文件名列表。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(pdf_path))
    page = doc[page_1based - 1]
    infos = sorted(page.get_image_info(xrefs=True), key=lambda x: x["bbox"][1])
    saved: list[str] = []
    for name, info in zip(names, infos):
        out_p = out_dir / name
        if not out_p.exists() or out_p.stat().st_size < 500:
            pix = page.get_pixmap(clip=pymupdf.Rect(info["bbox"]), dpi=dpi)
            pix.save(str(out_p))
        saved.append(name)
    doc.close()
    return saved


def patch_gb_13392() -> None:
    pdf_p = INBOX / "GB_13392-2023.pdf"
    md_p = REG_ROOT / "CN/GB/GB_13392_2023/GB_13392_2023.md"
    assets = md_p.parent / "assets"
    if not md_p.exists():
        return

    # 提取第19页 (04~07)、第22页 (15~18)、第24页 (表 B.2 01~02)
    extract_page_images_sorted(pdf_p, 19, assets, ["table_b1_04.png", "table_b1_05.png", "table_b1_06.png", "table_b1_07.png"])
    extract_page_images_sorted(pdf_p, 22, assets, ["table_b1_15.png", "table_b1_16.png", "table_b1_17.png", "table_b1_18.png"])
    extract_page_images_sorted(pdf_p, 24, assets, ["table_b2_01.png", "table_b2_02.png"])

    txt = md_p.read_text(encoding="utf-8")
    repls = [
        (
            "<tr><td>04</td><td>爆炸性物质或物品</td><td></td><td>1.6</td></tr>",
            '<tr><td>04</td><td>爆炸性物质或物品</td><td><img alt="04 爆炸性物质或物品" src="assets/table_b1_04.png"><br>（符号：黑色；底色：橙色）</td><td>1.6</td></tr>',
        ),
        (
            "<tr><td>05</td><td>易燃气体</td><td></td><td>2.1</td></tr>",
            '<tr><td>05</td><td>易燃气体</td><td><img alt="05 易燃气体" src="assets/table_b1_05.png"><br>（符号：黑色；底色：红色）</td><td>2.1</td></tr>',
        ),
        (
            "<tr><td>06</td><td>易燃气体</td><td></td><td>2.1</td></tr>",
            '<tr><td>06</td><td>易燃气体</td><td><img alt="06 易燃气体" src="assets/table_b1_06.png"><br>（符号：白色；底色：红色）</td><td>2.1</td></tr>',
        ),
        (
            "<tr><td>07</td><td>非易燃无毒气体</td><td></td><td>2.2</td></tr>",
            '<tr><td>07</td><td>非易燃无毒气体</td><td><img alt="07 非易燃无毒气体" src="assets/table_b1_07.png"><br>（符号：黑色；底色：绿色）</td><td>2.2</td></tr>',
        ),
        (
            "<tr><td>15</td><td>遇水放出易燃气体的物质</td><td></td><td>4.3</td></tr>",
            '<tr><td>15</td><td>遇水放出易燃气体的物质</td><td><img alt="15 遇水放出易燃气体的物质" src="assets/table_b1_15.png"><br>（符号：白色；底色：蓝色）</td><td>4.3</td></tr>',
        ),
        (
            "<tr><td>16</td><td>氧化性物质</td><td></td><td>5.1</td></tr>",
            '<tr><td>16</td><td>氧化性物质</td><td><img alt="16 氧化性物质" src="assets/table_b1_16.png"><br>（符号：黑色；底色：黄色）</td><td>5.1</td></tr>',
        ),
        (
            "<tr><td>17</td><td>有机过氧化物</td><td></td><td>5.2</td></tr>",
            '<tr><td>17</td><td>有机过氧化物</td><td><img alt="17 有机过氧化物" src="assets/table_b1_17.png"><br>（符号：黑色；底色：上红下黄）</td><td>5.2</td></tr>',
        ),
        (
            "<tr><td>18</td><td>有机过氧化物</td><td></td><td>5.2</td></tr>",
            '<tr><td>18</td><td>有机过氧化物</td><td><img alt="18 有机过氧化物" src="assets/table_b1_18.png"><br>（符号：白色和黑色；底色：上红下黄）</td><td>5.2</td></tr>',
        ),
        (
            "<tr><td>01</td><td>危害环境物质标记</td><td></td></tr>",
            '<tr><td>01</td><td>危害环境物质标记</td><td><img alt="01 危害环境物质标记" src="assets/table_b2_01.png"><br>（符号：黑色；底色：白色）</td></tr>',
        ),
        (
            "<tr><td>02</td><td>高温物质标记</td><td></td></tr>",
            '<tr><td>02</td><td>高温物质标记</td><td><img alt="02 高温物质标记" src="assets/table_b2_02.png"><br>（符号：红色；底色：白色）</td></tr>',
        ),
    ]
    for old, new in repls:
        txt = txt.replace(old, new)

    # 修正 09（毒性气体红->白）、14（遇水易燃白色红条->蓝色）及 21 缺失说明
    txt = re.sub(
        r'(<tr><td>09</td><td>毒性气体</td><td[^>]*><img[^>]+>)\s*\(符号:黑色;底色:红色\)(</td><td>2\.3</td></tr>)',
        r'\1<br>（符号：黑色；底色：白色）\2',
        txt,
    )
    txt = re.sub(
        r'(<tr><td>14</td><td>遇水放出易燃气体的物质</td><td[^>]*><img[^>]+>)\s*\(符号:黑色;底色:白色红条\)(</td><td>4\.3</td></tr>)',
        r'\1<br>（符号：黑色；底色：蓝色）\2',
        txt,
    )
    txt = re.sub(
        r'(<tr><td>21</td><td>腐蚀性物质</td><td[^>]*><img[^>]+>)(</td><td>8</td></tr>)',
        r'\1<br>（符号：黑色；底色：上白下黑）\2',
        txt,
    )
    md_p.write_text(txt, encoding="utf-8")
    print("✅ [A类] GB 13392-2023 表 B.1 & 表 B.2 补丁应用完成", flush=True)


def patch_gb_30678() -> None:
    pdf_p = INBOX / "GB_30678-2014.pdf"
    md_p = REG_ROOT / "CN/GB/GB_30678_2014/GB_30678_2014.md"
    assets = md_p.parent / "assets"
    if not md_p.exists():
        return

    page_map = [
        (8, ["5-2-4", "5-2-5", "5-2-6"]),
        (9, ["5-2-7", "5-3-1"]),
        (10, ["5-3-2", "5-3-3", "5-3-4"]),
        (11, ["5-3-5", "5-3-6", "5-3-7"]),
        (12, ["6-1", "6-2"]),
        (13, ["6-3", "6-4", "6-5"]),
    ]
    txt = md_p.read_text(encoding="utf-8")
    patched = 0
    for pnum, codes in page_map:
        fnames = [f"sign_{c}.png" for c in codes]
        extract_page_images_sorted(pdf_p, pnum, assets, fnames)
        for code, fname in zip(codes, fnames):
            pat = f"<tr><td>{code}</td><td></td>"
            rep = f'<tr><td>{code}</td><td><img alt="标志 {code}" src="assets/{fname}"></td>'
            if pat in txt:
                txt = txt.replace(pat, rep, 1)
                patched += 1

    # 清理表 4 (续) 末尾 OXR 误产生的 3 行空白占位 "<tr><td>— | —</td><td></td><td></td></tr>"
    txt = txt.replace("<tr><td>— | —</td><td></td><td></td></tr>", "")
    md_p.write_text(txt, encoding="utf-8")
    print(f"✅ [A类] GB 30678-2014 客车安全标志与信息符号补齐 {patched}/16 格原图", flush=True)


def patch_gbt_4094_2() -> None:
    pdf_p = INBOX / "GB_T_4094.2-2017.pdf"
    md_p = REG_ROOT / "CN/GB/GB_T_4094.2_2017/GB_T_4094.2_2017.md"
    assets = md_p.parent / "assets"
    if not md_p.exists():
        return

    # Page 4: 表 1 前 2 项图标；Page 6: 表 3 全部 4 项图标
    p4_imgs = extract_page_images_sorted(pdf_p, 4, assets, ["icon_t1_1.png", "icon_t1_2a.png", "icon_t1_2b.png"])
    p6_imgs = extract_page_images_sorted(pdf_p, 6, assets, ["icon_t3_1.png", "icon_t3_2.png", "icon_t3_3.png", "icon_t3_4.png"])

    txt = md_p.read_text(encoding="utf-8")
    # 修补表 1 第 1 项 & 第 2 项空图格
    if len(p4_imgs) >= 1:
        txt = txt.replace(
            "<tr><td>1</td><td></td><td></td><td>○</td><td>○</td><td>动力蓄电池荷电状态指示器</td>",
            f'<tr><td>1</td><td><img alt="图标 1" src="assets/{p4_imgs[0]}"></td><td></td><td>○</td><td>○</td><td>动力蓄电池荷电状态指示器</td>',
            1,
        )
    if len(p4_imgs) >= 2:
        txt = txt.replace(
            '<tr><td rowspan="3">2</td><td></td><td rowspan="3"></td>',
            f'<tr><td rowspan="3">2</td><td><img alt="图标 2" src="assets/{p4_imgs[1]}"></td><td rowspan="3"></td>',
            1,
        )
    # 修补表 3 (Table #4) 1~4 项空图格
    t3_targets = [
        ("<tr><td>1</td><td></td><td></td><td>○</td><td></td><td colspan=\"4\">续驶里程指示器</td>", 0),
        ("<tr><td>2</td><td></td><td>○</td><td></td><td>○</td><td colspan=\"2\">关闭车辆低速警示音操纵件</td>", 1),
        ("<tr><td>3</td><td></td><td>○</td><td>○</td><td>○</td><td>定时充电操纵件</td>", 2),
        ("<tr><td>4</td><td></td><td>○</td><td></td><td>○</td><td colspan=\"2\">混合动力电动汽车纯电动行驶模式操纵件</td>", 3),
    ]
    for pat, idx in t3_targets:
        if idx < len(p6_imgs) and pat in txt:
            rep = pat.replace("</td><td></td>", f'</td><td><img alt="表3图标 {idx+1}" src="assets/{p6_imgs[idx]}"></td>', 1)
            txt = txt.replace(pat, rep, 1)

    md_p.write_text(txt, encoding="utf-8")
    print("✅ [A类] GB/T 4094.2-2017 表 1 & 表 3 操纵件图标补丁应用完成", flush=True)


def patch_gbt_18487_5() -> None:
    pdf_p = INBOX / "GB_T_18487.5-2024.pdf"
    md_p = REG_ROOT / "CN/GB/GB_T_18487.5_2024/GB_T_18487.5_2024.md"
    assets = md_p.parent / "assets"
    if not md_p.exists():
        return

    assets.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(pdf_p))
    for pnum, fname in [(29, "fig_A3_timing_diagram.png"), (32, "fig_A5_timing_diagram.png")]:
        op = assets / fname
        if not op.exists():
            doc[pnum - 1].get_pixmap(dpi=180).save(str(op))
    doc.close()

    txt = md_p.read_text(encoding="utf-8")
    # 将空单元格 > 700 的误识时序图空表替换为高清原图引用
    fig_names = [
        ("图 A.3 直流充电正常结束或故障停机控制时序图", "assets/fig_A3_timing_diagram.png"),
        ("图 A.5 直流充电中充电机触发紧急停机控制时序图", "assets/fig_A5_timing_diagram.png"),
    ]
    fig_iter = iter(fig_names)

    def _replace_huge_empty_table(m: re.Match) -> str:
        tb = m.group(0)
        empty_tds = len(re.findall(r"<td[^>]*>\s*</td>", tb, flags=re.IGNORECASE))
        if empty_tds >= 600:
            try:
                alt, rel = next(fig_iter)
                return f"![{alt}]({rel})"
            except StopIteration:
                return tb
        return tb

    new_txt = re.sub(r"<table[\s\S]*?</table>", _replace_huge_empty_table, txt, flags=re.IGNORECASE)
    if new_txt != txt:
        md_p.write_text(new_txt, encoding="utf-8")
        print("✅ [B类] GB/T 18487.5-2024 2 张误识 760 格空时序图已替换为原 PDF 高清图", flush=True)


def patch_gbt_18387_odd_math() -> None:
    md_p = REG_ROOT / "CN/GB/GB_T_18387_2017/GB_T_18387_2017.md"
    if not md_p.exists():
        return
    txt = md_p.read_text(encoding="utf-8")
    if txt.count("$$") % 2 != 0:
        # L277 处打开的 $$ 缺少闭合 $$
        new_txt, n = re.subn(
            r"(\$\$\nL<sub>3m</sub>\^E=67\.98-20\\lg\(f\)[^\n]+)\n(?!\$\$)",
            r"\1\n$$\n",
            txt,
            count=1,
        )
        if n == 0:
            # 兜底：若已经被转成纯文本行，剥离多余的孤立 $$
            new_txt = re.sub(r"\$\$\n(L<sub>3m</sub>\^E=67\.98[^\n]+)", r"\1", txt, count=1)
        md_p.write_text(new_txt, encoding="utf-8")
        print(f"✅ [D类] GB/T 18387-2017 奇数 $$ 修复完成 (now $$={new_txt.count('$$')})", flush=True)


def main() -> None:
    patch_gb_13392()
    patch_gb_30678()
    patch_gbt_4094_2()
    patch_gbt_18487_5()
    patch_gbt_18387_odd_math()
    print("🎉 全部 P2 精准外科补丁执行完毕！")


if __name__ == "__main__":
    main()
