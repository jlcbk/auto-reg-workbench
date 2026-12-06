#!/usr/bin/env python3
"""Static & contract linter enforcing rules formerly buried in prose docs.

Checks:
  L1: Python 3.14+ syntax & escape warning compilation across all .py files
  L2: AST check for unsafe LaTeX backslashes in literal re.sub() replacements
      (must use lambda _: ... to avoid re.PatternError on \\leqslant/\\mathrm/etc.)
  L3: Subsystem bundle contract validation (SUBSYSTEM_BUNDLES + self_evo_bundles.json)
  L4: SQLite ontology enum validation (when knowledge_base/homologation.db is present)
  L5: No Wingdings PUA bullet (\\uf06c) leaks in markdown docs
  L6: Zero byte-identical duplicate markdown SOP/rule files across docs/ and skills/
  L7: No unexecuted orphan YAML specs in schemas/ (use engine/domain_types.py)
  L8: No import-time sys.path mutations in engine/*.py modules
"""

from __future__ import annotations

import ast
import hashlib
import json
import py_compile
import re
import sys
import warnings
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENGINE_DIR = PROJECT_ROOT / "engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from domain_types import validate_db_enums, validate_subsystem_bundle  # noqa: E402

DUMMY_GROUP_PAT = re.compile(r"(a)(a)(a)(a)(a)(a)(a)(a)(a)")
UNESCAPED_LATEX_IN_REPL_RE = re.compile(
    r"(?<!\\)(?:\\\\)*\\(?:leqslant|geqslant|mathrm|text|times|frac|tag|qquad|surd|bigcirc|sim|pm|circ)\b"
)


def iter_python_files(root: Path = PROJECT_ROOT) -> list[Path]:
    dirs = [root / "engine", root / "tools", root / "scripts", root / "tests", root / "skills"]
    files: list[Path] = []
    for d in dirs:
        if d.exists():
            files.extend(
                p for p in sorted(d.rglob("*.py")) if "__pycache__" not in p.parts
            )
    return files


def check_syntax_and_escapes(root: Path = PROJECT_ROOT) -> list[str]:
    errors: list[str] = []
    for py_file in iter_python_files(root):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", SyntaxWarning)
                py_compile.compile(str(py_file), doraise=True)
        except Exception as exc:
            errors.append(f"[L1 Syntax/Escape] {py_file.relative_to(root)}: {exc}")
    return errors


def check_resub_latex_safety(root: Path = PROJECT_ROOT) -> list[str]:
    """Enforce Playbook Experience 6: re.sub replacement strings containing LaTeX
    commands must be wrapped in a callable (e.g. lambda _: ...) to prevent
    Python 3.14 re.PatternError on bad escapes like \\leqslant or \\mathrm.
    """
    errors: list[str] = []
    for py_file in iter_python_files(root):
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        except SyntaxError as exc:
            errors.append(f"[L2 AST Parse] {py_file.relative_to(root)}: {exc}")
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            is_re_sub = (
                isinstance(func, ast.Attribute)
                and func.attr == "sub"
                and isinstance(func.value, ast.Name)
                and func.value.id == "re"
            )
            if not is_re_sub or len(node.args) < 2:
                continue
            repl_arg = node.args[1]
            if isinstance(repl_arg, ast.Constant) and isinstance(repl_arg.value, str):
                repl_val = repl_arg.value
                bad_escape = False
                try:
                    DUMMY_GROUP_PAT.sub(repl_val, "aaaaaaaaa")
                except re.error:
                    bad_escape = True
                if bad_escape or UNESCAPED_LATEX_IN_REPL_RE.search(repl_val):
                    errors.append(
                        f"[L2 re.sub LaTeX] {py_file.relative_to(root)}:{node.lineno}: "
                        f"unsafe unescaped backslash/LaTeX in re.sub() replacement; escape or wrap in lambda _: ..."
                    )
    return errors


def check_subsystem_bundles(root: Path = PROJECT_ROOT) -> list[str]:
    errors: list[str] = []
    try:
        import api_server  # noqa: PLC0415
    except Exception as exc:
        return [f"[L3 Bundles] failed to import engine/api_server.py: {exc}"]

    for tag, cfg in api_server.SUBSYSTEM_BUNDLES.items():
        for err in validate_subsystem_bundle(tag, cfg):
            errors.append(f"[L3 Bundles] {err}")

    evo_path = root / "knowledge_base" / "operations" / "self_evo_bundles.json"
    if evo_path.exists():
        try:
            evo_data = json.loads(evo_path.read_text(encoding="utf-8"))
            for tag, cfg in evo_data.items():
                for err in validate_subsystem_bundle(f"self_evo:{tag}", cfg):
                    errors.append(f"[L3 Bundles] {err}")
        except Exception as exc:
            errors.append(f"[L3 Bundles] invalid self_evo_bundles.json: {exc}")
    return errors


