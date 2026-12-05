"""Remediation templates, the 8 generators, R4b gating and the resource-ID safety checks."""

import re
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pydantic
import pytest

from app.config.remediation import load_remediation_templates
from app.config.settings import Settings
from app.core.enums import Confidence, FindingStatus, Provider, ResourceType
from app.core.errors import ConfigurationError, RemediationError
from app.core.findings.models import FindingView
from app.core.remediation.config import GeneratorSpec, RemediationTemplates
from app.core.remediation.generator import TemplateGenerator
from app.core.remediation.models import RemediationPlan
from app.core.remediation.registry import GeneratorRegistry

SUB = "00000000-0000-0000-0000-000000000000"
ARM = f"/subscriptions/{SUB}/resourcegroups/rg-x/providers"
NOW = datetime(2026, 12, 6, tzinfo=UTC)


@pytest.fixture(scope="module")
def templates() -> RemediationTemplates:
    return load_remediation_templates(Settings(_env_file=None).remediation.templates_path)


@pytest.fixture(scope="module")
def registry(templates: RemediationTemplates) -> GeneratorRegistry:
    return GeneratorRegistry(
        TemplateGenerator(spec, templates.backup_name_template, templates.region_patterns)
        for spec in templates.generators
    )


def finding(
    resource_id: str,
    provider: Provider = Provider.AWS,
    resource_type: ResourceType = ResourceType.DISK,
    region: str | None = "us-east-1",
    confidence: Confidence = Confidence.HIGH,
) -> FindingView:
    return FindingView(
        7, "rule", provider, resource_id, resource_type, region, "USD", Decimal(10), confidence, (),
        FindingStatus.APPROVED, NOW, NOW,
    )  # fmt: skip


def _plan(registry: GeneratorRegistry, item: FindingView) -> RemediationPlan:
    return registry.for_finding(item).generate(item)


# (finding, expected CLI lines in order: "#" prefix = commented step)
CASES = [
    (
        finding("vol-0abc12345678def01"),
        [
            "aws ec2 create-snapshot --region us-east-1 --volume-id vol-0abc12345678def01 --description cco-finding-7",
            "aws ec2 delete-volume --region us-east-1 --volume-id vol-0abc12345678def01",
        ],
    ),
    (
        finding("eipalloc-0abc1234", resource_type=ResourceType.PUBLIC_IP),
        ["aws ec2 release-address --region us-east-1 --allocation-id eipalloc-0abc1234"],
    ),
    (
        finding("i-0abc12345678def01", resource_type=ResourceType.VM, region="eu-west-1"),
        [
            "aws ec2 stop-instances --region eu-west-1 --instance-ids i-0abc12345678def01",
            "aws ec2 create-image --region eu-west-1 --instance-id i-0abc12345678def01 --name cco-finding-7",
            "#aws ec2 terminate-instances --region eu-west-1 --instance-ids i-0abc12345678def01",
        ],
    ),
    (
        finding("arn:aws:ec2:eu-west-1:123456789012:snapshot/snap-0abc1234", resource_type=ResourceType.SNAPSHOT),
        ["aws ec2 delete-snapshot --region eu-west-1 --snapshot-id snap-0abc1234"],  # region from the ARN
    ),
    (
        finding(f"{ARM}/microsoft.compute/disks/disk-1", Provider.AZURE, region="westeurope"),
        [
            f"az snapshot create --subscription {SUB} --resource-group rg-x --name cco-finding-7 "
            f"--source {ARM}/microsoft.compute/disks/disk-1",
            f"az disk delete --ids {ARM}/microsoft.compute/disks/disk-1 --yes",
        ],
    ),
    (
        finding(f"{ARM}/microsoft.network/publicipaddresses/ip-1", Provider.AZURE, ResourceType.PUBLIC_IP, "eastus"),
        [f"az network public-ip delete --ids {ARM}/microsoft.network/publicipaddresses/ip-1"],
    ),
    (
        finding(f"{ARM}/microsoft.compute/virtualmachines/vm-1", Provider.AZURE, ResourceType.VM, "eastus"),
        [
            f"az vm deallocate --ids {ARM}/microsoft.compute/virtualmachines/vm-1",
            f"#az vm delete --ids {ARM}/microsoft.compute/virtualmachines/vm-1 --yes",
        ],
    ),
    (
        finding(f"{ARM}/microsoft.compute/snapshots/snap-1", Provider.AZURE, ResourceType.SNAPSHOT, "eastus"),
        [f"az snapshot delete --ids {ARM}/microsoft.compute/snapshots/snap-1"],
    ),
]


def test_eight_generators_are_configured(registry: GeneratorRegistry) -> None:
    kinds = {ResourceType.DISK, ResourceType.PUBLIC_IP, ResourceType.VM, ResourceType.SNAPSHOT}
    assert registry.keys == {(str(provider), str(kind)) for provider in Provider for kind in kinds}


@pytest.mark.parametrize(("item", "expected"), CASES, ids=lambda value: getattr(value, "resource_id", ""))
def test_generator_steps(registry: GeneratorRegistry, item: FindingView, expected: list[str]) -> None:
    plan = _plan(registry, item)
    assert [("#" if step.is_commented else "") + step.cli for step in plan.steps] == expected
    for step in plan.steps:
        compile(step.sdk, "<sdk>", "eval")  # every SDK call is a valid Python expression
    deletes = [step for step in plan.steps if step.is_destructive]
    assert deletes and all(step.is_destructive for step in plan.steps[plan.steps.index(deletes[0]) :])
    assert (plan.finding_id, plan.resource_id, plan.currency) == (7, item.resource_id, "USD")


