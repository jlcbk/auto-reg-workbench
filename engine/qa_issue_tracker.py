#!/usr/bin/env python3
"""
问答过程自动化漏洞捕获、逻辑纠错与闭环追踪引擎 (Automated Q&A Bug, Retrieval Gap & Logic Flaw Tracker)

核心能力：
1. 每次问答 (POST /api/chat) 结束时自动运行 5 大异常探针 (Zero-Click Auto-Telemetry)：
   - 探针 A [EXPLICIT_STD_ZERO_HIT]          : 问题显式点名某标准号（如 GB7258），但检索结果中该标准条文为 0
   - 探针 B [LLM_SELF_REPORTED_GAP]          : 模型在思维链 (reasoning_content) 或正文中自报“缺少原文/未返回全文”
   - 探针 C [FILTER_ENTITY_MISMATCH]         : 网页下拉框选定车型分类与用户提问文本中的具体车型存在冲突
   - 探针 D [EDITION_DIFF_CLAUSE_SHIFT_RISK] : 新老款/换版对比问题中，未严格区分“实质一致(不算变更)”与“实质新增”
   - 探针 E [LLM_API_FALLBACK_OR_ERROR]      : 大模型 API 发生报错降级或超时
2. 支持网页端用户在阅读回答时一键提交人工发现的法规逻辑漏洞或条款串位问题 (POST /api/issues)。
3. 双轨持久化落盘：
   - 结构化机器账本 : knowledge_base/operations/qa_bug_and_logic_ledger.jsonl
   - 可读性追踪看板 : docs/QA_BUG_AND_LOGIC_TRACKER.md (每次新增或状态变更时自动重绘 Markdown 看板)
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OPS_DIR = PROJECT_ROOT / "knowledge_base" / "operations"
DOCS_DIR = PROJECT_ROOT / "docs"
LEDGER_PATH = OPS_DIR / "qa_bug_and_logic_ledger.jsonl"
TRACKER_MD_PATH = DOCS_DIR / "QA_BUG_AND_LOGIC_TRACKER.md"

# 支持带空格或不带空格的标准号提取，如 "GB7258-2026"、"GB 15083"、"JT/T1242"
FLEX_STD_RE = re.compile(
    r"(GB/T|GB/Z|GB|JT/T|GA/T|GA|HJ|QC/T)\s*([0-9]{3,5}(?:\.[0-9]+)?)(?:\s*[-—–]\s*([0-9]{4}))?",
    re.IGNORECASE,
)

INITIAL_HISTORICAL_ISSUES: list[dict[str, Any]] = [
    {
        "issue_id": "BUG-20261119-001",
        "timestamp": "2026-11-19T18:52:00+0800",
        "source": "QA_DIALOGUE_DISCOVERY",
        "category": "CROSS_STD_CO_RETRIEVAL_GAP",
        "severity": "HIGH",
        "status": "FIXED",
        "trigger_question": "对于静态的座椅强度来说，它要求正面受多少的力，或者受到什么样的冲击，必须保持座椅完整和原有功能？",
        "symptom": "单查《GB 15083 汽车座椅》只能看到靠背向后 530 Nm / 向前 373 Nm 力矩和 20g 动态滑车试验，找不到朝正前方的几吨级静态大拉力。",
        "root_cause": "汽车座椅朝正前方的静态极限大拉力定义在《GB 14167—2024 汽车安全带安装固定点》第 5.3~5.4 条（M1 类肩带 13500N + 腰带 13500N + 20倍座椅自重水平向前静拉力 ≈ 31,900N ≈ 3.25吨），跨标准单点检索会遗漏。",
        "fix_action": "在 engine/api_server.py 的 seat_restraint_anchorage 召回桶中将 GB 15083—2019、GB 14167—2024、GB 14166—2024 绑定为强制同查（连坐召回），并写入跨标准工程策略剧本。",
    },
    {
        "issue_id": "BUG-20261119-002",
        "timestamp": "2026-11-19T19:49:30+0800",
        "source": "USER_EXPERT_CORRECTION",
        "category": "EDITION_DIFF_LOGIC_FLAW",
        "severity": "HIGH",
        "status": "FIXED",
        "trigger_question": "新老款区别对比（如《附3》第47.2 vs 47.3项乘用车制动、第48.1.1 vs 48.1.2项转向系）",
        "symptom": "模型在对比新老款时，把仅标准年代号更新（2008→2025）、条款号平移或序号重排、但实质物理要求完全相同的条款也汇报为“新老款差异”。",
        "root_cause": "缺乏“重实质技术条件、轻形式编号”的领域比对约束，机械按文本字面差异或条款号对齐。",
        "fix_action": "1) 在 api_server.py System Prompt 中固化核心铁律第3条（实质要求相同哪怕换了标准号/条款号也归入【🟢 新老款实质一致（不算变更）】）；2) 在 ingest_and_audit_regulations.py 中增加 normalize_substantive_content() 剥离年代号与条款号位移。",
    },
    {
        "issue_id": "BUG-20261119-003",
        "timestamp": "2026-11-19T20:37:43+0800",
        "source": "AUTO_COT_LOG_AUDIT",
        "category": "MISSING_DB_INGESTION_AND_BUNDLE",
        "severity": "CRITICAL",
        "status": "FIXED",
        "trigger_question": "对于N三类的商用牵引车，两桥或者三桥的，它在GB7258-2017升级到GB7258-2026版之后，有哪些新的要求可能会涉及到实验的？",
        "symptom": "deepseek-flash 在思维链 (reasoning_content) 中自报：“关键难点：我没有GB 7258-2026的原文在知识库检索结果中，知识库里只给了GB 30510-2024、JT/T 719-2025”，导致漏答 GB 7258—2026 正文新增的 EBS、三桥前轮盘刹、液力缓速器等核心试验。",
        "root_cause": "1) ingest_and_audit_regulations.py 初期仅扫描了 batch_1~4_manifest.json，漏将早期编译在磁盘上的 GB 7258-2017 (574条) 与 GB 7258-2026 (638条) clauses.json 合流写入 SQLite regulation_clauses 表；2) 问题中的“牵引车”只触发了重型油耗桶，缺少 gb7258_general_safety 专桶。",
        "fix_action": "1) 修改 ingest_and_audit_regulations.py 将 GB 7258—2017/2026 共 1,212 条全文合流入库（全库条文升至 9,429 条）；2) 在 api_server.py 新增第 17 个强制召回桶 gb7258_general_safety，锁定第 15.1/15.2/15.3 章过渡期及核心新增条款。",
    },
    {
        "issue_id": "BUG-20261119-004",
        "timestamp": "2026-11-19T21:18:57+0800",
        "source": "USER_EXPERT_CORRECTION",
        "category": "CLAUSE_RENUMBERING_FALSE_POSITIVE",
        "severity": "HIGH",
        "status": "FIXED",
        "trigger_question": "关于右转弯报警，我好像记得2017版里面也有相关规定，你能再去核实一下吗？",
        "symptom": "在对比 GB 7258—2026 与 2017 时，因按条款号检索 8.6.9，误将 2026 版第 8.6.9 条（总质量≥12000kg货车装备右转弯音响提示装置）当成 2026 版全新增加的要求（同理还有 10.2.1 自动变速器换挡防误操作）。",
        "root_cause": "GB 7258—2017 第 8.6.7 条早已规定“总质量≥12000kg的货车应装备符合标准要求的车辆右转弯音响提示装置且不可关闭”（2019年1月已实施）；2026版因在前面新插入了 8.6.7(数据读取防篡改) 和 8.6.8(新能源OBD读取)，将该条顺延挤到了 8.6.9 并补齐了 GB/T 38694 标准号。只查同条款号而未在旧版全文按实质关键词检索，导致踩中“条款号搬家误判为新增”的陷阱。",
        "fix_action": "对全部候选变更项在 2017 版全文执行“无视条款号的实质内容搜索”，将 8.6.7→8.6.9 右转弯音响提示装置及 10.2.1 N3重卡AMT换挡联锁移入【🟢 新老款实质一致（不算变更）】，并补充了 7.2.6 三桥前轮改盘刹连带触发 7.8.1 储气筒工作气压从 850kPa 升至 ≥1000kPa 的隐藏物理耦合链。",
    },
    {
        "issue_id": "BUG-20261119-005",
        "timestamp": "2026-11-19T20:37:43+0800",
        "source": "AUTO_COT_LOG_AUDIT",
        "category": "FILTER_ENTITY_MISMATCH",
        "severity": "MEDIUM",
        "status": "FIXED",
        "trigger_question": "网页左上角下拉框停留在 SPECIAL_VEHICLE（专项作业车/消防车/改装车），但提问文本问的是“N三类的商用牵引车”。",
        "symptom": "前端分类筛选器与提问文本中的核心车型矛盾，模型不得不花费首段篇幅解释纯牵引车与二类底盘改装专项作业车的区别。",
        "root_cause": "前端下拉框切换后具有状态记忆，用户换问其他车型时容易忘记切回“全车型综合”或对应车型，而后台缺乏自动错位侦测提醒。",
        "fix_action": "在 qa_issue_tracker.py 中上线 FILTER_ENTITY_MISMATCH 自动探针，当检测到下拉框车型与提问文本显式车型冲突时，自动在返回结果与漏洞账本中生成提示。",
    },
]


def ensure_ledger_initialized() -> None:
    """确保 JSONL 漏洞账本与 Markdown 看板文件已初始化并包含历史已修复漏洞。"""
    OPS_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    if not LEDGER_PATH.exists() or LEDGER_PATH.stat().st_size == 0:
        with open(LEDGER_PATH, "w", encoding="utf-8") as f:
            for item in INITIAL_HISTORICAL_ISSUES:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
    render_markdown_tracker()


def load_all_issues() -> list[dict[str, Any]]:
    ensure_ledger_initialized()
    issues: list[dict[str, Any]] = []
    for line in LEDGER_PATH.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s:
            try:
                issues.append(json.loads(s))
            except json.JSONDecodeError:
                continue
    return issues


def save_all_issues(issues: list[dict[str, Any]]) -> None:
    OPS_DIR.mkdir(parents=True, exist_ok=True)
    with open(LEDGER_PATH, "w", encoding="utf-8") as f:
        for item in issues:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    render_markdown_tracker(issues)


def _next_issue_id(issues: list[dict[str, Any]]) -> str:
    today = time.strftime("%Y%m%d")
    prefix = f"BUG-{today}-"
    max_seq = 0
    for it in issues:
        iid = it.get("issue_id", "")
        if iid.startswith(prefix):
            try:
                seq = int(iid.split("-")[-1])
                if seq > max_seq:
                    max_seq = seq
            except ValueError:
                pass
    return f"{prefix}{max_seq + 1:03d}"


def append_issue(
    source: str,
    category: str,
    severity: str,
    trigger_question: str,
    symptom: str,
    root_cause: str,
    fix_action: str = "待排查与修复",
    status: str = "OPEN",
    expert_ground_truth: str = "",
    subsystem_tags: list[str] | None = None,
) -> dict[str, Any]:
    """向 JSONL 账本追加一条新发现的 Bug 或专家真实答案纠偏，并同步刷新 Markdown 追踪看板。"""
    issues = load_all_issues()
    # 防止同一问题同一类别重复刷屏写入（若附带了新的 expert_ground_truth 则更新已有记录）
    for existing in issues:
        if (
            existing.get("category") == category
            and existing.get("trigger_question", "").strip() == trigger_question.strip()
            and existing.get("status") == "OPEN"
        ):
            if expert_ground_truth:
                existing["expert_ground_truth"] = expert_ground_truth
                existing["fix_action"] = f"【已热注入专家真实答案记忆库】{expert_ground_truth}"
                existing["status"] = "HOT_PATCHED"
                if subsystem_tags:
                    existing["subsystem_tags"] = subsystem_tags
                save_all_issues(issues)
            return existing

    if expert_ground_truth and fix_action == "待排查与修复":
        fix_action = f"【已热注入专家真实答案记忆库，同类问题实时生效】{expert_ground_truth}"
        if status == "OPEN":
            status = "HOT_PATCHED"

    new_item = {
        "issue_id": _next_issue_id(issues),
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": source,
        "category": category,
        "severity": severity,
        "status": status,
        "trigger_question": trigger_question,
        "symptom": symptom,
        "root_cause": root_cause,
        "fix_action": fix_action,
        "expert_ground_truth": expert_ground_truth,
        "subsystem_tags": subsystem_tags or [],
    }
    issues.append(new_item)
    save_all_issues(issues)
    return new_item


def match_expert_corrections(question: str, matched_tags: list[str]) -> list[dict[str, Any]]:
    """
    检索所有包含专家真实答案 (expert_ground_truth) 或已修复经验的纠错记录。
    只要新问题命中同一子系统桶 (subsystem_tags) 或包含原问题核心关键词，立即召回并注入 System Prompt！
    """
    issues = load_all_issues()
    q_tokens = set(
        tok
        for tok in re.findall(r"[\u4e00-\u9fff]{2,5}|[A-Za-z0-9./-]{3,}", question)
        if tok not in ("如果", "什么", "哪些", "需要", "实验", "试验", "汽车", "车辆", "标准", "要求", "情况", "对于", "我们")
    )
    matched: list[dict[str, Any]] = []
    for it in reversed(issues):
        gt = (it.get("expert_ground_truth") or "").strip()
        # 既支持显式填写了 expert_ground_truth 的热补丁，也支持历史已修复的权威纠偏
        if not gt and it.get("source") != "USER_EXPERT_CORRECTION":
            continue
        it_tags = set(it.get("subsystem_tags") or [])
        tag_hit = bool(it_tags and it_tags.intersection(matched_tags))
        trig_q = it.get("trigger_question", "") + " " + it.get("symptom", "")
        kw_hits = sum(1 for tok in q_tokens if tok in trig_q)
        if tag_hit or kw_hits >= 2:
            matched.append(it)
        if len(matched) >= 5:
            break
    return matched


def update_issue(issue_id: str, status: str | None = None, fix_action: str | None = None, root_cause: str | None = None) -> dict[str, Any] | None:
    issues = load_all_issues()
    updated = None
    for it in issues:
        if it.get("issue_id") == issue_id:
            if status:
                it["status"] = status
            if fix_action:
                it["fix_action"] = fix_action
            if root_cause:
                it["root_cause"] = root_cause
            updated = it
            break
    if updated:
        save_all_issues(issues)
    return updated


def auto_detect_and_record_issues(
    question: str,
    filters: dict[str, str],
    evidence: dict[str, Any],
    llm_meta: dict[str, Any],
    answer_md: str,
) -> list[dict[str, Any]]:
    """
    在每次问答结束后自动执行 5 项质量与逻辑漏洞探针。
    一旦捕获异常，自动写入 qa_bug_and_logic_ledger.jsonl 并刷新 docs/QA_BUG_AND_LOGIC_TRACKER.md。
    """
    detected: list[dict[str, Any]] = []
    matched_clauses = evidence.get("matched_clauses", [])
    recalled_editions = " ".join(c.get("edition_uid", "") + " " + c.get("full_code", "") for c in matched_clauses)

    # 探针 A：用户显式点名了某个标准号（如 GB7258 / GB 15083），但召回结果中该标准族条文数为 0
    for m in FLEX_STD_RE.finditer(question):
        prefix = m.group(1).upper()
        num = m.group(2)
        norm_family = f"{prefix} {num}"
        if norm_family not in recalled_editions and num not in recalled_editions:
            issue = append_issue(
                source="AUTO_PROBE_RETRIEVAL",
                category="EXPLICIT_STD_ZERO_HIT",
                severity="HIGH",
                trigger_question=question,
                symptom=f"用户提问显式点名标准【{norm_family}】，但本次检索召回的 {len(matched_clauses)} 条法规条文中未包含该标准族任何条文。",
                root_cause=f"可能原因：1) {norm_family} 尚未入库或未写入 regulation_clauses；2) SUBSYSTEM_BUNDLES 关键词未覆盖该问法。",
                fix_action=f"需检查 homologation.db 中 {norm_family} 的入库状态，并在 api_server.py 的 SUBSYSTEM_BUNDLES 中补充对应召回规则。",
                status="OPEN",
            )
            detected.append(issue)

    # 探针 B：模型在思维链 (reasoning_content) 或回答正文中自报“没有原文/未提供全文”
    cot = llm_meta.get("reasoning_content") or ""
    gap_patterns = [
        r"没有\s*(?:GB|JT|GA|HJ)[^，。；\n]{2,20}的?原文",
        r"知识库(?:实际)?(?:提供的|中)?[^，。；\n]{2,20}(?:原文缺失|未提供|未返回|未包含)",
        r"未返回[^，。；\n]{2,25}(?:逐条)?全文",
        r"检索结果中(?:没有|未包含)[^，。；\n]{2,20}",
    ]
    combined_text = cot + "\n" + answer_md[:1500]
    for pat in gap_patterns:
        gm = re.search(pat, combined_text)
        if gm:
            snippet = gm.group(0)
            issue = append_issue(
                source="AUTO_PROBE_COT_AUDIT",
                category="LLM_SELF_REPORTED_GAP",
                severity="HIGH",
                trigger_question=question,
                symptom=f"大模型在推理过程或回答中自报知识库证据缺口：「{snippet}」",
                root_cause=f"命中子系统桶 {[s.get('tag') for s in evidence.get('matched_subsystems', [])]} 未能把问题所需的目标章节条文送入 Prompt 上下文。",
                fix_action="需检查该问题触发的子系统桶 priority_clauses 配置，将缺失条文加入必召回清单。",
                status="OPEN",
            )
            detected.append(issue)
            break

    # 探针 C：前端下拉框车型与提问文本中的具体车型冲突
    vcat = filters.get("vehicle_category", "ALL")
    if vcat == "SPECIAL_VEHICLE" and any(k in question for k in ("牵引车", "半挂牵引", "乘用车", "轿车", "客车")) and not any(k in question for k in ("专项作业", "消防", "改装", "清障", "起重")):
        issue = append_issue(
            source="AUTO_PROBE_UI_MISMATCH",
            category="FILTER_ENTITY_MISMATCH",
            severity="LOW",
            trigger_question=question,
            symptom=f"网页车型下拉框选定为【{vcat} (专项作业车/消防车/改装车)】，但提问文本核心对象为牵引车/乘用车/客车。",
            root_cause="前端下拉框保留了上一轮提问的筛选状态，与本轮提问实体不一致。",
            fix_action="建议在网页端将车型分类切回【全车型综合】或对应车型类别。",
            status="OPEN",
        )
        detected.append(issue)
    elif vcat == "PASSENGER_M1" and any(k in question for k in ("牵引车", "半挂", "重型商用", "货车", "挂车", "N3", "三桥")):
        issue = append_issue(
            source="AUTO_PROBE_UI_MISMATCH",
            category="FILTER_ENTITY_MISMATCH",
            severity="LOW",
            trigger_question=question,
            symptom=f"网页车型下拉框选定为【{vcat} (M1类乘用车)】，但提问文本询问的是商用货车/牵引车/挂车。",
            root_cause="前端下拉框保留了乘用车筛选状态，与本轮商用车提问不一致。",
            fix_action="建议在网页端将车型分类切换为【商用货车/半挂牵引车 (N1/N2/N3类)】或【全车型综合】。",
            status="OPEN",
        )
        detected.append(issue)

    # 探针 D：新老款/版本升级对比问题，检查是否遵循“实质一致(不算变更) vs 实质新增”切分准则
    if any(k in question for k in ("新老款", "升级到", "相比老款", "新旧版", "换版", "2017款", "老款")):
        if not any(k in answer_md for k in ("实质一致", "不算变更", "非实质", "编号搬家", "条款号")):
            issue = append_issue(
                source="AUTO_PROBE_LOGIC_RULE",
                category="EDITION_DIFF_CLAUSE_SHIFT_RISK",
                severity="MEDIUM",
                trigger_question=question,
                symptom="用户询问新老款/标准换版差异，但回答中未显式呈现【新老款实质一致（不算变更）】与【实质新增变更】的甄别分栏。",
                root_cause="模型可能将条款号平移或年代号更新直接混入差异列表，存在“条款号搬家误判为新增实验”风险。",
                fix_action="需核对该子系统桶的 engineering_playbook 是否已预置新老款实质对齐表，并在旧版全文做无视条款号的实质复核。",
                status="OPEN",
            )
            detected.append(issue)

    # 探针 E：API 调用报错降级
    if llm_meta.get("mode") != "FLAGSHIP_LLM":
        issue = append_issue(
            source="AUTO_PROBE_API_HEALTH",
            category="LLM_API_FALLBACK_OR_ERROR",
            severity="HIGH",
            trigger_question=question,
            symptom=f"大模型 API 调用未走旗舰推理，发生降级：{llm_meta.get('fallback_reason', '未知原因')}",
            root_cause="外部 API 超时、网络波动或 Key 配额异常。",
            fix_action="检查 .env 中的 LLM_API_BASE / LLM_API_KEY 状态及网络连通性。",
            status="OPEN",
        )
        detected.append(issue)

    return detected


def render_markdown_tracker(issues: list[dict[str, Any]] | None = None) -> Path:
    """将 JSONL 账本实时渲染为结构化 Markdown 追踪看板 (docs/QA_BUG_AND_LOGIC_TRACKER.md)。"""
    if issues is None:
        issues = []
        if LEDGER_PATH.exists():
            for line in LEDGER_PATH.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    try:
                        issues.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass

    total = len(issues)
    open_cnt = sum(1 for x in issues if x.get("status") != "FIXED")
    fixed_cnt = sum(1 for x in issues if x.get("status") == "FIXED")

    lines = [
        "# 🐛 法规问答系统 Bug、检索缺口与逻辑漏洞自动追踪账本 (Q&A Bug & Logic Flaw Tracker)",
        "",
        f"> **最后自动同步时间**：`{time.strftime('%Y-%m-%d %H:%M:%S')}`  ",
        f"> **账本底层数据文件**：`knowledge_base/operations/qa_bug_and_logic_ledger.jsonl`  ",
        f"> **累计捕获问题总数**：**{total}** 项（🟢 已闭环修复：**{fixed_cnt}** 项 ｜ 🔴 待处理/跟进：**{open_cnt}** 项）",
        "",
        "---",
        "",
        "## 一、 自动化捕获与人工纠错双轨机制说明",
        "",
        "本账本由 `engine/qa_issue_tracker.py` 驱动，通过以下**两条通道**自动收集并追踪系统在对话过程中暴露出的任何检索盲区或法规逻辑漏洞：",
        "1. **后台 5 大探针全自动捕获（Zero-Click Auto-Telemetry）**：每次网页提问（`POST /api/chat`）完成时，后台自动扫描【显式标准零召回 (`EXPLICIT_STD_ZERO_HIT`)】、【模型思维链自报缺原文 (`LLM_SELF_REPORTED_GAP`)】、【前端下拉框与提问车型错位 (`FILTER_ENTITY_MISMATCH`)】、【新老款对比漏做实质一致去噪 (`EDITION_DIFF_CLAUSE_SHIFT_RISK`)】及【API 降级告警】，无需人工干预自动落盘；",
        "2. **专家对话纠错与网页一键标记（Expert Feedback Loop）**：当工程师在提问或核对过程中发现深层法规逻辑漏洞（如条款号顺延误判、跨标准物理耦合遗漏），可在网页回答下方点击 **「🐛 记入漏洞/纠错账本」** 或在对话中指出，系统立即持久化建档并追踪至闭环。",
        "",
        "---",
        "",
        "## 二、 全局漏洞与逻辑纠错总览表",
        "",
        "| 编号 (`issue_id`) | 状态 | 严重度 | 捕获来源 | 漏洞类别 | 触发问题摘要 | 核心根因与修复措施 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for it in reversed(issues):
        status_badge = "🟢 `FIXED`" if it.get("status") == "FIXED" else "🔴 `OPEN`"
        q_short = (it.get("trigger_question") or "").replace("\n", " ")[:42]
        if len(it.get("trigger_question", "")) > 42:
            q_short += "..."
        fix_short = (it.get("fix_action") or "").replace("\n", " ")
        lines.append(
            f"| **{it.get('issue_id')}** | {status_badge} | `{it.get('severity')}` | `{it.get('source')}` | `{it.get('category')}` | {q_short} | {fix_short} |"
        )

    lines.extend(["", "---", "", "## 三、 逐项详细复盘档案（含症状、根因与代码级修复记录）", ""])

    for it in reversed(issues):
        status_icon = "🟢 [已闭环修复 FIXED]" if it.get("status") == "FIXED" else "🔴 [待处理 OPEN]"
        lines.extend(
            [
                f"### {it.get('issue_id')} · {status_icon} (`{it.get('category')}`)",
                f"- **发现时间**：`{it.get('timestamp')}` ｜ **捕获通道**：`{it.get('source')}` ｜ **严重等级**：`{it.get('severity')}`",
                f"- **触发提问**：> {it.get('trigger_question')}",
                f"- **问题症状 (`Symptom`)**：{it.get('symptom')}",
                f"- **深层根因 (`Root Cause`)**：{it.get('root_cause')}",
                f"- **修复与加固措施 (`Fix Action`)**：{it.get('fix_action')}",
                "",
            ]
        )

    TRACKER_MD_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return TRACKER_MD_PATH


if __name__ == "__main__":
    ensure_ledger_initialized()
    print(f"[OK] 漏洞账本已初始化: {LEDGER_PATH}")
    print(f"[OK] Markdown 追踪看板已生成: {TRACKER_MD_PATH}")
