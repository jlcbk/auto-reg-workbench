#!/usr/bin/env python3
"""
汽车法规认证与技术分析平台 - 核心知识库存储与检索引擎 (SQLite + FTS5)
特点：
1. 零外部重型依赖（仅使用 Python 标准库 sqlite3 / json / pathlib），单文件数据库可随项目直接迁移或供未来 Web 后端直接读取。
2. 原生支持四大实体域（规制/产品/证据/流程）、标准族多阶段草案演进（Edition Stream）、条款级树结构（Clause Tree）、
   伴生解读锚定（Interpretations）、跨标准引用图谱（Citations）以及版本差异对比表（Clause Diffs）。
"""

import argparse
import json
import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_ROOT / "knowledge_base" / "homologation.db"


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

-- 1. 标准/政策族表 (Standard / Policy Family)
CREATE TABLE IF NOT EXISTS regulation_families (
    family_code TEXT PRIMARY KEY,          -- 如 'GB 7258', 'ECE R79', 'BJ-NEV-SUBSIDY'
    title_zh TEXT NOT NULL,
    title_en TEXT,
    subtype TEXT NOT NULL,                 -- technical_standard | ministry_regulation | regional_policy
    jurisdiction_region TEXT NOT NULL,     -- CN | CN-BJ | EU | US ...
    authorities_json TEXT,                 -- JSON 数组: ["SAMR_SAC", "MPS", "MIIT"]
    mandatory INTEGER DEFAULT 1,
    notes TEXT,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- 2. 版本演进流表 (Editions / Draft Stages)
CREATE TABLE IF NOT EXISTS regulation_editions (
    edition_uid TEXT PRIMARY KEY,          -- 如 'GB 7258::2017', 'GB 7258::2026-draft-consultation', 'GB 7258::2026'
    family_code TEXT NOT NULL REFERENCES regulation_families(family_code) ON DELETE CASCADE,
    edition_code TEXT NOT NULL,            -- '2017', '2026-draft-v1', '2026-draft-consultation', '2026'
    full_code TEXT NOT NULL,               -- 'GB 7258-2017', 'GB 7258-2026'
    lifecycle_stage TEXT NOT NULL,         -- draft_wg | draft_consultation | draft_approval | released_pending | effective | superseded
    publish_date TEXT,
    effective_date_new_type TEXT,          -- NT: 新申请型式批准生效日
    effective_date_in_production TEXT,     -- ET: 在产车过渡期截止日
    baseline_edition_uid TEXT,             -- 对比基线版本 UID
    source_file_path TEXT,                 -- 原始文档路径
    compiled_dir_path TEXT,                -- 编译后结构化目录路径
    metadata_json TEXT,
    UNIQUE(family_code, edition_code)
);

-- 3. 原子条款表 (Clauses / Provisions - 支持树状结构与三维坐标)
CREATE TABLE IF NOT EXISTS regulation_clauses (
    clause_uid TEXT PRIMARY KEY,           -- 如 'GB 7258::2026::11.2.10'
    edition_uid TEXT NOT NULL REFERENCES regulation_editions(edition_uid) ON DELETE CASCADE,
    clause_id TEXT NOT NULL,               -- 如 '4.1.1', '11.2.10', '附录A.2'
    parent_clause_id TEXT,                 -- 父级章节号，如 '11.2'
    chapter_path_json TEXT,                -- JSON 数组: ["11 车身及防护装置", "11.2 车门和车窗"]
    raw_text TEXT NOT NULL,                -- 条款完整原文（含 Markdown/HTML 表格）
    normative_modality TEXT,               -- must_shall | should | may | prohibition | definition
    applicable_vehicles_json TEXT,         -- JSON 数组: ["M1", "N1", "乘用车"]
    applicable_powertrains_json TEXT,      -- JSON 数组: ["BEV", "PHEV", "ALL"]
    system_tags_json TEXT,                 -- JSON 数组: ["body_restraint_egress", "nev_electric_safety"]
    key_metrics_json TEXT,                 -- 结构化限值指标列表 JSON
    transition_note TEXT,                  -- 本条款独立过渡期要求
    UNIQUE(edition_uid, clause_id)
);

-- 全文检索虚拟表 (FTS5)
CREATE VIRTUAL TABLE IF NOT EXISTS clauses_fts USING fts5(
    clause_uid UNINDEXED,
    edition_uid UNINDEXED,
    clause_id,
    chapter_path_json,
    raw_text,
    system_tags_json,
     tokenize='unicode61'
);

-- 4. 伴生文件与条款级解读表 (Companion Interpretations: 编制说明 / 官方宣贯 / 内部解读)
CREATE TABLE IF NOT EXISTS companion_interpretations (
    interp_uid TEXT PRIMARY KEY,
    family_code TEXT NOT NULL REFERENCES regulation_families(family_code) ON DELETE CASCADE,
    target_edition_uid TEXT,               -- 关联的版本 UID
    linked_clause_ids_json TEXT NOT NULL,  -- 关联的条款号列表 JSON，如 ["11.2.10", "12.1"]
    doc_role TEXT NOT NULL,                -- compilation_explanation(编制说明) | official_guide(官方解读) | internal_dept_brief(内部解读)
    version_label TEXT,                    -- 解读文件版本标识
    topic_title TEXT NOT NULL,
    background_and_intent TEXT,            -- 修订背景与原因
    execution_scale_detail TEXT,           -- 具体实施尺度与试验操作细节
    homologation_impact TEXT,              -- 对认证/视同/样车的影响
    open_ambiguities TEXT,                 -- 存疑点或可提反馈意见的空间
    source_file_path TEXT
);

-- 5. 版本间条款差异对比表 (Clause-Level Diffs: 如 GB 7258-2017 vs GB 7258-2026)
CREATE TABLE IF NOT EXISTS edition_clause_diffs (
    diff_uid TEXT PRIMARY KEY,
    family_code TEXT NOT NULL,
    base_edition_uid TEXT NOT NULL,        -- 如 'GB 7258::2017'
    target_edition_uid TEXT NOT NULL,      -- 如 'GB 7258::2026' (或某版草案)
    base_clause_id TEXT,                   -- 旧版条款号（新增项可为空）
    target_clause_id TEXT,                 -- 新版条款号（删除项可为空）
    change_type TEXT NOT NULL,             -- added | deleted | tightened | relaxed | method_changed | scope_expanded | editorial
    diff_summary TEXT NOT NULL,            -- 差异核心摘要
    compile_rationale TEXT,                -- 编制说明中的修改理由
    product_conflict_level TEXT,           -- 对我方产品/流程的冲突等级: none | low | medium | high | blocker
    product_conflict_detail TEXT,          -- 具体与哪款产品参数或哪一步认证SOP冲突
    feedback_suggestion TEXT               -- 拟提交给起草组的反馈修改建议与理由
);

-- 6. 跨标准/内部引用关系图谱表 (Citation & Supersession Graph)
CREATE TABLE IF NOT EXISTS citation_relations (
    relation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_clause_uid TEXT NOT NULL,       -- 引用方条款 UID
    target_family_code TEXT NOT NULL,      -- 被引用标准代号 (如 'GB 12676', 'GB 38031', 或自身 'GB 7258')
    target_clause_id TEXT,                 -- 被引用具体条款号
    relation_type TEXT NOT NULL,           -- cites_requirement | cites_test_method | supersedes | same_type_rule
    citation_context TEXT
);

-- 7. 企业产品配置、试验报告与认证SOP卡片表 (Products, Evidence & SOP)
CREATE TABLE IF NOT EXISTS internal_entities (
    entity_uid TEXT PRIMARY KEY,
    domain TEXT NOT NULL,                  -- products | evidence | operations
    subtype TEXT NOT NULL,                 -- model_configuration | type_approval_report | homologation_sop ...
    title TEXT NOT NULL,
    system_tags_json TEXT,
    linked_standards_json TEXT,            -- 关联的标准及年代号列表
    structured_data_json TEXT NOT NULL,    -- 完整结构化参数/实测值/SOP约束 JSON
    source_file_path TEXT,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        # 预注册标杆样板：GB 7258 标准族及其 2017 / 2026 版本槽位
        conn.execute(
            """
            INSERT OR REPLACE INTO regulation_families
            (family_code, title_zh, title_en, subtype, jurisdiction_region, authorities_json, mandatory, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "GB 7258",
                "机动车运行安全技术条件",
                "Technical specifications for safety of power-driven vehicles operating on roads",
                "technical_standard",
                "CN",
                json.dumps(["SAMR_SAC", "MPS", "MIIT", "MOT"], ensure_ascii=False),
                1,
                "中国机动车安全强制性国标顶层母标准（首个标杆样板：2017版 vs 2026版及各阶段草案）",
            ),
        )
        editions = [
            ("GB 7258::2017", "GB 7258", "2017", "GB 7258-2017", "effective", "2017-09-29", "2018-01-01", None),
            ("GB 7258::2026-draft-consultation", "GB 7258", "2026-draft-consultation", "GB 7258-202X(征求意见稿)", "draft_consultation", None, None, "GB 7258::2017"),
            ("GB 7258::2026-draft-approval", "GB 7258", "2026-draft-approval", "GB 7258-202X(报批稿)", "draft_approval", None, None, "GB 7258::2017"),
            ("GB 7258::2026", "GB 7258", "2026", "GB 7258-2026", "released_pending", None, None, "GB 7258::2017"),
        ]
        for ed in editions:
            conn.execute(
                """
                INSERT OR IGNORE INTO regulation_editions
                (edition_uid, family_code, edition_code, full_code, lifecycle_stage, publish_date, effective_date_new_type, baseline_edition_uid)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ed,
            )
        conn.commit()
    print(f"[OK] 数据库已初始化并预载 GB 7258 标准族演进槽位: {db_path}")


def show_status(db_path: Path = DB_PATH) -> None:
    if not db_path.exists():
        print("数据库尚未初始化，请先运行: python3 engine/db.py init")
        return
    with get_connection(db_path) as conn:
        families = conn.execute("SELECT COUNT(*) FROM regulation_families").fetchone()[0]
        editions = conn.execute("SELECT COUNT(*) FROM regulation_editions").fetchone()[0]
        clauses = conn.execute("SELECT COUNT(*) FROM regulation_clauses").fetchone()[0]
        interps = conn.execute("SELECT COUNT(*) FROM companion_interpretations").fetchone()[0]
        diffs = conn.execute("SELECT COUNT(*) FROM edition_clause_diffs").fetchone()[0]
        entities = conn.execute("SELECT COUNT(*) FROM internal_entities").fetchone()[0]

        print("=== 汽车法规认证知识库当前状态 ===")
        print(f"  - 已注册标准/政策族 (Families)     : {families}")
        print(f"  - 已登记版本/草案阶段 (Editions)   : {editions}")
        print(f"  - 已入库结构化条款 (Clauses)       : {clauses}")
        print(f"  - 已挂载编制说明/解读 (Companions) : {interps}")
        print(f"  - 已生成版本差异对比条数 (Diffs)   : {diffs}")
        print(f"  - 已入库产品/报告/SOP卡片 (Internal): {entities}")

        print("\n=== 已登记版本列表 ===")
        for row in conn.execute(
            "SELECT edition_uid, full_code, lifecycle_stage, baseline_edition_uid FROM regulation_editions ORDER BY family_code, edition_code"
        ):
            print(f"  * [{row['edition_uid']}] {row['full_code']} (stage={row['lifecycle_stage']}, baseline={row['baseline_edition_uid']})")


def main() -> None:
    parser = argparse.ArgumentParser(description="汽车法规认证平台核心数据库管理工具")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("init", help="初始化 SQLite 数据库并预载 GB 7258 样板")
    subparsers.add_parser("status", help="查看当前知识库统计状态")

    args = parser.parse_args()
    if args.command == "init":
        init_db()
    elif args.command == "status":
        show_status()


if __name__ == "__main__":
    main()
