"""Layer rules (AGENTS.md §1) and code limits (§3, §6, §9), checked on the source tree."""

import ast

import pytest

from tests.quality._source import (
    ALL_PACKAGES,
    PRODUCT_PACKAGES,
    Module,
    classes,
    functions,
    is_under,
    modules,
    top_level,
)

FRAMEWORKS = {"fastapi", "starlette", "sqlalchemy", "streamlit", "uvicorn", "httpx2", "pydantic_settings"}
CLOUD_SDKS = {"boto3", "botocore", "azure"}  # only app/providers (and the composition root) may use them

# (folder, top-level or dotted modules it must not import, why)
LAYER_RULES = [
    (
        "app/core",
        FRAMEWORKS | CLOUD_SDKS | {"app.api", "app.db", "app.schemas", "app.bootstrap", "app.config", "app.providers"},
        "core is pure",
    ),
    (
        "app/providers",
        {"fastapi", "starlette", "streamlit", "sqlalchemy", "app.api", "app.db", "app.schemas", "app.bootstrap"},
        "cloud adapters implement core Protocols only (ADR 0003)",
    ),
    ("app/db", CLOUD_SDKS | {"app.providers"}, "persistence does not call clouds"),
    ("app/api", CLOUD_SDKS | {"app.providers"}, "the API reaches clouds only through SyncService"),
    ("app/db", {"fastapi", "starlette", "streamlit", "app.api", "app.schemas"}, "persistence has no HTTP or UI"),
    ("app/schemas", {"sqlalchemy", "fastapi", "streamlit", "app.db", "app.api"}, "DTOs only"),
    ("app/api", {"sqlalchemy", "streamlit"}, "transport does not touch SQL"),
    ("app", {"dashboard", "sample_generator", "generate_samples", "scripts"}, "app never imports tooling or UI"),
    ("dashboard", {"app", "sqlalchemy", "fastapi"}, "the dashboard is an API client only"),
]
# Only the composition root and the settings layer build concrete collaborators or read the environment.
ENVIRONMENT_READERS = {"app/config/settings.py", "dashboard/config.py"}


def _violations(module: Module, forbidden: set[str]) -> list[str]:
    return sorted(
        name
        for name in module.imports()
        if top_level(name) in forbidden or any(name == banned or name.startswith(banned + ".") for banned in forbidden)
    )


@pytest.mark.parametrize(("folder", "forbidden", "reason"), LAYER_RULES, ids=[rule[0] for rule in LAYER_RULES])
def test_layer_dependencies_point_inward(folder: str, forbidden: set[str], reason: str) -> None:
    bad = {
        module.rel: _violations(module, forbidden)
        for module in modules(top_level(folder))
        if is_under(module, folder) and _violations(module, forbidden)
    }
    assert not bad, f"{reason}: {bad}"


def test_concrete_classes_are_built_in_the_composition_root_only() -> None:
    importers = {
        module.rel
        for module in modules("app")
        if "app.bootstrap" in module.imports() and not is_under(module, "app/api")
    }
    assert not importers, f"only the API layer may use the container: {importers}"


def _calls(module: Module) -> list[ast.Call]:
    return [node for node in ast.walk(module.tree) if isinstance(node, ast.Call)]


def _call_name(call: ast.Call) -> str:
    return ast.unparse(call.func)


@pytest.mark.parametrize("banned", ["print", "eval", "exec", "pickle.loads", "pickle.load", "yaml.load"])
def test_no_unsafe_or_unstructured_calls_in_product_code(banned: str) -> None:
    offenders = [
        f"{module.rel}:{call.lineno}"
        for module in modules(*PRODUCT_PACKAGES)
        for call in _calls(module)
        if _call_name(call) == banned
    ]
    assert not offenders, f"{banned}() is not allowed (AGENTS §7, §9): {offenders}"


