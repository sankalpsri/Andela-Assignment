"""Composition root: the only place where concrete implementations are constructed and wired."""

from dataclasses import dataclass

from app.config.ingestion import load_ingestion_config
from app.config.settings import Settings
from app.core.ingestion.classifier import ResourceTypeClassifier
from app.core.ingestion.normalizer import MappedNormalizer
from app.core.ingestion.readers import CsvReader, JsonReader
from app.core.ingestion.registry import NormalizerRegistry, ReaderRegistry
from app.core.ingestion.service import IngestionLimits, UploadService
from app.core.interfaces import Clock, RecordReader
from app.core.time import SystemClock
from app.db.database import Database
from app.db.unit_of_work import SqlUnitOfWork


@dataclass(frozen=True)
class Container:
    """Application-wide singletons, built once per process (or per test app)."""

    settings: Settings
    database: Database
    clock: Clock
    upload_service: UploadService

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
    return UploadService(SqlUnitOfWork(database), ReaderRegistry(readers), NormalizerRegistry(normalizers), limits)


def build_container(settings: Settings) -> Container:
    """Build and initialize all dependencies (creates database tables).

    Raises:
        PersistenceError: if the database schema cannot be created.
        ConfigurationError: if a configuration file is invalid.
    """
    database = Database(settings)
    database.create_schema()
    return Container(
        settings=settings,
        database=database,
        clock=SystemClock(),
        upload_service=build_upload_service(settings, database),
    )
