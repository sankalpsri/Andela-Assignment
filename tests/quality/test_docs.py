"""Docs stay in step with the code (AGENTS.md §13): settings, env example, links, feature index."""

import re
import typing
from collections.abc import Iterator, Mapping
from pathlib import Path

import pytest
from pydantic import BaseModel

from app.config.settings import Settings
from dashboard.config import DashboardSettings
from tests.quality._source import ROOT

DOC = ROOT / "doc"
CONFIGURATION = (DOC / "configuration.md").read_text(encoding="utf-8")
MARKDOWN_FILES = sorted([*ROOT.glob("*.md"), *DOC.rglob("*.md")])
FEATURE_DOCS = sorted(path for path in (DOC / "features").glob("*.md") if not path.name.startswith("_"))
_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
_ENV_LINE = re.compile(r"^#?\s*([A-Z][A-Z0-9_]*)=")
SETTINGS_MODELS: list[tuple[type[BaseModel], str]] = [(Settings, ""), (DashboardSettings, "DASHBOARD_")]
# Read by the cloud SDKs' own credential chains (boto3, azure-identity), not by our settings (ADR 0003).
SDK_CREDENTIAL_VARS = frozenset(
    {"AWS_PROFILE", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AZURE_TENANT_ID", "AZURE_CLIENT_ID",
     "AZURE_CLIENT_SECRET"}
)  # fmt: skip


def _leaf_paths(model: type[BaseModel], prefix: tuple[str, ...] = ()) -> Iterator[tuple[str, ...]]:
    """Dotted paths of every setting; a map-valued setting is one leaf."""
    for name, field in model.model_fields.items():
        annotation = field.annotation
        candidates = typing.get_args(annotation) or (annotation,)
        nested = next((c for c in candidates if isinstance(c, type) and issubclass(c, BaseModel)), None)
        is_map = typing.get_origin(annotation) in {dict, Mapping}
        if nested is None or is_map:
            yield (*prefix, name)
        else:
            yield from _leaf_paths(nested, (*prefix, name))


def _env_name(env_prefix: str, path: tuple[str, ...]) -> str:
    return env_prefix + "__".join(path).upper()


SETTING_KEYS = [
    (model.__name__, env_prefix, path) for model, env_prefix in SETTINGS_MODELS for path in _leaf_paths(model)
]


@pytest.mark.parametrize(("model", "env_prefix", "path"), SETTING_KEYS, ids=[".".join(k[2]) for k in SETTING_KEYS])
def test_every_setting_is_documented(model: str, env_prefix: str, path: tuple[str, ...]) -> None:
    env_name, dotted = _env_name(env_prefix, path), ".".join(path)
    assert env_name in CONFIGURATION or dotted in CONFIGURATION, f"{model}: document {env_name} in configuration.md"


def _env_example_keys() -> list[str]:
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    return [match.group(1) for line in lines if (match := _ENV_LINE.match(line.strip()))]


def test_env_example_only_names_real_settings() -> None:
    known = {_env_name(prefix, path) for _, prefix, path in SETTING_KEYS} | SDK_CREDENTIAL_VARS
    unknown = [key for key in _env_example_keys() if key not in known]
    assert _env_example_keys(), ".env.example lists no settings"
    assert not unknown, f".env.example names unknown settings: {unknown}"


def test_env_example_holds_no_real_secrets() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    secrets = re.findall(r"^(?!#)\s*\w*(?:KEY|SECRET|TOKEN|PASSWORD)\w*=(.+)$", text, flags=re.MULTILINE)
    assert not secrets, "secrets in .env.example must stay commented placeholders"


def _relative_links(path: Path) -> Iterator[str]:
    for target in _LINK.findall(path.read_text(encoding="utf-8")):
        if not re.match(r"^[a-z]+:|^#", target):
            yield target.split("#", 1)[0]


@pytest.mark.parametrize("path", MARKDOWN_FILES, ids=[p.relative_to(ROOT).as_posix() for p in MARKDOWN_FILES])
def test_relative_links_resolve(path: Path) -> None:
    broken = [target for target in _relative_links(path) if not (path.parent / target).exists()]
    assert not broken, f"broken links in {path.name}: {broken}"


@pytest.mark.parametrize("path", FEATURE_DOCS, ids=[p.name for p in FEATURE_DOCS])
def test_feature_docs_are_indexed_and_complete(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert f"features/{path.name}" in (DOC / "README.md").read_text(encoding="utf-8"), "add it to doc/README.md"
    assert "Assessment" in text, "every feature doc opens with its pre-implementation assessment (AGENTS §2)"
    assert "Change History" in text


def test_changelog_has_an_unreleased_section() -> None:
    assert "## [Unreleased]" in (DOC / "CHANGELOG.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("script", sorted(p.name for p in (ROOT / "scripts").glob("*.ps1")))
def test_readme_explains_every_run_script(script: str) -> None:
    assert script in (ROOT / "README.md").read_text(encoding="utf-8")


def test_required_docs_exist() -> None:
    required = ["README.md", "architecture.md", "configuration.md", "api.md", "security.md", "CHANGELOG.md"]
    missing = [name for name in required if not (DOC / name).exists()]
    assert not missing


def _doc_form(path: str) -> str:
    """`/api/v1/findings/{finding_id}/{action}` → `/api/v1/findings/{id}`.

    api.md writes path ids as `{id}` and lists the actions by name.
    """
    path = re.sub(r"/\{action\}$", "", path)
    return re.sub(r"\{[a-z_]*id\}", "{id}", path)


def test_every_api_route_is_in_api_md() -> None:
    from app.api.main import create_app  # local: building the app is only needed here

    api_doc = (DOC / "api.md").read_text(encoding="utf-8")
    app = create_app(Settings(_env_file=None, environment="test", database_url="sqlite://"))
    paths = sorted(path for path in app.openapi()["paths"] if path.startswith("/api/"))
    missing = [path for path in paths if f"`{_doc_form(path)}" not in api_doc]
    assert not missing, f"document these routes in doc/api.md: {missing}"
