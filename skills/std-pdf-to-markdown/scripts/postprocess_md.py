#!/usr/bin/env python3
r"""
独立 V2 国标 Markdown 精修引擎 (Standalone Post-OCR Markdown Cleaner — D01~D12 全固化)

零外部项目依赖，纯标准库，支持对 OXR / MinerU 产出的标准 Markdown 执行全套出版级精修：
- D02: HTML 表格内与普通行内 $...$ 公式清爽工程化；
- D06: 表格与标引序号说明变量下标 <sub> + GB/T 1.1 表脚注上下文识别 <sup>；
- D07: 清洗 \surd->√ / \bigcirc->○ / \sim->～ / \mathrm Hz->Hz / \text‰->‰ 等裸 LaTeX；
- D09: 全字母 a~z 表脚注（含数字末尾及表外独立表注行）统一为 <sup>；
- D10: 表底跨列合并长注释外提至 </table> 下方整行换行展示并自动去重；
- D11: 数字页底脚注 ^7) / [^26]: 规范化 + 1~4 级与附录子节标题严格分级（长正文误标 # 剥离）；
- D12: 三重 $$ \tag{...}\n$$、双层嵌套 $$\n\n$$ 与相邻双公式分隔符安全修复。
"""

from __future__ import annotations

import re

WATERMARK_LINE_RES = [
    re.compile(r"^.*使用方[:：].*$"),
    re.compile(r"^.*仅供使用方内部使用.*$"),
    re.compile(r"^.*水印制作[:：].*$"),
    re.compile(r"^.*(?:库七七|学兔兔|标准分享网|www\.kqqw\.com|www\.bzfxw\.com).*$", re.I),
    re.compile(r"^#\s*(?:GB/T|GB|JT/T|GA|HJ|QC/T|ISO|IEC)\s*[0-9.]+[-—–][0-9]{4}\s*$"),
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
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"\{([^{}]+)\}", r"\1", s)
    return s


def fix_text_artifacts(s: str) -> str:
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def latex_to_clean_engineering_text(expr: str) -> str:
    s = expr.strip()
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"\\(?:mathrm|text|mathbf|mathit|rm|bf|it|operatorname|mathsf)\s*\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\(?:left|right)\b", "", s)
    s = re.sub(r"\^\s*\{?\s*\\circ\s*\}?\s*C\b", "℃", s)
    s = re.sub(r"\^\s*\{?\s*\\circ\s*\}?", "°", s)

    prev = None
    while prev != s:
        prev = s

        def _rep_frac(m: re.Match) -> str:
            num = _unwrap_braces(m.group(1)).strip()
            den = _unwrap_braces(m.group(2)).strip()
            num = re.sub(r"([A-Za-z0-9])\^2\b", r"\1²", num)
            num = re.sub(r"([A-Za-z0-9])\^3\b", r"\1³", num)
            den = re.sub(r"([A-Za-z0-9])\^2\b", r"\1²", den)
            den = re.sub(r"([A-Za-z0-9])\^3\b", r"\1³", den)
            return f"({num}/{den})"

        s = re.sub(r"\\frac\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", _rep_frac, s)

    for pat, repl in LATEX_SYMBOL_MAP:
        s = re.sub(pat, repl, s)

    s = re.sub(r"\b([MNO])\s*_\s*\{?\s*([1-4])\s*\}?", r"\1\2", s)
    s = re.sub(r"\^\s*\{\s*([0-9+-]{1,3})\s*\}", lambda m: m.group(1).translate(SUP_MAP), s)
    s = re.sub(r"\^\s*([23])\b", lambda m: m.group(1).translate(SUP_MAP), s)
    s = re.sub(r"_\s*\{\s*([A-Za-z0-9,./+-]{1,8})\s*\}", r"_\1", s)

    s = _unwrap_braces(s)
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
    declared_notes: set[str] = set()
    tr_list = list(re.finditer(r"<tr\b[^>]*>[\s\S]*?</tr>", table_html, flags=re.IGNORECASE))
    footnote_tr_spans: set[tuple[int, int]] = set()
    for tr_m in tr_list[-6:]:
        tr_txt = tr_m.group(0)
        tr_norm = re.sub(r"<sup>\s*([a-z])\s*</sup>", r"\1", tr_txt, flags=re.IGNORECASE)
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

    def _transform_cell_text(text: str, is_footnote_row: bool) -> str:
        text = re.sub(
            r"(?<![A-Za-z0-9_])([A-Za-z]{1,3})_([A-Za-z0-9]{1,4})(?![A-Za-z0-9_])",
            r"\1<sub>\2</sub>",
            text,
        )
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
            out_lines = []
            for ln in text.splitlines():
                m_lead = re.match(rf"^(\s*)\^?([{note_chars}])(?:\s+|(?=[\u4e00-\u9fff]))(.*)$", ln)
                if m_lead and not re.match(r"^\s*[a-z][）\)]", ln):
                    out_lines.append(f"{m_lead.group(1)}<sup>{m_lead.group(2)}</sup> {m_lead.group(3)}")
                else:
                    out_lines.append(ln)
            return "\n".join(out_lines)

        def _rep_sup(m: re.Match) -> str:
            prefix, letters = m.group(1), m.group(2)
            if len(set(letters)) != len(letters):
                return m.group(0)
            return f"{prefix}<sup>{','.join(letters)}</sup>"

        return re.sub(rf"([\u4e00-\u9fff）\)0-9])([{note_chars}]{{1,3}})(?=$|[\s，。；、,.;:/（\(])", _rep_sup, text)

    def _process_tr(tr_m: re.Match) -> str:
        is_fn = tr_m.span() in footnote_tr_spans
        parts = re.split(r"(<[^>]+>)", tr_m.group(0))
        for idx in range(0, len(parts), 2):
            if parts[idx]:
                parts[idx] = _transform_cell_text(parts[idx], is_footnote_row=is_fn)
        return "".join(parts)

    return re.sub(r"<tr\b[^>]*>[\s\S]*?</tr>", _process_tr, table_html, flags=re.IGNORECASE)


