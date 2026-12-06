"""Executable contract tests for engine/domain_types.py and tools/repo_lint.py."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENGINE_DIR = PROJECT_ROOT / "engine"
TOOLS_DIR = PROJECT_ROOT / "tools"
for p in (ENGINE_DIR, TOOLS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import repo_lint  # noqa: E402
from domain_types import (  # noqa: E402
    ChangeType,
    ConflictLevel,
    DraftDiffRecord,
    EditionMetadata,
    LifecycleStage,
    validate_subsystem_bundle,
)


class TestDomainTypesAndRepoLint(unittest.TestCase):
    def test_typed_dataclasses_and_enums(self) -> None:
        meta = EditionMetadata(
            family_code="GB 7258",
            edition_code="2026",
            full_title="机动车运行安全技术条件",
            lifecycle_stage=LifecycleStage.RELEASED_PENDING,
        )
        self.assertEqual(meta.lifecycle_stage.value, "released_pending")

        diff = DraftDiffRecord(
            family_code="GB 17675",
            base_edition_uid="GB 17675::2021",
            target_edition_uid="GB 17675::2025",
            change_type=ChangeType.RELAXED,
            diff_summary="软件版本不影响转向性能允许不同",
            product_conflict_level=ConflictLevel.LOW,
        )
        self.assertEqual(diff.change_type.value, "relaxed")

    def test_validate_subsystem_bundle_rejects_bad_fu3_key(self) -> None:
        bad_bundle = {
            "label_cn": "测试桶",
            "keywords": ["测试"],
            "mandatory_families": ["GB 7258"],
            "fu3_keys": ["47.1"],  # missing '5.' prefix!
            "priority_clauses": [],
            "engineering_playbook": "测试",
        }
        errs = validate_subsystem_bundle("bad_test", bad_bundle)
        self.assertTrue(any("invalid fu3_key" in e for e in errs))

    def test_repo_lint_catches_unsafe_resub_latex_literal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "engine").mkdir()
            bad_py = root / "engine" / "bad_sample.py"
            bad_py.write_text(
                'import re\nx = re.sub("a", r"\\leqslant 5", "a")\n',
                encoding="utf-8",
            )
            errs = repo_lint.check_resub_latex_safety(root)
            self.assertEqual(len(errs), 1)
            self.assertIn("L2 re.sub LaTeX", errs[0])

    def test_repo_lint_catches_duplicate_markdown_docs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "skills").mkdir()
            (root / "docs" / "a.md").write_text("# Same SOP\n", encoding="utf-8")
            (root / "skills" / "b.md").write_text("# Same SOP\n", encoding="utf-8")
            errs = repo_lint.check_duplicate_docs(root)
            self.assertEqual(len(errs), 1)
            self.assertIn("L6 Duplicate Doc", errs[0])

    def test_repo_lint_catches_orphan_yaml_and_sys_path_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "schemas").mkdir()
            (root / "schemas" / "orphan.yaml").write_text("version: '1.0'\n", encoding="utf-8")
            errs_yaml = repo_lint.check_orphan_schema_yamls(root)
            self.assertEqual(len(errs_yaml), 1)
            self.assertIn("L7 Orphan Schema YAML", errs_yaml[0])

            (root / "engine").mkdir()
            (root / "engine" / "bad_mod.py").write_text(
                "import sys\nsys.path.insert(0, '/tmp')\n", encoding="utf-8"
            )
            errs_sys = repo_lint.check_engine_sys_path_mutations(root)
            self.assertEqual(len(errs_sys), 1)
            self.assertIn("L8 sys.path Mutation", errs_sys[0])

    def test_repo_lint_passes_on_current_repo(self) -> None:
        errs = repo_lint.run_all_checks(PROJECT_ROOT, strict_docs=True)
        self.assertEqual(errs, [], f"Repo lint violations: {errs}")


if __name__ == "__main__":
    unittest.main()
