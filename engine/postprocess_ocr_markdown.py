#!/usr/bin/env python3
r"""
OCR / OXR Markdown 独立后处理与格式精修引擎 (Post-OCR Markdown Normalization & Format Cleaner)

专门针对 OXR-1.0 / MinerU 转换生成的国标 Markdown 执行独立精修环节：
1. 【水印、页眉页脚与目次页清洗】：剥离「使用方/仅供内部使用/水印制作/库七七/学兔兔」及《目次》点线页；
2. 【怪异 LaTeX 行内表达与 HTML 表格公式净化】：
   - 修复 OXR 产生的 `$ \leqslant {0.15v} + \frac{{100}}{30}\times \frac{{v}^{2}}{130} $`、`$E_{\text{R}}$`、`$x/\%$`、`$ \mathrm{m}/{\mathrm{s}}^{2} $`、`$\geqslant 1.5$` 等难以阅读或在 HTML `<table>` 内无法渲染的原始 LaTeX 源码；
   - 在 HTML `<td>` 单元格及普通行内简单公式中，将其无损转换为清爽可读的工程数学文本（如 `≤ 0.15v + (100/30) × (v²/130)`、`E_R`、`x/%`、`m/s²`、`≥ 1.5`、`M2`、`N3`、`O4`）；
   - 对保留的复杂块级公式 `$$...$$`，规范化双层花括号与紧邻 `$` 的非法空格，保证 KaTeX/MathJax 100% 正常渲染；
3. 【规范化 Markdown 章节标题层级与 OCR 常见错字修正】：
   - 将 OXR 扁平化的 `# 5.2.3 ...` 按国标深度自动分级为 `## 5 ...` / `### 5.2 ...` / `#### 5.2.3 ...`；
   - 同步重新生成干净的 `clauses.json` 并更新 `batch_5_native_manifest.json` / `batch_6_ocr_manifest.json`。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from compile_inbox_incremental import OPS_DIR, extract_citations, fix_text_artifacts

RELAXED_CLAUSE_RE = re.compile(
    r"^(?:(前言|引言|参考文献|附录\s*[A-Z](?:\s*[（(][^）)]+[）)])?)|([A-Z]\.\d+(?:\.\d+)*|\d+(?:\.\d+){1,4})|(\d{1,2})\s+([\u4e00-\u9fff]{2,20}))\s*(.*)$"
)


def segment_clauses_relaxed(full_md: str, std_code: str) -> list[dict[str, Any]]:
    """国标条款切分器：支持多级编号（4.1/4.1.2/A.2.1）、过滤单位行与伪标题。"""
    lines = full_md.splitlines()
    clauses: list[dict[str, Any]] = []
    cur_id = "0"
    cur_title = "封面与前置信息"
    cur_buf: list[str] = []
    in_table = False

    def flush() -> None:
        nonlocal cur_buf
        body = fix_text_artifacts("\n".join(cur_buf))
        if body:
            clauses.append({"clause_id": cur_id, "title": cur_title, "raw_text": body})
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

        m = RELAXED_CLAUSE_RE.match(s)
        is_new = False
        new_id = ""
        new_title = ""
        if m:
            special, multi_id, top_num, top_title, rest = (
                m.group(1),
                m.group(2),
                m.group(3),
                m.group(4),
                (m.group(5) or "").strip(),
            )
            if special:
                is_new = True
                new_id = re.sub(r"\s+", "", special)[:16]
                new_title = rest or special
            elif top_num and top_title:
                if 1 <= int(top_num) <= 25 and not re.search(r"[。；;，,]", top_title):
                    is_new = True
                    new_id = top_num
                    new_title = top_title
            elif multi_id:
                first_part = multi_id.split(".")[0]
                if (first_part.isdigit() and 1 <= int(first_part) <= 25) or re.match(r"^[A-Z]$", first_part):
                    if not re.match(
                        r"^(km/h|m/s|mm|cm|kg|kPa|MPa|N|dB|%|℃|s|min|h|L|kW|V|A|~|～|-|—|×|±|\))",
                        rest,
                        re.I,
                    ):
                        if not re.match(r"^\d+\.\d+\s*$", s):
                            is_new = True
                            new_id = multi_id
                            new_title = (
                                rest[:48] if (rest and len(rest) <= 48 and not re.search(r"[。；;]", rest)) else ""
                            )

        if is_new:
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

WATERMARK_LINE_RES = [
    re.compile(r"^.*使用方[:：].*$"),
    re.compile(r"^.*仅供使用方内部使用.*$"),
    re.compile(r"^.*水印制作[:：].*$"),
    re.compile(r"^.*(?:库七七|学兔兔|标准分享网|www\.kqqw\.com|www\.bzfxw\.com).*$", re.I),
    re.compile(r"^#\s*(?:GB/T|GB|JT/T|GA|HJ|QC/T)\s*[0-9.]+[-—–][0-9]{4}\s*$"),
]

SUP_MAP = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")

LATEX_SYMBOL_MAP = [
    (r"\\leqslant\b|\\leq\b|\\le\b", "≤"),
    (r"\\geqslant\b|\\geq\b|\\ge\b", "≥"),
    (r"\\times\b", "×"),
    (r"\\div\b", "÷"),
    (r"\\pm\b", "±"),
    (r"\\approx\b", "≈"),
    (r"\\sim\b", "～"),
    (r"\\to\b|\\rightarrow\b", "→"),
    (r"\\neq\b|\\ne\b", "≠"),
    (r"\\surd\b|\\checkmark\b", "√"),
    (r"\\bigcirc\b", "○"),
    (r"\\bullet\b", "●"),
    (r"\\triangle\b", "△"),
    (r"\\square\b", "□"),
    (r"\\prime\b", "′"),
    (r"\\varepsilon\b|\\epsilon\b", "ε"),
    (r"\\max\b", "max"),
    (r"\\min\b", "min"),
    (r"\\cdoth\b", "·h"),
    (r"\\cdotm\b", "·m"),
    (r"\\mus\b", "μs"),
    (r"\\cdot\b", "·"),
    (r"\\infty\b", "∞"),
    (r"\\alpha\b", "α"),
    (r"\\beta\b", "β"),
    (r"\\gamma\b", "γ"),
    (r"\\delta\b", "δ"),
    (r"\\Delta\b", "Δ"),
    (r"\\eta\b", "η"),
    (r"\\theta\b", "θ"),
    (r"\\lambda\b", "λ"),
    (r"\\mu\b", "μ"),
    (r"\\pi\b", "π"),
    (r"\\rho\b", "ρ"),
    (r"\\sigma\b", "σ"),
    (r"\\varphi\b|\\phi\b", "φ"),
    (r"\\omega\b", "ω"),
    (r"\\Omega\b", "Ω"),
    (r"\\circ\b", "°"),
    (r"\\%", "%"),
    (r"\\,", " "),
    (r"\\;", " "),
    (r"\\:", " "),
    (r"\\!", ""),
    (r"\\ ", " "),
    (r"\\quad\b|\\qquad\b", " "),
]


def _unwrap_braces(s: str) -> str:
    """递归剥离纯单层多余花括号，如 {{100}} -> 100, {0.15v} -> 0.15v, {v} -> v。"""
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"\{([^{}]+)\}", r"\1", s)
    return s


def latex_to_clean_engineering_text(expr: str) -> str:
    """将行内或 HTML 表格中的 LaTeX 数学表达式转换为清爽、精准的工程文本/Unicode。"""
    s = expr.strip()

    # 1. 剥离字体修饰包装 \mathrm{...}, \text{...}, \mathbf{...}, \mathit{...}, \operatorname{...}（支持嵌套花括号如 \mathrm{m/s^{2}}）
    prev = None
    while prev != s:
        prev = s
        s = re.sub(
            r"\\(?:mathrm|text|mathbf|mathit|rm|bf|it|operatorname|mathsf)\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}",
            r"\1",
            s,
        )
    s = re.sub(r"\\(?:left|right)\b", "", s)

    # 2. 处理温度 ^\circ C -> ℃
    s = re.sub(r"\^\s*\{?\s*\\circ\s*\}?\s*C\b", "℃", s)
    s = re.sub(r"\^\s*\{?\s*\\circ\s*\}?", "°", s)

    # 3. 处理分式 \frac{A}{B} -> (A/B) 或 A/B
    prev = None
    while prev != s:
        prev = s
        def _rep_frac(m: re.Match) -> str:
            num = _unwrap_braces(m.group(1)).strip()
            den = _unwrap_braces(m.group(2)).strip()
            # 清理分子分母内部简单上标
            num = re.sub(r"([A-Za-z0-9])\^2\b", r"\1²", num)
            num = re.sub(r"([A-Za-z0-9])\^3\b", r"\1³", num)
            den = re.sub(r"([A-Za-z0-9])\^2\b", r"\1²", den)
            den = re.sub(r"([A-Za-z0-9])\^3\b", r"\1³", den)
            return f"({num}/{den})"
        s = re.sub(r"\\frac\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", _rep_frac, s)

    # 4. 替换标准 LaTeX 运算符与希腊字母
    for pat, repl in LATEX_SYMBOL_MAP:
        s = re.sub(pat, repl, s)

    # 5. 处理常见车类下标 M_{2}, N_{3}, O_{4} -> M2, N3, O4
    s = re.sub(r"\b([MNO])\s*_\s*\{?\s*([1-4])\s*\}?", r"\1\2", s)

    # 6. 处理常见物理量上标 ^2, ^3, ^{-1} -> ², ³, ⁻¹
    s = re.sub(r"\^\s*\{\s*([0-9+-]{1,3})\s*\}", lambda m: m.group(1).translate(SUP_MAP), s)
    s = re.sub(r"\^\s*([23])\b", lambda m: m.group(1).translate(SUP_MAP), s)

    # 7. 处理下标 E_{R} / d_{m} / v_{0} -> E_R / d_m / v_0（去掉多余花括号，保持可读性）
    s = re.sub(r"_\s*\{\s*([A-Za-z0-9,./+-]{1,8})\s*\}", r"_\1", s)

    # 8. 剥离残留多余花括号、修复 MinerU 拆散的带空格数字 (如 "0 . 1 5" -> "0.15", "1 0 0" -> "100") 与规整空格
    s = _unwrap_braces(s)
    # 合并小数点两侧空格与连续被拆散的单个数字
    s = re.sub(r"(?<=\d)\s*\.\s*(?=\d)", ".", s)
    prev_num = None
    while prev_num != s:
        prev_num = s
        s = re.sub(r"(?<=\d)\s+(?=\d)", "", s)
    s = re.sub(r"\s*([≤≥±×÷≈≠])\s*", r" \1 ", s)
    s = re.sub(r"\s*/\s*", "/", s)
    s = re.sub(r"\s+%", "%", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def restore_html_table_subscripts_and_footnotes(table_html: str) -> str:
    """
    针对国标 (GB/T 1.1) HTML 表格的角标与表脚注高保真还原器：
    1. 将单元格文本节点中的变量下标（如 a_1, l_1, PA_1, E_R, d_m）转为原生 HTML 下标 <sub>（如 a<sub>1</sub>），
       严禁触碰 HTML 标签与属性（如 src="assets/table_img_xxx.png"）；
    2. 扫描表格底部的国标表脚注行（如 `a反光膜贴覆在基板上的...` / `b 不适用于挂车。`），提取本表声明的脚注字母集合，
       自动将表内中文词/右括号末尾紧跟的对应小写脚注字母（如 `厚度a` -> `厚度<sup>a</sup>`，`设计压力ac` -> `设计压力<sup>a,c</sup>`）
       以及表底脚注行首字母（`<sup>a</sup> 反光膜...`）精准还原为原生 HTML 上标 <sup>。
    """
    # 1. 提取表格内所有 <td>...</td> 单元，识别底部表脚注声明的字母集合
    declared_notes: set[str] = set()
    tr_list = list(re.finditer(r"<tr\b[^>]*>[\s\S]*?</tr>", table_html, flags=re.IGNORECASE))
    # 仅检查末尾最多 4 行里的表注行（通常是 colspan 合并行，或以单字母 a~f + 中文开头的说明行）
    footnote_tr_spans: set[tuple[int, int]] = set()
    for tr_m in tr_list[-6:]:
        tr_txt = tr_m.group(0)
        # 幂等兼容：若此前已转为 <sup>a</sup>，先还原再提取声明字母，避免标签切行导致漏判
        tr_norm = re.sub(r"<sup>\s*([a-z])\s*</sup>", r"\1", tr_txt, flags=re.IGNORECASE)
        # 剥掉内部 HTML 标签，逐行检查
        plain = re.sub(r"<[^>]+>", "\n", tr_norm)
        found_in_tr = False
        for ln in plain.splitlines():
            s = ln.strip()
            if not s or re.match(r"^[a-z][）\)]", s):
                continue
            m_fn = re.match(r"^\^?([a-z])(?:\s+(?=[\u4e00-\u9fff])|(?=[\u4e00-\u9fff]))", s)
            if m_fn and len(s) >= 5:
                declared_notes.add(m_fn.group(1))
                found_in_tr = True
        if found_in_tr:
            footnote_tr_spans.add(tr_m.span())

    # 2. 对纯文本段（HTML 标签之外）执行下标 <sub> 与表脚注上标 <sup> 还原
    def _transform_cell_text(text: str, is_footnote_row: bool) -> str:
        # 2a. 还原变量下标: a_1 -> a<sub>1</sub>, PA_1 -> PA<sub>1</sub>, E_R -> E<sub>R</sub>
        text = re.sub(
            r"(?<![A-Za-z0-9_])([A-Za-z]{1,3})_([A-Za-z0-9]{1,4})(?![A-Za-z0-9_])",
            r"\1<sub>\2</sub>",
            text,
        )
        # 2b. 还原残留 \sim -> ～，以及 HTML 表格中的裸 ^a~^z 表脚注（如 17 100^g -> 17 100<sup>g</sup>）
        text = text.replace(r"\sim", "～")
        text = re.sub(r"\\surd(?![a-zA-Z])|\\checkmark(?![a-zA-Z])", "√", text)
        text = re.sub(r"\\bigcirc(?![a-zA-Z])", "○", text)
        text = re.sub(r"\\(?:mathrm|text|textrm|mathbf)\s+(?=[A-Za-z‰℃°%])", "", text)
        text = re.sub(r"\\(?:mathrm|text|textrm|mathbf)(?=[‰℃°%])", "", text)
        text = re.sub(r"(^|[\n>])\^([a-z])(?=\s|[\u4e00-\u9fff])", r"\1<sup>\2</sup> ", text)
        text = re.sub(r"([\u4e00-\u9fff）\)0-9])\^([a-z])(?![A-Za-z0-9])", r"\1<sup>\2</sup>", text)

        if not declared_notes:
            return text

        note_chars = "".join(sorted(declared_notes))
        if is_footnote_row:
            # 表底脚注行首字母: "a反光膜..." -> "<sup>a</sup> 反光膜..."
            out_lines = []
            for ln in text.splitlines():
                m_lead = re.match(rf"^(\s*)\^?([{note_chars}])(?:\s+|(?=[\u4e00-\u9fff]))(.*)$", ln)
                if m_lead and not re.match(r"^\s*[a-z][）\)]", ln):
                    out_lines.append(f"{m_lead.group(1)}<sup>{m_lead.group(2)}</sup> {m_lead.group(3)}")
                else:
                    out_lines.append(ln)
            return "\n".join(out_lines)
        else:
            # 数据/表头单元格：中文或右括号后紧跟 1~3 个本表声明的脚注字母（如 厚度a -> 厚度<sup>a</sup>，设计压力ac -> 设计压力<sup>a,c</sup>）
            def _rep_sup(m: re.Match) -> str:
                prefix = m.group(1)
                letters = m.group(2)
                # 若字母重复（如 aa）则不视为脚注
                if len(set(letters)) != len(letters):
                    return m.group(0)
                sup_label = ",".join(letters)
                return f"{prefix}<sup>{sup_label}</sup>"

            return re.sub(
                rf"([\u4e00-\u9fff）\)0-9])([{note_chars}]{{1,3}})(?=$|[\s，。；、,.;:/（\(])",
                _rep_sup,
                text,
            )

    # 按 <tr> 切分重建，保证只处理标签外部文本，绝不破坏 <img src="..."> 等 HTML 属性
    def _process_tr(tr_m: re.Match) -> str:
        is_fn = tr_m.span() in footnote_tr_spans
        tr_html = tr_m.group(0)
        parts = re.split(r"(<[^>]+>)", tr_html)
        for idx in range(0, len(parts), 2):
            if parts[idx]:
                parts[idx] = _transform_cell_text(parts[idx], is_footnote_row=is_fn)
        return "".join(parts)

    return re.sub(r"<tr\b[^>]*>[\s\S]*?</tr>", _process_tr, table_html, flags=re.IGNORECASE)


def lift_table_bottom_notes_outside(table_html: str) -> tuple[str, list[str]]:
    """
    将表格最底部跨整行的合并注释/表脚注行（<tr><td colspan="N">注... / <sup>a</sup>...</td></tr>）
    优雅地提到 </table> 外部，按国标 GB/T 1.1 排版占满整行宽度、逐条分行展示，
    彻底根治 Markdown 渲染器忽略/压缩 colspan 导致长注释挤在最左侧窄列的问题。
    """
    trs = list(re.finditer(r"<tr\b[^>]*>[\s\S]*?</tr>", table_html, flags=re.IGNORECASE))
    if len(trs) < 2:
        return table_html, []

    lifted_lines: list[str] = []
    cut_from_idx = len(trs)

    # 从最后一行往上检查最多 3 行：必须是单格合并行 (<td colspan="N">，且无其他 <td>)，且内容为表注/表脚注
    for idx in range(len(trs) - 1, max(0, len(trs) - 4), -1):
        tr_html = trs[idx].group(0)
        tds = re.findall(r"<td\b([^>]*)>([\s\S]*?)</td>", tr_html, flags=re.IGNORECASE)
        if len(tds) != 1:
            break
        attrs, inner = tds[0]
        m_cs = re.search(r'colspan\s*=\s*"?(\d+)"?', attrs, flags=re.IGNORECASE)
        if not m_cs or int(m_cs.group(1)) < 2:
            break
        inner_clean = inner.strip()
        # 判断是否为表注或表脚注（以 注/注1/<sup>a</sup> 开头）
        if not re.match(r"^(?:注\s*\d*\s*[：:]|<sup>[a-z]</sup>)", inner_clean, flags=re.IGNORECASE):
            break

        # 将同一格里挤在一起的多条 <sup>a</sup>...<sup>b</sup>... 或 注1：...注2：... 拆分成逐条独立行
        normalized = re.sub(r"<br\s*/?>", "\n", inner_clean, flags=re.IGNORECASE)
        normalized = re.sub(r"(?<!^)(?<!\n)\s*(<sup>[a-z]</sup>)", r"\n\1", normalized)
        normalized = re.sub(r"(?<!^)(?<!\n)\s*(注\s*\d*\s*[：:])", r"\n\1", normalized)
        chunk_lines = [ln.strip() for ln in normalized.splitlines() if ln.strip()]
        lifted_lines = chunk_lines + lifted_lines
        cut_from_idx = idx

    if not lifted_lines:
        return table_html, []

    # 从 table_html 中移除被提取的末尾 <tr> 行
    first_removed_start = trs[cut_from_idx].start()
    last_removed_end = trs[-1].end()
    new_table = table_html[:first_removed_start] + table_html[last_removed_end:]
    return new_table, lifted_lines


def normalize_inline_latex_and_tables(md: str) -> str:
    r"""
    1. 在 HTML <table>...</table> 内部，将全部 $...$ 转为干净的工程数学文本，并将变量下标与国标表脚注还原为原生 HTML <sub>/<sup>；
    2. 将表格底部的整行合并注释/表脚注提到 </table> 外部占满整行宽度、逐条换行，避免在 Markdown 渲染器中缩在最左侧窄列；
    3. 在普通正文中，将简单行内 $...$（单位、车类、角标、短不等式、百分比如 $E_{\text{R}}$, $x/\%$, $M_{2}$, $1.5\,m/s^{2}$）转为清爽工程文本；
    4. 仅保留真正复杂的独立块级公式 $$...$$，并清理其双层花括号与非法空格。
    """
    # Step A: 处理所有 HTML <table>...</table> 块中的 $...$ + 还原 <sub>/<sup> 角标与表脚注 + 外提表底注释
    def _clean_table_block(m: re.Match) -> str:
        tb = m.group(0)
        tb = re.sub(r"\$\$([^$]+?)\$\$", lambda x: latex_to_clean_engineering_text(x.group(1)), tb)
        tb = re.sub(r"\$([^$\n]+?)\$", lambda x: latex_to_clean_engineering_text(x.group(1)), tb)
        tb = restore_html_table_subscripts_and_footnotes(tb)
        tb, lifted_notes = lift_table_bottom_notes_outside(tb)
        if lifted_notes:
            note_block = "\n\n" + "\n".join(f"> {ln}" for ln in lifted_notes)
            return tb + note_block
        return tb

    md = re.sub(r"<table[\s\S]*?</table>", _clean_table_block, md, flags=re.IGNORECASE)

    # 幂等去重：若 OXR 在 </table> 后原本就重复输出了一份相同的纯文本表注段落，自动去重
    def _dedup_echoed_notes(text: str) -> str:
        lines = text.splitlines()
        out: list[str] = []
        recent_lifted_norm: set[str] = set()
        in_lifted = False
        after_lifted_budget = 0
        for ln in lines:
            s = ln.strip()
            if s.startswith("> ") and (re.match(r"^>\s*(?:注\s*\d*\s*[：:]|<sup>[a-z]</sup>)", s)):
                in_lifted = True
                after_lifted_budget = 18
                body_after_tag = re.sub(r"^(?:注\s*\d*\s*[：:]|<sup>[a-z]</sup>)\s*", "", s[2:])
                norm = re.sub(r"<[^>]+>|[\s，。；：、（）\(\)\-]", "", body_after_tag)
                if len(norm) >= 8:
                    recent_lifted_norm.add(norm[:24])
                out.append(ln)
                continue
            if in_lifted and s == "":
                out.append(ln)
                continue
            in_lifted = False
            if after_lifted_budget > 0:
                if s == "":
                    out.append(ln)
                    continue
                after_lifted_budget -= 1
                # 剥掉可能的前导单字母脚注标（如 "b " / "<sup>d</sup> "）后比对核心正文前缀
                stripped_lead = re.sub(r"^(?:<sup>[a-z]</sup>|[a-z])\s+", "", s)
                norm = re.sub(r"<[^>]+>|[\s，。；：、（）\(\)\-]", "", stripped_lead)
                if len(norm) >= 8 and any(norm[:16] in ref or ref[:16] in norm for ref in recent_lifted_norm):
                    continue
                if re.match(r"^#{1,4}\s+|^\d+\.\d+", s):
                    after_lifted_budget = 0
                    recent_lifted_norm.clear()
            out.append(ln)
        return "\n".join(out)

    md = _dedup_echoed_notes(md)

    # 同步清理此前已清洗文档中残留的 \sim
    md = re.sub(r"\s*\\sim\s*", "～", md)

    # Step B0: 修复 OXR 偶发的 "$$ \tag{20}\n$$" 三重美元符错配与真嵌套双层 "$$\n\n$$\n...\n$$\n\n$$"
    md = re.sub(r"(?m)^\$\$\s*(\\tag\{[^}]+\})\s*\n\$\$\s*$", r"\1\n$$", md)
    md = re.sub(r"(?m)^\$\$\s*(\\tag\{[^}]+\})\s*$", r"\1\n$$", md)
    # 精准拆分「前一行含 \tag{...} 或 \qquad 且后一行紧跟公式」时中间被合并成单个 $$ 的相邻双公式
    md = re.sub(
        r"(?m)^([^\n$]*(?:\\tag\{[^}]+\}|\\qquad)[^\n$]*)\n\$\$\n([^\n$]*(?:\\frac|=|\\times|\\sum|\\int|\\sqrt|\\tag\{|\\qquad)[^\n$]*)$",
        r"\1\n$$\n\n$$\n\2",
        md,
    )
    # 先归并真正的双层嵌套块（避免单侧清理把对称嵌套块拆成奇数个 $$）
    prev_md = None
    while prev_md != md:
        prev_md = md
        md = re.sub(r"(?m)^\$\$\s*\n+\$\$\s*\n([^\n$][^$]*?)\n\$\$\s*\n+\$\$\s*$", r"$$\n\1\n$$", md)
    # 撤销此前把普通中文段尾 "计算值：\n$$\n公式" 误拆出的空块 "$$\n\n$$"（仅当 $$ 前一行是中文正文、后两行是公式时）
    md = re.sub(r"(?m)^([^\n$]*[\u4e00-\u9fff：:。，；）\)])\n\$\$\n\n\$\$\n", r"\1\n$$\n", md)
    md = re.sub(r"(?m)\n\$\$\n\n\$\$\n([^\n$]*[\u4e00-\u9fff：:。，；])", r"\n$$\n\1", md)

    # Step B: 保护块级公式 $$...$$（仅做花括号与间距规整，不破坏复杂多行公式）
    block_placeholders: list[str] = []

    def _stash_block(m: re.Match) -> str:
        inner = m.group(1).strip()
        # 清理双层花括号 {{100}} -> {100}
        inner = re.sub(r"\{\{([^{}]+)\}\}", r"{\1}", inner)
        # 如果块级公式其实很短且没有复杂矩阵/积分/求和，直接规整保留
        idx = len(block_placeholders)
        block_placeholders.append(f"$$\n{inner}\n$$")
        return f"__BLOCK_FORMULA_{idx}__"

    md = re.sub(r"\$\$([\s\S]*?)\$\$", _stash_block, md)

    # Step C: 清洗正文中的所有行内 $...$
    def _clean_inline(m: re.Match) -> str:
        raw_expr = m.group(1)
        # 如果包含复杂根号/积分/求和/矩阵，则保留合法 KaTeX 行内公式（去掉 $ 紧邻的非法空格和双花括号）
        if re.search(r"\\(?:sqrt|sum|int|begin|lim|prod|log|ln|sin|cos|tan)\b", raw_expr):
            cleaned = re.sub(r"\{\{([^{}]+)\}\}", r"{\1}", raw_expr.strip())
            return f"${cleaned}$"
        return latex_to_clean_engineering_text(raw_expr)

    md = re.sub(r"\$([^$\n]+?)\$", _clean_inline, md)

    # Step C2: 将正文（含图例标引序号说明）中的残留裸 LaTeX 符号（如 \surd, \bigcirc, \pm, \leqslant）
    # 以及工程变量下标 (a_1, l_1, PA_1, E_R, d_m 等) 统一清洗为原生符号与 <sub>，
    # 自动跳过 HTML 标签、Markdown 图片/链接、行内代码、URL 与块公式占位符
    protected_pat = re.compile(
        r"(__BLOCK_FORMULA_\d+__|<[^>]+>|!?\[[^\]]*\]\([^\)]+\)|`[^`]+`|https?://\S+|\$[^$\n]+\$)"
    )
    segs = protected_pat.split(md)
    bare_latex_repls = [
        (r"\\surd(?![a-zA-Z])|\\checkmark(?![a-zA-Z])", "√"),
        (r"\\bigcirc(?![a-zA-Z])", "○"),
        (r"\\bullet(?![a-zA-Z])", "●"),
        (r"\\triangle(?![a-zA-Z])", "△"),
        (r"\\square(?![a-zA-Z])", "□"),
        (r"\\leqslant(?![a-zA-Z])|\\leq(?![a-zA-Z])|\\le(?![a-zA-Z])", "≤"),
        (r"\\geqslant(?![a-zA-Z])|\\geq(?![a-zA-Z])|\\ge(?![a-zA-Z])", "≥"),
        (r"\\pm(?![a-zA-Z])", "±"),
        (r"\\times(?![a-zA-Z])", "×"),
        (r"\\div(?![a-zA-Z])", "÷"),
        (r"\\approx(?![a-zA-Z])", "≈"),
        (r"\\neq(?![a-zA-Z])|\\ne(?![a-zA-Z])", "≠"),
        (r"\\prime(?![a-zA-Z])", "′"),
        (r"\\varepsilon(?![a-zA-Z])|\\epsilon(?![a-zA-Z])", "ε"),
        (r"\\alpha(?![a-zA-Z])", "α"),
        (r"\\beta(?![a-zA-Z])", "β"),
        (r"\\gamma(?![a-zA-Z])", "γ"),
        (r"\\delta(?![a-zA-Z])", "δ"),
        (r"\\Delta(?![a-zA-Z])", "Δ"),
        (r"\\eta(?![a-zA-Z])", "η"),
        (r"\\theta(?![a-zA-Z])", "θ"),
        (r"\\lambda(?![a-zA-Z])", "λ"),
        (r"\\mu(?![a-zA-Z])", "μ"),
        (r"\\mus(?![a-zA-Z])", "μs"),
        (r"\\rho(?![a-zA-Z])", "ρ"),
        (r"\\sigma(?![a-zA-Z])", "σ"),
        (r"\\omega(?![a-zA-Z])", "ω"),
        (r"\\Omega(?![a-zA-Z])", "Ω"),
        (r"\\cdoth(?![a-zA-Z])", "·h"),
        (r"\\cdotm(?![a-zA-Z])", "·m"),
        (r"\\cdot(?![a-zA-Z])", "·"),
        (r"\\cdots(?![a-zA-Z])|\\ldots(?![a-zA-Z])", "…"),
        (r"\\textdegree(?![a-zA-Z])", "°"),
        (r"\\Nu(?![a-zA-Z])", "ν"),
        (r"\\times(HC|CO|NO|CO2|NOx)\b", r"× \1"),
        (r"\\(?:mathrm|text|textrm|mathbf|operatorname)\{([^{}]+)\}", r"\1"),
        (r"\\mathrm([A-Za-z]{1,6})\b", r"\1"),
        (r"\\max(?![a-zA-Z])", "max"),
        (r"\\min(?![a-zA-Z])", "min"),
    ]
    for i in range(0, len(segs), 2):
        if segs[i]:
            seg = segs[i]
            for pat, repl in bare_latex_repls:
                seg = re.sub(pat, repl, seg)
            seg = re.sub(
                r"(?<![A-Za-z0-9_/\-])([A-Za-z]{1,2})_([A-Za-z0-9]{1,3})(?![A-Za-z0-9_])",
                r"\1<sub>\2</sub>",
                seg,
            )
            # 正文中落到 </table> 外面的表脚注行首 ^d / ^g / ^h 以及行内 17 100^g -> <sup>...</sup>
            seg = re.sub(r"(?m)^(\s*)\^([a-z])(?:\s+|(?=[\u4e00-\u9fff]))", r"\1<sup>\2</sup> ", seg)
            seg = re.sub(r"([\u4e00-\u9fff）\)0-9])\^([a-z])(?![A-Za-z0-9])", r"\1<sup>\2</sup>", seg)
            # 国标数字页底脚注：
            # 1) 独立脚注定义行 "[^26]: 7）如有必要..." -> "> <sup>7)</sup> 如有必要..."
            seg = re.sub(r"(?m)^\[\^\d+\]:\s*(\d{1,2})[）\)]\s*(.*)$", r"> <sup>\1)</sup> \2", seg)
            # 2) 独立脚注定义行无编号重复 "[^26]: 如有必要..." -> "> <sup>26)</sup> 如有必要..."
            seg = re.sub(r"(?m)^\[\^(\d{1,2})\]:\s*(.*)$", r"> <sup>\1)</sup> \2", seg)
            # 3) 正文行内数字脚注上标 "^7)" / "^12）" -> "<sup>7)</sup>"
            seg = re.sub(r"\^(\d{1,2})[）\)]", r"<sup>\1)</sup>", seg)
            segs[i] = seg
    md = "".join(segs)

    # Step D: 还原块级公式
    for idx, formula_str in enumerate(block_placeholders):
        md = md.replace(f"__BLOCK_FORMULA_{idx}__", formula_str)

    return md


def strip_toc_and_watermarks(md: str) -> str:
    """剔除水印行、页眉标准号行以及开头的《目次》点线页。"""
    lines = md.splitlines()
    cleaned_lines: list[str] = []
    in_toc = False

    for i, ln in enumerate(lines):
        s = ln.strip()
        if any(pat.match(s) for pat in WATERMARK_LINE_RES):
            continue

        # 检测目次页开始
        if re.match(r"^#*\s*目\s*次\s*$", s):
            in_toc = True
            continue
        if in_toc:
            # 遇到「前言」「引言」或正文「1 范围」结束目次页
            if re.match(r"^#*\s*(?:前\s*言|引\s*言|1\s+范\s*围)\s*$", s):
                in_toc = False
            else:
                # 丢弃目次点线行或页码行
                if re.search(r"[…⋯·•\.]{3,}|\d+\s*$", s) or len(s) < 35:
                    continue
                else:
                    in_toc = False

        cleaned_lines.append(ln)

    return "\n".join(cleaned_lines)


def normalize_heading_hierarchy(md: str, std_code: str, title_cn: str) -> str:
    """将 OXR 扁平的 `# 5.2.3 驻车制动系统` 按国标章节深度规整为标准 `##` / `###` / `####` 层级。"""
    out_lines: list[str] = []
    first_h1_seen = False
    for ln in md.splitlines():
        s = ln.strip()
        if not first_h1_seen and s.startswith("# "):
            first_h1_seen = True
            # 修正被水印污染的主标题
            if "使用方" in s or len(s) > 90:
                out_lines.append(f"# {std_code} {title_cn}".strip())
            else:
                out_lines.append(ln)
            continue

        m = re.match(r"^#{1,5}\s+((?:前\s*言|引\s*言|参考文献|附录\s*[A-Z].*)|((?:[A-Z]\.|\d+\.)*\d+)\s+(.*))$", s)
        if m:
            special = m.group(1)
            num_id = m.group(2)
            rest = m.group(3)
            if num_id:
                depth = num_id.count(".")
                # 防止 OXR 把无标题的长正文条文（含句号/分号或超过 38 字）误标为大字标题
                if depth >= 2 and (len(rest) > 38 or "。" in rest or "；" in rest):
                    out_lines.append(f"{num_id} {rest}".strip())
                else:
                    if depth == 0:
                        hashes = "##"
                    elif depth == 1:
                        hashes = "###"
                    elif depth == 2:
                        hashes = "####"
                    else:
                        # 4 级及以上小标题用 #####，字号与同级正文柔和衔接，避免与 3 级标题混同放大
                        hashes = "#####"
                    out_lines.append(f"{hashes} {num_id} {rest}".strip())
            else:
                out_lines.append(f"## {re.sub(r'\s+', ' ', special).strip()}")
        else:
            out_lines.append(ln)

    return fix_text_artifacts("\n".join(out_lines))


def postprocess_single_doc(doc_meta: dict[str, Any]) -> dict[str, Any]:
    md_path = Path(doc_meta["document_md"])
    clauses_path = Path(doc_meta["clauses_json"])
    if not md_path.exists():
        return doc_meta

    raw_md = md_path.read_text(encoding="utf-8")
    # 修正标题中的水印残留
    title_cn = doc_meta.get("title_cn", "")
    if "使用方" in title_cn or not title_cn:
        # 尝试从正文前30行重新抓中文标准名
        m_title = re.search(r"(?:商用车辆|乘用车|汽车|机动车辆|道路车辆|电动汽车|燃料电池|客车|货车|挂车|轮胎)[^\n]{2,40}", raw_md[:2000])
        if m_title:
            title_cn = m_title.group(0).strip()
            doc_meta["title_cn"] = title_cn

    step1 = strip_toc_and_watermarks(raw_md)
    step2 = normalize_inline_latex_and_tables(step1)
    step3 = normalize_heading_hierarchy(step2, doc_meta["standard_code"], title_cn)

    md_path.write_text(step3 + "\n", encoding="utf-8")

    # 重新切分干净的 clauses.json（剥离前导 # 以兼容状态机）
    norm_lines = []
    for ln in step3.splitlines():
        m = re.match(r"^#{1,5}\s+((?:前言|引言|参考文献|附录\s*[A-Z]|[A-Z]\.\d+|\d+(?:\.\d+)*)\b.*)$", ln.strip())
        norm_lines.append(m.group(1) if m else ln)
    clauses = segment_clauses_relaxed("\n".join(norm_lines), doc_meta["standard_code"])
    clauses_path.write_text(json.dumps(clauses, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    doc_meta["clauses_count"] = len(clauses)
    doc_meta["tables_count"] = step3.count("<table")
    doc_meta["formulas_count"] = len(re.findall(r"\$\$[\s\S]*?\$\$|\$[^$\n]{3,}\$", step3))
    doc_meta["normative_citations"] = extract_citations(step3, doc_meta["family_code"])
    return doc_meta


def main() -> None:
    import sys
    from compile_inbox_incremental import REG_ROOT

    only_code = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else ""
    include_legacy = "--all" in sys.argv or not only_code
    total_processed = 0
    seen_mds: set[Path] = set()

    for mname in ("batch_5_native_manifest.json", "batch_6_ocr_manifest.json"):
        mp = OPS_DIR / mname
        if not mp.exists():
            continue
        data = json.loads(mp.read_text(encoding="utf-8"))
        new_docs = []
        for d in data.get("documents", []):
            md_p = Path(d["document_md"]).resolve() if d.get("document_md") else None
            if only_code and only_code not in d.get("standard_code", ""):
                new_docs.append(d)
                continue
            updated = postprocess_single_doc(d)
            if md_p:
                seen_mds.add(md_p)
            new_docs.append(updated)
            total_processed += 1
        data["documents"] = new_docs
        data["total_clauses"] = sum(x.get("clauses_count", 0) for x in new_docs)
        data["total_2d_tables"] = sum(x.get("tables_count", 0) for x in new_docs)
        mp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"✅ 已完成 {mname} 后处理精修 (文档数: {len(new_docs)}, 总条款: {data['total_clauses']}, HTML表: {data['total_2d_tables']})")

    # 同步推广至早期 Batch 1~4 及 GB 7258 等全库其余 Markdown（安全无损格式/角标/表注/LaTeX 精修）
    if include_legacy:
        legacy_cnt = 0
        for md_p in sorted(REG_ROOT.rglob("*.md")):
            rp = md_p.resolve()
            if rp in seen_mds:
                continue
            if only_code and only_code not in str(md_p):
                continue
            raw_md = md_p.read_text(encoding="utf-8", errors="ignore")
            step1 = strip_toc_and_watermarks(raw_md)
            step2 = normalize_inline_latex_and_tables(step1)
            step3 = fix_text_artifacts(step2)
            if step3 + "\n" != raw_md:
                md_p.write_text(step3 + "\n", encoding="utf-8")
            legacy_cnt += 1
            total_processed += 1
        print(f"✅ 已同步推广至早期 Batch 1~4 及其他法规文档 (共 {legacy_cnt} 份 Markdown)")

    print(f"🎉 全库总计精修完成 {total_processed} 份 Markdown 标准文件！")


if __name__ == "__main__":
    main()