def lift_table_bottom_notes_outside(table_html: str) -> tuple[str, list[str]]:
    trs = list(re.finditer(r"<tr\b[^>]*>[\s\S]*?</tr>", table_html, flags=re.IGNORECASE))
    if len(trs) < 2:
        return table_html, []

    lifted_lines: list[str] = []
    cut_from_idx = len(trs)
    for idx in range(len(trs) - 1, max(0, len(trs) - 4), -1):
        tds = re.findall(r"<td\b([^>]*)>([\s\S]*?)</td>", trs[idx].group(0), flags=re.IGNORECASE)
        if len(tds) != 1:
            break
        attrs, inner = tds[0]
        m_cs = re.search(r'colspan\s*=\s*"?(\d+)"?', attrs, flags=re.IGNORECASE)
        if not m_cs or int(m_cs.group(1)) < 2:
            break
        inner_clean = inner.strip()
        if not re.match(r"^(?:注\s*\d*\s*[：:]|<sup>[a-z]</sup>)", inner_clean, flags=re.IGNORECASE):
            break

        normalized = re.sub(r"<br\s*/?>", "\n", inner_clean, flags=re.IGNORECASE)
        normalized = re.sub(r"(?<!^)(?<!\n)\s*(<sup>[a-z]</sup>)", r"\n\1", normalized)
        normalized = re.sub(r"(?<!^)(?<!\n)\s*(注\s*\d*\s*[：:])", r"\n\1", normalized)
        chunk_lines = [ln.strip() for ln in normalized.splitlines() if ln.strip()]
        lifted_lines = chunk_lines + lifted_lines
        cut_from_idx = idx

    if not lifted_lines:
        return table_html, []

    new_table = table_html[: trs[cut_from_idx].start()] + table_html[trs[-1].end() :]
    return new_table, lifted_lines


