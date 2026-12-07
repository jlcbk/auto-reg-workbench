"""Executable domain ontology, profile schemas, and runtime validators.

Replaces the previously unexecuted YAML specs (schemas/ontology.yaml and
schemas/profiles/*.yaml) with typed Python StrEnums, dataclasses, and
validation checks enforced by CI.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any


class KnowledgeDomain(StrEnum):
    REGULATIONS = "regulations"
    PRODUCTS = "products"
    EVIDENCE = "evidence"
    OPERATIONS = "operations"


class RegulationSubtype(StrEnum):
    TECHNICAL_STANDARD = "technical_standard"
    MINISTRY_REGULATION = "ministry_regulation"
    REGIONAL_POLICY = "regional_policy"
    COMPANION_INTERPRETATION = "companion_interpretation"


class JurisdictionRegion(StrEnum):
    GLOBAL = "GLOBAL"
    CN = "CN"
    CN_LOCAL = "CN_LOCAL"
    EU = "EU"
    US = "US"
    ASEAN = "ASEAN"
    GCC = "GCC"
    AU = "AU"


class Authority(StrEnum):
    SAMR_SAC = "SAMR_SAC"
    MIIT = "MIIT"
    MEE = "MEE"
    MOT = "MOT"
    CNCA = "CNCA"
    MPS = "MPS"
    LOCAL_GOV = "LOCAL_GOV"
    OVERSEAS_REG = "OVERSEAS_REG"


class LifecycleStage(StrEnum):
    DRAFT_WG = "draft_wg"
    DRAFT_CONSULTATION = "draft_consultation"
    DRAFT_EXAMINATION = "draft_examination"
    DRAFT_APPROVAL = "draft_approval"
    RELEASED_PENDING = "released_pending"
    EFFECTIVE = "effective"
    AMENDED = "amended"
    SUPERSEDED = "superseded"


class VehicleCategory(StrEnum):
    M1 = "M1"
    M2 = "M2"
    M3 = "M3"
    N1 = "N1"
    N2 = "N2"
    N3 = "N3"
    O = "O"
    SPECIAL = "SPECIAL"


class PowertrainType(StrEnum):
    ICE = "ICE"
    BEV = "BEV"
    PHEV = "PHEV"
    HEV = "HEV"
    FCV = "FCV"


class SystemDomain(StrEnum):
    GENERAL_ID_DIMENSIONS = "general_id_dimensions"
    DRIVER_VISIBILITY = "driver_visibility"
    LIGHTING_SIGNALING = "lighting_signaling"
    STEERING_SYSTEM = "steering_system"
    BRAKING_SYSTEM = "braking_system"
    BODY_RESTRAINT_EGRESS = "body_restraint_egress"
    NEV_ELECTRIC_SAFETY = "nev_electric_safety"
    ADAS_ICV_EDR = "adas_icv_edr"
    ENERGY_EMISSION_SUBSIDY = "energy_emission_subsidy"


class NormativeModality(StrEnum):
    MUST_SHALL = "must_shall"
    SHOULD = "should"
    MAY = "may"
    PROHIBITION = "prohibition"
    DEFINITION = "definition"


class ChangeType(StrEnum):
    ADDED = "added"
    DELETED = "deleted"
    MODIFIED = "modified"
    TIGHTENED = "tightened"
    RELAXED = "relaxed"
    METHOD_CHANGED = "method_changed"
    SCOPE_EXPANDED = "scope_expanded"
    EDITORIAL = "editorial"


class ConflictLevel(StrEnum):
    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    BLOCKER = "blocker"


class DocRole(StrEnum):
    COMPILATION_EXPLANATION = "compilation_explanation"
    OFFICIAL_GUIDE = "official_guide"
    OFFICIAL_AMENDMENT = "official_amendment"
    LAB_EXECUTION_RULE = "lab_execution_rule"
    INTERNAL_DEPT_BRIEF = "internal_dept_brief"


class CitationRelationType(StrEnum):
    CITES_STANDARD = "cites_standard"
    CITES_REQUIREMENT = "cites_requirement"
    CITES_TEST_METHOD = "cites_test_method"
    SUPERSEDES = "supersedes"
    SAME_TYPE_RULE = "same_type_rule"


class PolicyCategory(StrEnum):
    ROAD_ACCESS = "road_access"
    TAX_EXEMPTION = "tax_exemption"
    CASH_SUBSIDY = "cash_subsidy"
    OPERATION_PERMIT = "operation_permit"
    CREDIT_RULE = "credit_rule"


@dataclass(frozen=True)
class KeyMetric:
    parameter_name: str
    operator: str
    target_value: str | float | int
    unit: str = ""
    condition: str = ""


@dataclass(frozen=True)
class NormativeCitation:
    target_doc: str
    target_clause: str = ""
    citation_context: str = ""


@dataclass(frozen=True)
class EditionMetadata:
    family_code: str
    edition_code: str
    full_title: str
    lifecycle_stage: LifecycleStage
    jurisdiction_region: JurisdictionRegion = JurisdictionRegion.CN
    authority: Authority = Authority.SAMR_SAC
    publish_date: str | None = None
    effective_date_new_type: str | None = None
    effective_date_in_production: str | None = None
    supersedes: tuple[str, ...] = ()
    amends: str | None = None


@dataclass(frozen=True)
class ClauseCard:
    clause_id: str
    chapter_path: tuple[str, ...]
    raw_text: str
    normative_modality: NormativeModality = NormativeModality.MUST_SHALL
    applicable_vehicles: tuple[str, ...] = ()
    applicable_powertrains: tuple[str, ...] = ()
    system_tags: tuple[SystemDomain, ...] = ()
    key_metrics: tuple[KeyMetric, ...] = ()
    normative_citations: tuple[NormativeCitation, ...] = ()
    transition_note: str | None = None


@dataclass(frozen=True)
class DraftDiffRecord:
    family_code: str
    base_edition_uid: str
    target_edition_uid: str
    change_type: ChangeType
    diff_summary: str
    base_clause_id: str | None = None
    target_clause_id: str | None = None
    compile_rationale: str | None = None
    product_conflict_level: ConflictLevel = ConflictLevel.NONE
    product_conflict_detail: str = ""
    feedback_suggestion: str = ""


@dataclass(frozen=True)
class CompanionInterpretation:
    target_family_code: str
    target_edition_code: str
    doc_role: DocRole
    linked_clause_ids: tuple[str, ...]
    topic_title: str
    background_and_intent: str = ""
    execution_scale_detail: str = ""
    test_and_homologation_impact: str = ""
    open_ambiguities: str = ""


@dataclass(frozen=True)
class RegionalPolicyRule:
    policy_title: str
    jurisdiction_region: str
    policy_category: PolicyCategory
    rule_id: str
    administrative_outcome: str
    target_vehicles: tuple[str, ...] = ()
    eligibility_conditions: tuple[KeyMetric, ...] = ()


@dataclass(frozen=True)
class TestReportCard:
    report_number: str
    test_agency: str
    standard_family_code: str
    standard_edition_code: str
    model_code: str
    key_specs: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class QualityAuditScorecard:
    edition: str
    total_clauses: int
    missing_clause_ids: int
    tables_2d_injected: int
    unformatted_formulas: int
    flattened_table_leaks: int
    chapter2_orphan_lines: int
    broken_paren_splits: int
    dangling_superscripts: int

    @classmethod
    def from_audit_dict(cls, d: dict[str, Any]) -> "QualityAuditScorecard":
        return cls(
            edition=str(d["edition"]),
            total_clauses=int(d["total_clauses"]),
            missing_clause_ids=int(d["missing_clause_ids"]),
            tables_2d_injected=int(d["2d_tables_injected"]),
            unformatted_formulas=int(d["unformatted_formulas"]),
            flattened_table_leaks=int(d["flattened_table_leaks"]),
            chapter2_orphan_lines=int(d["chapter2_orphan_lines"]),
            broken_paren_splits=int(d["broken_paren_splits"]),
            dangling_superscripts=int(d["dangling_superscripts"]),
        )

    def defect_violations(self) -> list[str]:
        checks = {
            "missing_clause_ids": self.missing_clause_ids,
            "unformatted_formulas": self.unformatted_formulas,
            "flattened_table_leaks": self.flattened_table_leaks,
            "chapter2_orphan_lines": self.chapter2_orphan_lines,
            "broken_paren_splits": self.broken_paren_splits,
            "dangling_superscripts": self.dangling_superscripts,
        }
        return [f"{k}={v} (must be 0)" for k, v in checks.items() if v != 0]

    @property
    def passed(self) -> bool:
        return not self.defect_violations()


FU3_KEY_RE = re.compile(r"^5\.[A-Z0-9]+(?:\.[A-Z0-9]+)*$")

# 附3内部“同一实验新旧版本并存”映射字典：旧版子项 -> (替代它的最新版子项, 旧版标准号, 最新版标准号)
LEGACY_TO_LATEST_SUBITEM_MAP: dict[str, tuple[str, str, str]] = {
    "5.35.1": ("5.35.2", "GB 11555—2009", "GB 11555—2025"),
    "5.36.1": ("5.36.2", "GB 11555—2009", "GB 11555—2025"),
    "5.42.1": ("5.42.2", "GB 11566—2009", "GB 11566—2024"),
    "5.42.3": ("5.42.4", "GB 20182—2006", "GB 20182—2024"),
    "5.47.2": ("5.47.3", "GB 21670—2008", "GB 21670—2025"),
    "5.48.1.1": ("5.48.1.2", "GB 17675—2021", "GB 17675—2025"),
    "5.48.2.1": ("5.48.2.2", "GB 17675—2021", "GB 17675—2025"),
    "5.48.3.1": ("5.48.3.2", "GB 17675—2021", "GB 17675—2025"),
    "5.74.1": ("5.74.2", "GB 19578—2021", "GB 19578—2024"),
    "5.74.3": ("5.74.4", "GB 20997—2015", "GB 20997—2024"),
    "5.75.1": ("5.75.2", "GB 20071—2006", "GB 20071—2025"),
    "5.76.1": ("5.76.2", "GB 20072—2006", "GB 20072—2024"),
    "5.81.1.2": ("5.81.1.3", "GB 21670—2008", "GB 21670—2025"),
    "5.81.3.1": ("5.81.3.2", "GB 21670—2008", "GB 21670—2025"),
    "5.82.1": ("5.82.2", "GB 21668—2008", "GB 21668—2025"),
    "5.83.1": ("5.83.2", "GB 15740—2006", "GB 15740—2024"),
    "5.A4.1": ("5.A4.2", "GB 25990—2010", "GB 11564—2024"),
    "5.E1.4.1": ("5.E1.4.2", "GB 38031—2020", "GB 38031—2025"),
    "5.E2.1": ("5.E2.2", "GB/T 18488.1/.2—2015", "GB/T 18488—2024"),
    "5.E2.1.1": ("5.E2.2.1", "GB/T 18488.1/.2—2015", "GB/T 18488—2024"),
    "5.E2.1.2": ("5.E2.2.2", "GB/T 18488.1/.2—2015", "GB/T 18488—2024"),
    "5.E7.1": ("5.E7.4", "GB/T 18386—2017", "GB/T 18386.1—2021 / .2—2022"),
    "5.E7.3": ("5.E7.5", "GB/T 19753—2013", "GB/T 19753—2021"),
}
LATEST_SUBITEMS_SET: set[str] = {v[0] for v in LEGACY_TO_LATEST_SUBITEM_MAP.values()}


def to_industry_item_label(lid: str) -> str:
    """将 '5.47.1' 转化为行业通称 '第47项(47.1)'，将 '5.A3' 转化为 '第A3项'。"""
    short_id = re.sub(r"^5\.", "", lid)
    root_id = short_id.split(".")[0]
    if "." in short_id:
        return f"第{root_id}项({short_id})"
    return f"第{root_id}项"


def validate_subsystem_bundle(tag: str, cfg: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(cfg.get("label_cn"), str) or not cfg["label_cn"].strip():
        errors.append(f"{tag}: missing non-empty label_cn")
    kws = cfg.get("keywords")
    if not isinstance(kws, list) or not kws or not all(isinstance(k, str) and k.strip() for k in kws):
        errors.append(f"{tag}: keywords must be a non-empty list of strings")
    if not isinstance(cfg.get("mandatory_families"), list):
        errors.append(f"{tag}: mandatory_families must be a list")
    fu3_keys = cfg.get("fu3_keys")
    if not isinstance(fu3_keys, list):
        errors.append(f"{tag}: fu3_keys must be a list")
    else:
        for fk in fu3_keys:
            if not isinstance(fk, str) or not FU3_KEY_RE.match(fk):
                errors.append(f"{tag}: invalid fu3_key {fk!r} (expected '5.<item>')")
    if not isinstance(cfg.get("priority_clauses"), list):
        errors.append(f"{tag}: priority_clauses must be a list")
    if not isinstance(cfg.get("engineering_playbook"), str) or not cfg["engineering_playbook"].strip():
        errors.append(f"{tag}: missing non-empty engineering_playbook")
    return errors


def validate_db_enums(db_path: Path) -> list[str]:
    """Validate that SQLite rows adhere to the executable domain ontology enums."""
    if not db_path.exists():
        return []
    errors: list[str] = []
    enum_checks: list[tuple[str, str, set[str]]] = [
        (
            "regulation_families.subtype",
            "SELECT DISTINCT subtype FROM regulation_families WHERE subtype IS NOT NULL",
            {e.value for e in RegulationSubtype},
        ),
        (
            "regulation_editions.lifecycle_stage",
            "SELECT DISTINCT lifecycle_stage FROM regulation_editions WHERE lifecycle_stage IS NOT NULL",
            {e.value for e in LifecycleStage},
        ),
        (
            "edition_clause_diffs.change_type",
            "SELECT DISTINCT change_type FROM edition_clause_diffs WHERE change_type IS NOT NULL",
            {e.value for e in ChangeType},
        ),
        (
            "edition_clause_diffs.product_conflict_level",
            "SELECT DISTINCT product_conflict_level FROM edition_clause_diffs WHERE product_conflict_level IS NOT NULL",
            {e.value for e in ConflictLevel},
        ),
        (
            "citation_relations.relation_type",
            "SELECT DISTINCT relation_type FROM citation_relations WHERE relation_type IS NOT NULL",
            {e.value for e in CitationRelationType},
        ),
        (
            "companion_interpretations.doc_role",
            "SELECT DISTINCT doc_role FROM companion_interpretations WHERE doc_role IS NOT NULL",
            {e.value for e in DocRole},
        ),
    ]
    conn = sqlite3.connect(str(db_path))
    try:
        for label, sql, allowed in enum_checks:
            for (val,) in conn.execute(sql).fetchall():
                if val not in allowed:
                    errors.append(f"DB enum violation in {label}: {val!r} not in {sorted(allowed)}")
    finally:
        conn.close()
    return errors