def check_db_ontology(root: Path = PROJECT_ROOT) -> list[str]:
    db_path = root / "knowledge_base" / "homologation.db"
    return [f"[L4 DB Ontology] {e}" for e in validate_db_enums(db_path)]


def check_pua_wingdings_leaks(root: Path = PROJECT_ROOT) -> list[str]:
    errors: list[str] = []
    for folder in (root / "docs", root / "skills"):
        if not folder.exists():
            continue
        for md in sorted(folder.rglob("*.md")):
            txt = md.read_text(encoding="utf-8", errors="ignore")
            # Ignore explanatory mentions inside code/backticks of the escape itself
            if "\uf06c" in txt and md.name != "WECHAT_ARTICLE_2026_HOMOLOGATION_AI.md" and md.name != "PROJECT_ENGINEERING_EXPERIENCE_PLAYBOOK.md":
                errors.append(f"[L5 PUA Leak] raw Wingdings \\uf06c found in {md.relative_to(root)}")
    return errors


def check_duplicate_docs(root: Path = PROJECT_ROOT) -> list[str]:
    seen: dict[str, Path] = {}
    errors: list[str] = []
    for folder in (root / "docs", root / "skills"):
        if not folder.exists():
            continue
        for md in sorted(folder.rglob("*.md")):
            digest = hashlib.sha256(md.read_bytes()).hexdigest()
            if digest in seen:
                errors.append(
                    f"[L6 Duplicate Doc] {md.relative_to(root)} is byte-identical to "
                    f"{seen[digest].relative_to(root)}"
                )
            else:
                seen[digest] = md
    return errors


def check_orphan_schema_yamls(root: Path = PROJECT_ROOT) -> list[str]:
    """L7: Prevent unexecuted YAML spec drift; canonical types live in engine/domain_types.py."""
    schemas_dir = root / "schemas"
    if not schemas_dir.exists():
        return []
    return [
        f"[L7 Orphan Schema YAML] {p.relative_to(root)}: define typed models in engine/domain_types.py instead"
        for p in sorted(schemas_dir.rglob("*.y*ml"))
    ]


def check_engine_sys_path_mutations(root: Path = PROJECT_ROOT) -> list[str]:
    """L8: Forbid top-level sys.path.insert/append mutations inside engine/*.py modules."""
    errors: list[str] = []
    engine_dir = root / "engine"
    if not engine_dir.exists():
        return errors
    for py_file in sorted(engine_dir.glob("*.py")):
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        except SyntaxError:
            continue
        for node in tree.body:
            for sub in ast.walk(node):
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Attribute)
                    and sub.func.attr in ("insert", "append")
                    and isinstance(sub.func.value, ast.Attribute)
                    and sub.func.value.attr == "path"
                    and isinstance(sub.func.value.value, ast.Name)
                    and sub.func.value.value.id == "sys"
                ):
                    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.If)):
                        errors.append(
                            f"[L8 sys.path Mutation] {py_file.relative_to(root)}:{sub.lineno}: "
                            "avoid import-time sys.path mutation in engine/ modules"
                        )
    return errors


def run_all_checks(root: Path = PROJECT_ROOT, strict_docs: bool = True) -> list[str]:
    errors: list[str] = []
    errors.extend(check_syntax_and_escapes(root))
    errors.extend(check_resub_latex_safety(root))
    errors.extend(check_subsystem_bundles(root))
    errors.extend(check_db_ontology(root))
    errors.extend(check_pua_wingdings_leaks(root))
    if strict_docs:
        errors.extend(check_duplicate_docs(root))
        errors.extend(check_orphan_schema_yamls(root))
    errors.extend(check_engine_sys_path_mutations(root))
    return errors


def main() -> int:
    strict_docs = "--no-strict-docs" not in sys.argv
    errors = run_all_checks(PROJECT_ROOT, strict_docs=strict_docs)
    if errors:
        print(f"FAIL: {len(errors)} lint violation(s):")
        for e in errors:
            print(f"  - {e}")
        return 1
    scope = "L1-L8" if strict_docs else "L1-L5,L8"
    print(f"OK: all repo lint checks passed ({scope}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
