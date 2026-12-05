"""The rule checkers catch what they claim to (so a green architecture test means something)."""

import ast

from tests.quality._source import ROOT, Module
from tests.quality.test_architecture import FRAMEWORKS, _depth, _reads_environment, _swallows, _violations


def _module(source: str) -> Module:
    return Module(ROOT / "app" / "core" / "example.py", ast.parse(source))


def test_framework_imports_are_detected() -> None:
    module = _module("import sqlalchemy.orm\nfrom fastapi import APIRouter\nfrom decimal import Decimal\n")
    assert _violations(module, FRAMEWORKS) == ["fastapi", "sqlalchemy.orm"]
    assert _violations(_module("from app.db.models import X\n"), {"app.db"}) == ["app.db.models"]
    assert _violations(_module("from app.dbx import X\n"), {"app.db"}) == []


def test_nesting_depth_counts_blocks_not_nested_functions() -> None:
    source = """
def f():
    for a in b:
        if a:
            with c:
                try:
                    pass
                except E:
                    pass
"""
    function = ast.parse(source).body[0]
    assert _depth(function) == 4
    assert _depth(ast.parse("def g():\n    def h():\n        if x:\n            pass\n").body[0]) == 0


def test_swallowed_exceptions_are_detected() -> None:
    handlers = [
        node
        for node in ast.walk(
            ast.parse(
                "try:\n    x()\nexcept Exception:\n    pass\ntry:\n    x()\nexcept ValueError:\n    pass\n"
                "try:\n    x()\nexcept Exception:\n    log()\n"
            )
        )
        if isinstance(node, ast.ExceptHandler)
    ]
    assert [_swallows(handler) for handler in handlers] == [True, False, False]


def test_environment_reads_are_detected_but_string_text_is_not() -> None:
    assert _reads_environment(_module("import os\nvalue = os.environ['X']\n"))
    assert _reads_environment(_module("import os\nvalue = os.getenv('X')\n"))
    assert not _reads_environment(_module("TEXT = 'os.environ.get(\"DRY_RUN\")'\n"))
