"""Composition root: the only place where concrete implementations are constructed and wired."""

from dataclasses import dataclass
from functools import partial

from app.config.ingestion import load_ingestion_config
from app.config.remediation import load_remediation_templates
from app.config.settings import Settings
from app.core.findings.service import FindingService
from app.core.findings.summary import SummaryService
from app.core.ingestion.classifier import ResourceTypeClassifier
from app.core.ingestion.normalizer import MappedNormalizer
from app.core.ingestion.readers import CsvReader, JsonReader
from app.core.ingestion.registry import NormalizerRegistry, ReaderRegistry
from app.core.ingestion.service import IngestionLimits, UploadService
from app.core.interfaces import Clock, RecordReader, UnitOfWork, WorkflowRepositories
from app.core.remediation.base import ScriptRenderer
from app.core.remediation.generator import TemplateGenerator
from app.core.remediation.registry import GeneratorRegistry
from app.core.remediation.scripts import PythonScriptRenderer, ShellScriptRenderer
from app.core.remediation.service import ExportOptions, RemediationService
from app.core.rules.aggregator import AggregationSettings, UsageAggregator
from app.core.rules.catalog import build_rules
from app.core.rules.engine import RuleEngine
from app.core.rules.service import AnalysisService
from app.core.time import SystemClock
from app.db.analysis_repositories import SqlAnalysisRepositories
from app.db.database import Database
from app.db.finding_repositories import SqlWorkflowRepositories
from app.db.repositories import SqlIngestionRepositories
from app.db.unit_of_work import SqlUnitOfWork


@dataclass(frozen=True)
class Services:
    """Use-case services exposed to the API."""

    uploads: UploadService
    analysis: AnalysisService
    findings: FindingService
    summary: SummaryService
    remediation: RemediationService


@dataclass(frozen=True)
class Container:
    """Application-wide singletons, built once per process (or per test app)."""

    settings: Settings
    database: Database
    clock: Clock
    services: Services

    def close(self) -> None:
        """Release resources held by the container."""
        self.database.dispose()


def build_upload_service(settings: Settings, database: Database) -> UploadService:
    """Wire readers, configured normalizers and the unit of work.

    Raises:
        ConfigurationError: if the ingestion schema file is invalid.
    """
    config = load_ingestion_config(settings.ingestion.schemas_path)
    classifier = ResourceTypeClassifier(config.resource_type_rules)
    normalizers = [MappedNormalizer(schema, classifier, config.id_case) for schema in config.schemas]
    readers: list[RecordReader] = [CsvReader(), JsonReader(settings.ingestion.json_envelopes)]
    limits = IngestionLimits(
        max_upload_bytes=settings.ingestion.max_upload_bytes,
        chunk_size=settings.ingestion.chunk_size,
        rejected_sample_size=settings.ingestion.rejected_sample_size,
    )
    uow = SqlUnitOfWork(database, SqlIngestionRepositories)
    return UploadService(uow, ReaderRegistry(readers), NormalizerRegistry(normalizers), limits)


def build_analysis_service(settings: Settings, database: Database, clock: Clock) -> AnalysisService:
    """Wire the aggregator, the enabled rules and the unit of work.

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
    return AnalysisService(uow, UsageAggregator(aggregation, clock), RuleEngine(build_rules(rules)), clock)


def build_remediation_service(
    settings: Settings, workflow: UnitOfWork[WorkflowRepositories], clock: Clock
) -> RemediationService:
    """Wire the 8 configured generators and the two script renderers.

    Raises:
        ConfigurationError: if the remediation templates file is invalid.
    """
    templates = load_remediation_templates(settings.remediation.templates_path)
    generators = GeneratorRegistry(
        TemplateGenerator(spec, templates.backup_name_template, templates.region_patterns)
        for spec in templates.generators
    )
    options = ExportOptions(
        is_dry_run_default=settings.remediation.dry_run_default,
        page_size=settings.remediation.export_page_size,
        filename_prefix=settings.remediation.filename_prefix,
    )
    renderers: list[ScriptRenderer] = [ShellScriptRenderer(), PythonScriptRenderer()]
    return RemediationService(workflow, generators, renderers, options, clock)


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
    return Container(
        settings=settings,
        database=database,
        clock=clock,
        services=Services(
            uploads=build_upload_service(settings, database),
            analysis=build_analysis_service(settings, database, clock),
            findings=FindingService(workflow, settings.findings.transitions, clock),
            summary=SummaryService(workflow, settings.summary),
            remediation=build_remediation_service(settings, workflow, clock),
        ),
    )
