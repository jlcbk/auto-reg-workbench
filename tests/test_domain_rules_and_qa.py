"""Executable tests enforcing homologation domain rules, QA bug regressions, and self-evo routing."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ENGINE_DIR = Path(__file__).resolve().parent.parent / "engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import api_server  # noqa: E402
import qa_issue_tracker  # noqa: E402
from build_gonggao_sametype_matrix import (  # noqa: E402
    LEGACY_TO_LATEST_SUBITEM_MAP,
    to_industry_item_label,
)
from domain_types import FU3_KEY_RE  # noqa: E402
from ingest_and_audit_regulations import normalize_substantive_content  # noqa: E402


class TestHomologationDomainRules(unittest.TestCase):
    # Playbook §7.1: Strip '5.' prefix -> industry label 第XX项
    def test_to_industry_item_label_strips_chapter5_prefix(self) -> None:
        self.assertEqual(to_industry_item_label("5.47"), "第47项")
        self.assertEqual(to_industry_item_label("5.47.1"), "第47项(47.1)")
        self.assertEqual(to_industry_item_label("5.A3"), "第A3项")
        self.assertEqual(to_industry_item_label("5.E1.4.2"), "第E1项(E1.4.2)")

    # Playbook §7.2: Dual-version legacy -> latest map completeness & format
    def test_legacy_to_latest_subitem_map_integrity(self) -> None:
        self.assertGreaterEqual(len(LEGACY_TO_LATEST_SUBITEM_MAP), 23)
        for legacy_k, (latest_k, old_std, new_std) in LEGACY_TO_LATEST_SUBITEM_MAP.items():
            self.assertRegex(legacy_k, FU3_KEY_RE)
            self.assertRegex(latest_k, FU3_KEY_RE)
            self.assertNotEqual(legacy_k, latest_k)
            self.assertTrue(old_std and new_std)

    # Playbook §7.3 & BUG-20261119-002/004: Substantive-content normalization ignores year & clause shift
    def test_normalize_substantive_content_filters_year_clause_and_boilerplate_noise(self) -> None:
        old_txt = "按5.3.1规定，本标准中制动性能应符合GB 21670—2008的规定。"
        new_txt = "按4.1.6规定，本文件中制动性能应满足GB 21670—2025的要求。"
        self.assertEqual(
            normalize_substantive_content(old_txt),
            normalize_substantive_content(new_txt),
        )

        # Real technical limit change MUST remain distinct (including decimal Chinese-unit values!)
        tighter = "整车整备质量增大不超过5%。"
        relaxed = "整车整备质量增大不超过8%。"
        self.assertNotEqual(
            normalize_substantive_content(tighter),
            normalize_substantive_content(relaxed),
        )
        # Recurring failure-mode guard: decimal measurements (1.5倍 / 3.5吨) must NOT collapse to CLAUSE_REF
        self.assertNotEqual(
            normalize_substantive_content("顶部抗压载荷为整备质量的1.5倍"),
            normalize_substantive_content("顶部抗压载荷为整备质量的3.0倍"),
        )
        self.assertNotEqual(
            normalize_substantive_content("总质量不超过3.5吨的货车"),
            normalize_substantive_content("总质量不超过4.5吨的货车"),
        )
        # 1-dot clause references after context markers still normalize cleanly
        self.assertEqual(
            normalize_substantive_content("按5.3规定执行"),
            normalize_substantive_content("按4.1规定执行"),
        )

    # QA Bug Tracker & Self-Evo Drills (BUG-20261119-001..005, BUG-20261120-001, BUG-20261121-001..005)
    def test_subsystem_routing_covers_all_regression_and_redteam_cases(self) -> None:
        engine = api_server.KNOWLEDGE_ENGINE
        cases = [
            ("对于静态的座椅强度来说，正面受多少的力？", "seat_restraint_anchorage"),
            ("子午线轮胎295/80R22.5静负荷半径和断面宽是多少", "tire_rim"),
            ("N3类牵引车在GB7258-2017升级到GB7258-2026有哪些新要求？", "gb7258_general_safety"),
            ("换装电子后视镜CMS摄像监视系统需要做哪些实验？", "indirect_vision_cms"),
            ("动力蓄电池包从GB 38031-2020升级到GB 38031-2025和驱动电机GB/T 18488", "nev_battery_motor_safety"),
            ("货车前防钻杠、后下部防护、侧面防护与挡泥板防飞溅轴距加长300mm", "underrun_protection_spray"),
            ("汽车整车信息安全GB 44495、OTA升级GB 44496和EDR黑匣子GB 39732", "cybersecurity_ota_edr"),
            ("乘用车侧面碰撞GB 20071-2025、后碰撞GB 20072-2024、顶部抗压强度GB 26134-2024", "passenger_passive_crash"),
        ]
        for question, expected_bundle in cases:
            if expected_bundle not in api_server.SUBSYSTEM_BUNDLES:
                self.skipTest(f"Optional self_evo bundle {expected_bundle} not loaded")
            matched = engine.detect_matching_subsystems(question)
            self.assertIn(
                expected_bundle,
                matched,
                f"Query {question!r} routed to {matched}, expected {expected_bundle}",
            )

    # QA Tracker auto-probes: FILTER_ENTITY_MISMATCH & EXPLICIT_STD_ZERO_HIT
    def test_qa_auto_probes_detect_filter_mismatch_and_zero_hit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with (
                mock.patch.object(qa_issue_tracker, "OPS_DIR", tmp_path),
                mock.patch.object(qa_issue_tracker, "DOCS_DIR", tmp_path),
                mock.patch.object(qa_issue_tracker, "LEDGER_PATH", tmp_path / "ledger.jsonl"),
                mock.patch.object(qa_issue_tracker, "TRACKER_MD_PATH", tmp_path / "tracker.md"),
            ):
                detected = qa_issue_tracker.auto_detect_and_record_issues(
                    question="N3重型牵引车在GB 7258-2026有什么要求？",
                    filters={"vehicle_category": "SPECIAL_VEHICLE"},
                    evidence={"matched_clauses": [], "matched_fu3_rules": [], "matched_subsystems": []},
                    llm_meta={"mode": "FLAGSHIP_LLM", "reasoning_content": ""},
                    answer_md="常规回答",
                )
                cats = {it["category"] for it in detected}
                self.assertIn("FILTER_ENTITY_MISMATCH", cats)
                self.assertIn("EXPLICIT_STD_ZERO_HIT", cats)


if __name__ == "__main__":
    unittest.main()