def _reads_environment(module: Module) -> bool:
    """Real `os.environ` / `os.getenv` use in code (text inside string literals, e.g. generated scripts, is ignored)."""
    return any(
        isinstance(node, ast.Attribute) and ast.unparse(node) in {"os.environ", "os.getenv"}
        for node in ast.walk(module.tree)
    )


def test_environment_is_read_only_by_settings() -> None:
    offenders = [
        module.rel
        for module in modules(*PRODUCT_PACKAGES)
        if module.rel not in ENVIRONMENT_READERS and _reads_environment(module)
    ]
    assert not offenders, f"settings are injected, never read from os.environ (AGENTS §4): {offenders}"


def _swallows(handler: ast.ExceptHandler) -> bool:
    is_broad = handler.type is None or ast.unparse(handler.type) in {"Exception", "BaseException"}
    return is_broad and all(isinstance(statement, ast.Pass) for statement in handler.body)


def test_no_bare_or_silently_swallowed_exceptions() -> None:
    offenders = [
        f"{module.rel}:{node.lineno}"
        for module in modules(*ALL_PACKAGES)
        for node in ast.walk(module.tree)
        if isinstance(node, ast.ExceptHandler) and (node.type is None or _swallows(node))
    ]
    assert not offenders, f"bare except / except Exception: pass (AGENTS §6): {offenders}"


MAX_CLASS_LINES = 200
MAX_PUBLIC_METHODS = 10
MAX_CONSTRUCTOR_DEPENDENCIES = 5
MAX_FUNCTION_LINES = 40
MAX_NESTING = 3
_BLOCKS = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try, ast.Match)


def test_no_god_classes() -> None:
    offenders = []
    for module in modules(*ALL_PACKAGES):
        for cls in classes(module):
            methods = [node for node in cls.body if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)]
            public = [method for method in methods if not method.name.startswith("_")]
            init = next((method for method in methods if method.name == "__init__"), None)
            dependencies = len(init.args.args) - 1 + len(init.args.kwonlyargs) if init else 0
            size = (cls.end_lineno or cls.lineno) - cls.lineno + 1
            if (
                size > MAX_CLASS_LINES
                or len(public) > MAX_PUBLIC_METHODS
                or dependencies > MAX_CONSTRUCTOR_DEPENDENCIES
            ):
                offenders.append(f"{module.rel}:{cls.name} lines={size} public={len(public)} deps={dependencies}")
    assert not offenders, f"AGENTS §3.2 limits: {offenders}"


def test_functions_are_short() -> None:
    offenders = [
        f"{module.rel}:{function.name}"
        for module in modules(*ALL_PACKAGES)
        for function in functions(module)
        if (function.end_lineno or function.lineno) - function.lineno + 1 > MAX_FUNCTION_LINES
    ]
    assert not offenders, f"functions over {MAX_FUNCTION_LINES} lines: {offenders}"


def _depth(node: ast.AST, level: int = 0) -> int:
    deepest = level
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | ast.Lambda):
            continue
        deepest = max(deepest, _depth(child, level + isinstance(child, _BLOCKS)))
    return deepest


def test_nesting_depth_is_limited() -> None:
    offenders = [
        f"{module.rel}:{function.name}"
        for module in modules(*ALL_PACKAGES)
        for function in functions(module)
        if _depth(function) > MAX_NESTING
    ]
    assert not offenders, f"nesting deeper than {MAX_NESTING} (AGENTS §3.4): {offenders}"


def test_money_is_never_float_in_core_and_schemas() -> None:
    offenders = [
        f"{module.rel}:{node.lineno}"
        for module in modules("app")
        if is_under(module, "app/core") or is_under(module, "app/schemas")
        for node in ast.walk(module.tree)
        if isinstance(node, ast.AnnAssign)
        and "float" in ast.unparse(node.annotation)
        and any(word in ast.unparse(node.target) for word in ("cost", "savings", "spend", "price"))
    ]
    assert not offenders, f"money must be Decimal (AGENTS §5): {offenders}"