def test_backups_come_before_deletes(registry: GeneratorRegistry) -> None:
    disk = _plan(registry, finding("vol-0abc12345678def01"))
    assert [step.is_destructive for step in disk.steps] == [False, True]
    assert "create_snapshot" in disk.steps[0].sdk and "delete_volume" in disk.steps[1].sdk


@pytest.mark.parametrize("resource_type", [ResourceType.VM])
def test_vm_delete_is_omitted_for_suspected_findings(registry: GeneratorRegistry, resource_type: ResourceType) -> None:
    aws = _plan(registry, finding("i-0abc1234", resource_type=resource_type, confidence=Confidence.SUSPECTED))
    azure_id = f"{ARM}/microsoft.compute/virtualmachines/vm-1"
    azure = _plan(registry, finding(azure_id, Provider.AZURE, resource_type, "eastus", Confidence.SUSPECTED))
    assert not any(step.is_destructive for step in aws.steps + azure.steps)  # R4b
    assert [step.title.split()[0] for step in aws.steps] == ["Stop", "Create"]


@pytest.mark.parametrize(
    ("resource_id", "provider", "resource_type"),
    [
        ("vol-1; rm -rf /", Provider.AWS, ResourceType.DISK),
        ("vol-0abc12345678def01\nrm -rf /", Provider.AWS, ResourceType.DISK),
        ("vol-0abc12345678def01 && curl evil", Provider.AWS, ResourceType.DISK),
        ("$(reboot)", Provider.AWS, ResourceType.VM),
        ("i-0abc1234`id`", Provider.AWS, ResourceType.VM),
        ("eipalloc-zzzz", Provider.AWS, ResourceType.PUBLIC_IP),
        (f"{ARM}/microsoft.compute/disks/disk-1' --yes; az group delete -n prod '", Provider.AZURE, ResourceType.DISK),
        (f"{ARM}/microsoft.compute/disks/../virtualmachines/vm", Provider.AZURE, ResourceType.DISK),
        (f"{ARM}/microsoft.compute/virtualmachines/vm-1", Provider.AZURE, ResourceType.DISK),  # wrong kind
    ],
)
def test_unsafe_or_mismatched_ids_are_rejected(
    registry: GeneratorRegistry, resource_id: str, provider: Provider, resource_type: ResourceType
) -> None:
    with pytest.raises(RemediationError, match="not a valid"):
        _plan(registry, finding(resource_id, provider, resource_type, "eastus"))


def test_values_are_quoted_even_when_patterns_allow_spaces(templates: RemediationTemplates) -> None:
    spec = templates.generators[0].model_copy(update={"id_pattern": re.compile(r"^(?P<volume_id>vol-.+)$")})
    generator = TemplateGenerator(spec, templates.backup_name_template, templates.region_patterns)
    plan = generator.generate(finding("vol-1; rm -rf /"))
    assert "--volume-id 'vol-1; rm -rf /'" in plan.steps[0].cli
    assert "VolumeId='vol-1; rm -rf /'" in plan.steps[0].sdk


@pytest.mark.parametrize("region", [None, "us-east-1; reboot", "US EAST"])
def test_missing_or_invalid_region_is_an_error(registry: GeneratorRegistry, region: str | None) -> None:
    with pytest.raises(RemediationError, match="region"):
        _plan(registry, finding("vol-0abc12345678def01", region=region))


def test_unsupported_kind(registry: GeneratorRegistry) -> None:
    with pytest.raises(RemediationError, match="no remediation for aws/other"):
        registry.for_finding(finding("bucket", resource_type=ResourceType.OTHER))


def test_unknown_placeholder_is_rejected(templates: RemediationTemplates) -> None:
    spec = templates.generators[0].model_dump()
    spec["steps"][0]["cli"] = "aws ec2 delete-volume --volume-id ${volumeid}"
    with pytest.raises(pydantic.ValidationError, match="volumeid"):
        GeneratorSpec.model_validate(spec)


def test_duplicate_generators_are_rejected(templates: RemediationTemplates) -> None:
    data = templates.model_dump()
    data["generators"] = [data["generators"][0], data["generators"][0]]
    with pytest.raises(pydantic.ValidationError, match="duplicate"):
        RemediationTemplates.model_validate(data)
    generator = TemplateGenerator(templates.generators[0], "x-${finding_id}", templates.region_patterns)
    with pytest.raises(ConfigurationError, match="two remediation generators"):
        GeneratorRegistry([generator, generator])


def test_invalid_backup_name_template(templates: RemediationTemplates) -> None:
    generator = TemplateGenerator(templates.generators[0], "bad name; ${finding_id}", templates.region_patterns)
    with pytest.raises(RemediationError, match="backup name"):
        generator.generate(finding("vol-0abc12345678def01"))


def test_templates_file_errors(tmp_path: Path) -> None:
    broken = tmp_path / "t.yaml"
    broken.write_text("generators: [", encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_remediation_templates(broken)
    with pytest.raises(ConfigurationError):
        load_remediation_templates(tmp_path / "missing.yaml")


def test_finding_status_does_not_matter_for_a_plan(registry: GeneratorRegistry) -> None:
    item = replace(finding("vol-0abc12345678def01"), status=FindingStatus.OPEN)
    assert _plan(registry, item).steps
