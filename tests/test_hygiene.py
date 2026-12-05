import pathlib
import re

import pytest

from nacha_lint.checks import validate
from nacha_lint.demo import generate_demo
from nacha_lint.html_report import render_html
from nacha_lint.report import render_json, render_text

ROOT = pathlib.Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".ruff_cache", "build", "dist", ".venv", "venv"}
TEXT_SUFFIXES = {".py", ".md", ".toml", ".yml", ".yaml", ".csv", ".ach", ".html", ".txt", ".cfg", ""}
EM_DASH = chr(0x2014)
LOCAL_PATH = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]|[\\/](Users|home)[\\/]")


def text_files():
    for path in sorted(ROOT.rglob("*")):
        if path.is_file() and not (set(path.relative_to(ROOT).parts) & SKIP_DIRS) and not path.name.endswith(".egg-info"):
            if path.suffix in TEXT_SUFFIXES or path.name.startswith("."):
                yield path


FILES = list(text_files())


def test_found_text_files():
    names = {p.name for p in FILES}
    assert {"README.md", "pyproject.toml", "clean.ach", "ci.yml", ".gitattributes"} <= names


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_no_em_dash(path):
    assert EM_DASH not in path.read_text(encoding="utf-8")


def _public_files():
    for sub in ("README.md", "docs", "examples"):
        target = ROOT / sub
        yield from ([target] if target.is_file() else sorted(p for p in target.rglob("*") if p.suffix != ".png"))


@pytest.mark.parametrize("path", list(_public_files()), ids=lambda p: p.relative_to(ROOT).as_posix())
def test_no_local_paths_in_public_files(path):
    assert not LOCAL_PATH.search(path.read_text(encoding="utf-8"))


def _generated_outputs():
    files = generate_demo()
    for name in ("clean.ach", "broken-totals.ach", "broken-entries.ach"):
        report = validate(files[name], name=name)
        yield f"{name}.txt", render_text(report)
        yield f"{name}.json", render_json(report)
        yield f"{name}.html", render_html(report)
    yield from files.items()


@pytest.mark.parametrize(
    ("name", "content"), list(_generated_outputs()), ids=lambda v: v if isinstance(v, str) and len(v) < 40 else ""
)
def test_no_local_paths_or_em_dash_in_generated_outputs(name, content):
    assert not LOCAL_PATH.search(content), name
    assert EM_DASH not in content


def test_local_path_regex_catches_examples():
    for bad in ["C:\\x", "d:/data", "/Users/someone", "\\home\\x"]:
        assert LOCAL_PATH.search(bad)
    for ok in ["https://example.org/a", "ratio 1:2", "line 5:12"]:
        assert not LOCAL_PATH.search(ok)


def test_no_builtin_hash_seeding_and_seeded_rngs_only():
    pattern_hash = re.compile(r"(?<![\w.])" + "hash" + r"\(")
    for path in sorted((ROOT / "src").rglob("*.py")) + sorted((ROOT / "tests").glob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert not pattern_hash.search(text), path.name
        assert "random." + "seed(" not in text
        for call in re.findall(r"random\.Random\(([^)]*)\)", text):
            assert call.strip() in ("SEED",) or call.strip().isdigit(), (path.name, call)


def test_seed_is_an_int():
    from nacha_lint.demo import SEED

    assert isinstance(SEED, int)


def test_pyproject_basics():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'nacha-lint = "nacha_lint.cli:main"' in text
    assert 'requires-python = ">=3.11"' in text
    assert 'pythonpath = ["src"]' in text
    assert "-q" not in text
    assert "dependencies = []" in text


def test_ci_matrix():
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for token in [
        "ubuntu-latest",
        "windows-latest",
        '"3.11"',
        '"3.14"',
        "actions/checkout@v7",
        "actions/setup-python@v7",
        "contents: read",
        "ruff check .",
        "pytest",
    ]:
        assert token in text


def test_license():
    assert "Copyright (c) 2026 chasebuilds" in (ROOT / "LICENSE").read_text(encoding="utf-8")


def test_gitattributes():
    text = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "* text=auto eol=lf" in text and "*.png binary" in text and "*.ach text eol=lf" in text


def test_runtime_is_stdlib_only():
    allowed = {
        "argparse",
        "csv",
        "dataclasses",
        "datetime",
        "decimal",
        "html",
        "io",
        "json",
        "pathlib",
        "random",
        "re",
        "sys",
        "tomllib",
        "nacha_lint",
        "__future__",
    }
    for path in (ROOT / "src" / "nacha_lint").glob("*.py"):
        for mod in re.findall(r"^\s*(?:from|import) ([\w]+)", path.read_text(encoding="utf-8"), flags=re.M):
            assert mod in allowed, (path.name, mod)
