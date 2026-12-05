"""Helpers that parse the project's Python sources once."""

import ast
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRODUCT_PACKAGES = ("app", "dashboard")
ALL_PACKAGES = (*PRODUCT_PACKAGES, "scripts")


@dataclass(frozen=True)
class Module:
    """A parsed source file."""

    path: Path
    tree: ast.Module

    @property
    def rel(self) -> str:
        """Path relative to the project root, with forward slashes."""
        return self.path.relative_to(ROOT).as_posix()

    def imports(self) -> set[str]:
        """Every absolute module name imported (`import a.b` and `from a.b import c` both give `a.b`)."""
        names: set[str] = set()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                names.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names.add(node.module)
        return names


@cache
def modules(*packages: str) -> tuple[Module, ...]:
    """Parsed modules under the given top-level folders."""
    paths = sorted(path for package in packages for path in (ROOT / package).rglob("*.py"))
    return tuple(Module(path, ast.parse(path.read_text(encoding="utf-8"))) for path in paths)


def functions(module: Module) -> Iterator[ast.FunctionDef | ast.AsyncFunctionDef]:
    """Every function and method in a module."""
    for node in ast.walk(module.tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield node


def classes(module: Module) -> Iterator[ast.ClassDef]:
    """Every class in a module."""
    for node in ast.walk(module.tree):
        if isinstance(node, ast.ClassDef):
            yield node


def is_under(module: Module, prefix: str) -> bool:
    """Whether the module lives under `prefix` (a project-relative folder)."""
    return module.rel.startswith(prefix.rstrip("/") + "/")


def top_level(name: str) -> str:
    """`a.b.c` → `a`."""
    return name.split(".", 1)[0]