def strip_toc_and_watermarks(md: str) -> str:
    lines = md.splitlines()
    cleaned_lines: list[str] = []
    in_toc = False
    for ln in lines:
        s = ln.strip()
        if any(pat.match(s) for pat in WATERMARK_LINE_RES):
            continue
        if re.match(r"^#*\s*目\s*次\s*$", s):
            in_toc = True
            continue
        if in_toc:
            if re.match(r"^#*\s*(?:前\s*言|引\s*言|1\s+范\s*围)\s*$", s):
                in_toc = False
            elif re.search(r"[…⋯·•\.]{3,}|\d+\s*$", s) or len(s) < 35:
                continue
            else:
                in_toc = False
        cleaned_lines.append(ln)
    return "\n".join(cleaned_lines)


def normalize_inline_latex_and_tables(md: str) -> str:
    def _clean_table_block(m: re.Match) -> str:
        tb = m.group(0)
        tb = re.sub(r"\$\$([^$]+?)\$\$", lambda x: latex_to_clean_engineering_text(x.group(1)), tb)
        tb = re.sub(r"\$([^$\n]+?)\$", lambda x: latex_to_clean_engineering_text(x.group(1)), tb)
        tb = restore_html_table_subscripts_and_footnotes(tb)
        tb, lifted_notes = lift_table_bottom_notes_outside(tb)
        if lifted_notes:
            return tb + "\n\n" + "\n".join(f"> {ln}" for ln in lifted_notes)
        return tb

    md = re.sub(r"<table[\s\S]*?</table>", _clean_table_block, md, flags=re.IGNORECASE)

    # 去重 OXR 在 </table> 下方重复输出的纯文本表注
    lines = md.splitlines()
    out: list[str] = []
    recent_lifted_norm: set[str] = set()
    in_lifted = False
    after_budget = 0
    for ln in lines:
        s = ln.strip()
        if s.startswith("> ") and re.match(r"^>\s*(?:注\s*\d*\s*[：:]|<sup>[a-z]</sup>)", s):
            in_lifted = True
            after_budget = 18
            body = re.sub(r"^(?:注\s*\d*\s*[：:]|<sup>[a-z]</sup>)\s*", "", s[2:])
            norm = re.sub(r"<[^>]+>|[\s，。；：、（）\(\)\-]", "", body)
            if len(norm) >= 8:
                recent_lifted_norm.add(norm[:24])
            out.append(ln)
            continue
        if in_lifted and s == "":
            out.append(ln)
            continue
        in_lifted = False
        if after_budget > 0:
            if s == "":
                out.append(ln)
                continue
            after_budget -= 1
            stripped_lead = re.sub(r"^(?:<sup>[a-z]</sup>|[a-z])\s+", "", s)
            norm = re.sub(r"<[^>]+>|[\s，。；：、（）\(\)\-]", "", stripped_lead)
            if len(norm) >= 8 and any(norm[:16] in ref or ref[:16] in norm for ref in recent_lifted_norm):
                continue
            if re.match(r"^#{1,5}\s+|^\d+\.\d+", s):
                after_budget = 0
                recent_lifted_norm.clear()
        out.append(ln)
    md = "\n".join(out)

    md = re.sub(r"\s*\\sim\s*", "～", md)

    # 修复三重 $$ \tag{...}\n$$、相邻双公式与真嵌套双层 $$
    md = re.sub(r"(?m)^\$\$\s*(\\tag\{[^}]+\})\s*\n\$\$\s*$", r"\1\n$$", md)
    md = re.sub(r"(?m)^\$\$\s*(\\tag\{[^}]+\})\s*$", r"\1\n$$", md)
    md = re.sub(
        r"(?m)^([^\n$]*(?:\\tag\{[^}]+\}|\\qquad)[^\n$]*)\n\$\$\n([^\n$]*(?:\\frac|=|\\times|\\sum|\\int|\\sqrt|\\tag\{|\\qquad)[^\n$]*)$",
        r"\1\n$$\n\n$$\n\2",
        md,
    )
    prev_md = None
    while prev_md != md:
        prev_md = md
        md = re.sub(r"(?m)^\$\$\s*\n+\$\$\s*\n([^\n$][^$]*?)\n\$\$\s*\n+\$\$\s*$", r"$$\n\1\n$$", md)

    # 保护块级公式 $$...$$
    block_placeholders: list[str] = []

    def _stash_block(m: re.Match) -> str:
        inner = re.sub(r"\{\{([^{}]+)\}\}", r"{\1}", m.group(1).strip())
        idx = len(block_placeholders)
        block_placeholders.append(f"$$\n{inner}\n$$")
        return f"__BLOCK_FORMULA_{idx}__"

    md = re.sub(r"\$\$([\s\S]*?)\$\$", _stash_block, md)

    def _clean_inline(m: re.Match) -> str:
        raw_expr = m.group(1)
        if re.search(r"\\(?:sqrt|sum|int|begin|lim|prod|log|ln|sin|cos|tan)\b", raw_expr):
            cleaned = re.sub(r"\{\{([^{}]+)\}\}", r"{\1}", raw_expr.strip())
            return f"${cleaned}$"
        return latex_to_clean_engineering_text(raw_expr)

    md = re.sub(r"\$([^$\n]+?)\$", _clean_inline, md)

    protected_pat = re.compile(r"(__BLOCK_FORMULA_\d+__|<[^>]+>|!?\[[^\]]*\]\([^\)]+\)|`[^`]+`|https?://\S+|\$[^$\n]+\$)")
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
        (r"\\(?:mathrm|text|textrm|mathbf)\s+(?=[A-Za-z‰℃°%])", ""),
        (r"\\(?:mathrm|text|textrm|mathbf)(?=[‰℃°%])", ""),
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
            seg = re.sub(r"(?m)^(\s*)\^([a-z])(?:\s+|(?=[\u4e00-\u9fff]))", r"\1<sup>\2</sup> ", seg)
            seg = re.sub(r"([\u4e00-\u9fff）\)0-9])\^([a-z])(?![A-Za-z0-9])", r"\1<sup>\2</sup>", seg)
            seg = re.sub(r"(?m)^\[\^\d+\]:\s*(\d{1,2})[）\)]\s*(.*)$", r"> <sup>\1)</sup> \2", seg)
            seg = re.sub(r"(?m)^\[\^(\d{1,2})\]:\s*(.*)$", r"> <sup>\1)</sup> \2", seg)
            seg = re.sub(r"\^(\d{1,2})[）\)]", r"<sup>\1)</sup>", seg)
            segs[i] = seg
    md = "".join(segs)

    for idx, formula_str in enumerate(block_placeholders):
        md = md.replace(f"__BLOCK_FORMULA_{idx}__", formula_str)
    return md


