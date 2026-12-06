"""Composition root: the only place where concrete implementations are constructed and wired."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

import httpx2

from app.config.ingestion import load_ingestion_config
from app.config.remediation import load_remediation_templates
from app.config.settings import Settings, SyncSettings
from app.core.errors import ConfigurationError
from app.core.execution.models import ExecutionOptions
from app.core.execution.service import ExecutionService
from app.core.findings.service import FindingService
from app.core.findings.summary import SummaryService
from app.core.ingestion.classifier import ResourceTypeClassifier
from app.core.ingestion.normalizer import MappedNormalizer
from app.core.ingestion.readers import CsvReader, GzipReader, JsonReader
from app.core.ingestion.registry import NormalizerRegistry, ReaderRegistry
from app.core.ingestion.service import IngestionLimits, UploadService
from app.core.interfaces import Clock, RecordReader, UnitOfWork, WorkflowRepositories
from app.core.remediation.base import ScriptRenderer
from app.core.remediation.generator import TemplateGenerator
from app.core.remediation.registry import GeneratorRegistry
from app.core.remediation.scripts import PythonScriptRenderer, ShellScriptRenderer
from app.core.remediation.service import ExportOptions, RemediationService
from app.core.rules.aggregator import AggregationSettings, UsageAggregator
from app.core.rules.service import AnalysisService
from app.core.rules.settings_service import ConfiguredRuleEngine, RuleSettingsService
from app.core.sync.base import BillingSource
from app.core.sync.models import SyncLimits
from app.core.sync.service import SyncService
from app.core.time import SystemClock
from app.db.analysis_repositories import SqlAnalysisRepositories
from app.db.database import Database
from app.db.finding_repositories import SqlWorkflowRepositories
from app.db.repositories import SqlIngestionRepositories
from app.db.rule_repositories import SqlRuleOverrideStore
from app.db.unit_of_work import SqlUnitOfWork
from app.providers.command_runner import SubprocessRunner
from app.providers.resilience import RetryPolicy, SourceLimits

CLOUD_EXTRA_HINT = "cloud sync needs the optional 'cloud' dependencies: python -m uv sync --extra cloud"


@dataclass(frozen=True)
class Services:
    """Use-case services exposed to the API."""

    uploads: UploadService
    analysis: AnalysisService
    findings: FindingService
    summary: SummaryService
    remediation: RemediationService
    execution: ExecutionService
    rules: RuleSettingsService
    sync: SyncService


@dataclass(frozen=True)
class Container:
    """Application-wide singletons, built once per process (or per test app)."""

    settings: Settings
    database: Database
    clock: Clock
    services: Services

    def close(self) -> None:
        """Release resources held by the container."""
        self.services.sync.close()
        self.database.dispose()


def build_upload_service(settings: Settings, database: Database) -> UploadService:
    """Wire readers, configured normalizers and the unit of work.

    Raises:
        ConfigurationError: if the ingestion schema file is invalid.
    """
    config = load_ingestion_config(settings.ingestion.schemas_path)
    classifier = ResourceTypeClassifier(config.resource_type_rules)
    normalizers = [MappedNormalizer(schema, classifier, config.id_case) for schema in config.schemas]
    plain: list[RecordReader] = [CsvReader(), JsonReader(settings.ingestion.json_envelopes)]
    max_bytes = settings.ingestion.max_upload_bytes
    readers: list[RecordReader] = [*plain, *(GzipReader(reader, max_bytes) for reader in plain)]
    limits = IngestionLimits(
        max_upload_bytes=settings.ingestion.max_upload_bytes,
        chunk_size=settings.ingestion.chunk_size,
        rejected_sample_size=settings.ingestion.rejected_sample_size,
    )
    uow = SqlUnitOfWork(database, SqlIngestionRepositories)
    return UploadService(uow, ReaderRegistry(readers), NormalizerRegistry(normalizers), limits)


def build_analysis_service(
    settings: Settings, database: Database, rule_settings: RuleSettingsService, clock: Clock
) -> AnalysisService:
    """Wire the aggregator, the customizable rules and the unit of work.

    Raises:
        ConfigurationError: if `rules.enabled` names an unknown rule.
    """
    rules = settings.rules
    aggregation = AggregationSettings(
        reference_date=rules.reference_date,
        savings_window_days=rules.savings_window_days,
        active_within_days=rules.active_within_days,
        resource_group_patterns=rules.resource_group_patterns,
    )
    uow = SqlUnitOfWork(database, partial(SqlAnalysisRepositories, chunk_size=settings.ingestion.chunk_size))
    engines = ConfiguredRuleEngine(rule_settings)
    engines.build()  # fail fast on an unknown rule id in rules.enabled
    return AnalysisService(uow, UsageAggregator(aggregation, clock), engines, clock)


def build_generators(settings: Settings) -> GeneratorRegistry:
    """The 8 configured remediation generators.

    Raises:
        ConfigurationError: if the remediation templates file is invalid.
    """
    templates = load_remediation_templates(settings.remediation.templates_path)
    return GeneratorRegistry(
        TemplateGenerator(spec, templates.backup_name_template, templates.region_patterns)
        for spec in templates.generators
    )


def build_remediation_service(
    settings: Settings, workflow: UnitOfWork[WorkflowRepositories], generators: GeneratorRegistry, clock: Clock
) -> RemediationService:
    """Wire the generators and the two script renderers."""
    options = ExportOptions(
        is_dry_run_default=settings.remediation.dry_run_default,
        page_size=settings.remediation.export_page_size,
        filename_prefix=settings.remediation.filename_prefix,
    )
    renderers: list[ScriptRenderer] = [ShellScriptRenderer(), PythonScriptRenderer()]
    return RemediationService(workflow, generators, renderers, options, clock)


def build_execution_service(
    settings: Settings, workflow: UnitOfWork[WorkflowRepositories], generators: GeneratorRegistry, clock: Clock
) -> ExecutionService:
    """Wire the command runner (child processes, no shell) and the execution safety settings (ADR 0004)."""
    execution = settings.execution
    runner = SubprocessRunner(execution.timeout_s, execution.output_max_chars)
    options = ExecutionOptions(execution.enabled, execution.confirm_phrase, execution.allowed_programs)
    return ExecutionService(workflow, generators, runner, options, clock)


def _source_limits(settings: Settings) -> SourceLimits:
    retry = settings.sync.retry
    policy = RetryPolicy(retry.max_attempts, retry.backoff_base_s, retry.backoff_max_s)
    return SourceLimits(policy, settings.ingestion.max_upload_bytes)


def build_aws_source(settings: Settings) -> BillingSource:
    """S3 export source with a boto3 client (SDK retries off: tenacity retries instead).

    Raises:
        ConfigurationError: if the `cloud` extra is not installed.
    """
    try:
        import boto3
        from botocore.config import Config

        from app.providers.aws_s3_cur import AwsCurS3Source
    except ImportError as exc:  # translate: missing optional dependency
        raise ConfigurationError(CLOUD_EXTRA_HINT) from exc
    sync = settings.sync
    config = Config(
        connect_timeout=sync.timeout.connect_s,
        read_timeout=sync.timeout.read_s,
        retries={"total_max_attempts": 1, "mode": "standard"},  # one attempt: tenacity retries
    )
    client = boto3.client("s3", region_name=sync.aws.region, config=config)
    return AwsCurS3Source(client, sync.aws, _source_limits(settings))


def build_azure_source(settings: Settings) -> BillingSource:
    """Cost Details source with `DefaultAzureCredential` and a time-limited HTTP client.

    Raises:
        ConfigurationError: if the `cloud` extra is not installed.
    """
    try:
        from azure.identity import DefaultAzureCredential

        from app.providers.azure_cost_details import AzureCostDetailsSource
    except ImportError as exc:  # translate: missing optional dependency
        raise ConfigurationError(CLOUD_EXTRA_HINT) from exc
    timeout = settings.sync.timeout
    http = httpx2.Client(timeout=httpx2.Timeout(timeout.read_s, connect=timeout.connect_s))
    credential = DefaultAzureCredential()
    return AzureCostDetailsSource(http, credential, settings.sync.azure, _source_limits(settings), time.sleep)


# A source is built only when its key setting is present (ADR 0003): SYNC__AWS__BUCKET, SYNC__AZURE__SCOPE.
SOURCE_BUILDERS: dict[str, tuple[Callable[[SyncSettings], bool], Callable[[Settings], BillingSource]]] = {
    "aws_s3_cur": (lambda sync: sync.aws.is_configured, build_aws_source),
    "azure_cost_details": (lambda sync: sync.azure.is_configured, build_azure_source),
}


def build_sync_service(settings: Settings, uploads: UploadService, clock: Clock) -> SyncService:
    """Wire the configured billing sources (none when no sync setting is set).

    Raises:
        ConfigurationError: if a source is configured but the `cloud` extra is missing.
    """
    sources = [build(settings) for is_configured, build in SOURCE_BUILDERS.values() if is_configured(settings.sync)]
    limits = SyncLimits(settings.sync.lookback_days, settings.sync.max_lookback_days)
    return SyncService(sources, uploads, clock, limits)


def build_container(settings: Settings) -> Container:
    """Build and initialize all dependencies (creates database tables).

    Raises:
        PersistenceError: if the database schema cannot be created.
        ConfigurationError: if a configuration file is invalid.
    """
    database = Database(settings)
    database.create_schema()
    clock = SystemClock()
    workflow = SqlUnitOfWork(database, SqlWorkflowRepositories)
    uploads = build_upload_service(settings, database)
    rule_settings = RuleSettingsService(SqlUnitOfWork(database, SqlRuleOverrideStore), settings.rules, clock)
    generators = build_generators(settings)
    return Container(
        settings=settings,
        database=database,
        clock=clock,
        services=Services(
            uploads=uploads,
            analysis=build_analysis_service(settings, database, rule_settings, clock),
            findings=FindingService(workflow, settings.findings.transitions, clock),
            summary=SummaryService(workflow, settings.summary),
            remediation=build_remediation_service(settings, workflow, generators, clock),
            execution=build_execution_service(settings, workflow, generators, clock),
            rules=rule_settings,
            sync=build_sync_service(settings, uploads, clock),
        ),
    )