def normalize_heading_hierarchy(md: str, fallback_title: str = "") -> str:
    out_lines: list[str] = []
    first_h1_seen = False
    for ln in md.splitlines():
        s = ln.strip()
        if not first_h1_seen and s.startswith("# "):
            first_h1_seen = True
            if ("使用方" in s or len(s) > 90) and fallback_title:
                out_lines.append(f"# {fallback_title}")
            else:
                out_lines.append(ln)
            continue

        m = re.match(r"^#{1,5}\s+((?:前\s*言|引\s*言|参考文献|附录\s*[A-Z].*)|((?:[A-Z]\.|\d+\.)*\d+)\s+(.*))$", s)
        if m:
            special, num_id, rest = m.group(1), m.group(2), m.group(3)
            if num_id:
                depth = num_id.count(".")
                if depth >= 2 and (len(rest) > 38 or "。" in rest or "；" in rest):
                    out_lines.append(f"{num_id} {rest}".strip())
                else:
                    hashes = "##" if depth == 0 else ("###" if depth == 1 else ("####" if depth == 2 else "#####"))
                    out_lines.append(f"{hashes} {num_id} {rest}".strip())
            else:
                out_lines.append(f"## {re.sub(r'\s+', ' ', special).strip()}")
        else:
            out_lines.append(ln)
    return fix_text_artifacts("\n".join(out_lines))


def postprocess_markdown(raw_md: str, fallback_title: str = "") -> str:
    """独立全套 V2 精修入口（D01~D12）。"""
    s1 = strip_toc_and_watermarks(raw_md)
    s2 = normalize_inline_latex_and_tables(s1)
    s3 = normalize_heading_hierarchy(s2, fallback_title=fallback_title)
    if fallback_title and not s3.lstrip().startswith("# "):
        s3 = f"# {fallback_title}\n\n{s3}"
    return s3 + "\n"
