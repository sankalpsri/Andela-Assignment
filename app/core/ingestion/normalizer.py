"""One configurable normalizer for every export format (formats are data, see SourceSchema)."""

import json
from collections.abc import Callable, Mapping
from datetime import datetime
from decimal import Decimal

from app.core.enums import Provider, ResourceType, UploadKind
from app.core.errors import ValidationError
from app.core.ingestion.classifier import ResourceTypeClassifier
from app.core.ingestion.fields import MISSING, first_value, has_path, lookup, parse_datetime, parse_decimal, parse_int
from app.core.ingestion.schema import IdCase, SourceSchema
from app.core.interfaces import NormalizedRecord, RawRow
from app.core.records import InventoryRecord, LineItemRecord, MetricRecord

CPU_PCT_RANGE = (0.0, 100.0)  # a percentage, by definition

ID_CANONICALIZERS: dict[IdCase, Callable[[str], str]] = {"lower": str.lower, "preserve": lambda value: value}


class _RowView:
    """Typed access to the normalized fields of one raw row."""

    def __init__(self, schema: SourceSchema, row: RawRow) -> None:
        self._schema = schema
        self._row = row

    def text(self, field: str) -> str | None:
        value = first_value(self._row, self._schema.paths(field))
        constant = self._schema.constants.get(field)
        return str(value).strip() if value is not None else constant

    def required_text(self, field: str) -> str:
        value = self.text(field)
        if value is None:
            raise ValidationError(f"missing required field '{field}'")
        return value

    def decimal(self, field: str) -> Decimal | None:
        value = self.text(field)
        return None if value is None else parse_decimal(value, field)

    def required_decimal(self, field: str) -> Decimal:
        return parse_decimal(self.required_text(field), field)

    def optional_datetime(self, field: str) -> datetime | None:
        value = self.text(field)
        return None if value is None else parse_datetime(value, self._schema.date_formats, field)

    def required_datetime(self, field: str) -> datetime:
        return parse_datetime(self.required_text(field), self._schema.date_formats, field)

    def tags(self) -> dict[str, str]:
        tags = self._prefixed_tags()
        tags.update(self._json_tags())
        return tags

    def _prefixed_tags(self) -> dict[str, str]:
        prefix = self._schema.tag_prefix
        if not prefix:
            return {}
        return {key[len(prefix) :]: str(value) for key, value in self._row.items() if key.startswith(prefix) and value}

    def _json_tags(self) -> dict[str, str]:
        field = self._schema.tags_json_field
        raw = lookup(self._row, field) if field else MISSING
        if raw is MISSING or raw in (None, ""):
            return {}
        try:
            parsed = json.loads(raw) if isinstance(raw, str) else raw
        except json.JSONDecodeError as exc:
            raise ValidationError(f"tags: invalid JSON: {exc}") from exc
        if not isinstance(parsed, Mapping):
            raise ValidationError("tags: expected a JSON object")
        return {str(key): str(value) for key, value in parsed.items()}


class MappedNormalizer:
    """Normalizes rows of the format described by `schema`."""

    def __init__(
        self,
        schema: SourceSchema,
        classifier: ResourceTypeClassifier,
        id_case: Mapping[Provider, IdCase],
    ) -> None:
        self._schema = schema
        self._classifier = classifier
        self._id_case = id_case
        self._builders: dict[UploadKind, Callable[[_RowView, Provider], NormalizedRecord]] = {
            UploadKind.BILLING: self._line_item,
            UploadKind.INVENTORY: self._inventory,
            UploadKind.METRICS: self._metric,
        }

    @property
    def name(self) -> str:
        """Format name from the schema."""
        return self._schema.name

    @property
    def kind(self) -> UploadKind:
        """Upload kind produced by this format."""
        return self._schema.kind

    @property
    def provider(self) -> Provider | None:
        """Fixed provider, or None when rows carry their own."""
        return self._schema.provider

    def can_handle(self, sample: RawRow) -> bool:
        """True when every signature path exists in the sample row."""
        return all(has_path(sample, path) for path in self._schema.signature)

    def normalize(self, row: RawRow) -> NormalizedRecord | None:
        """Record for the row, or None if the row is filtered out (non-usage line, no resource ID).

        Raises:
            ValidationError: if a required field is missing or a value cannot be parsed.
        """
        if self._excluded(row):
            return None
        view = _RowView(self._schema, row)
        if any(view.text(field) is None for field in self._schema.skip_if_missing):
            return None
        return self._builders[self._schema.kind](view, self._row_provider(row))

    # --- helpers ---------------------------------------------------------------------------------
    def _excluded(self, row: RawRow) -> bool:
        return any(
            (value := lookup(row, path)) is not MISSING and value not in allowed
            for path, allowed in self._schema.include_only.items()
        )

    def _row_provider(self, row: RawRow) -> Provider:
        if self._schema.provider is not None:
            return self._schema.provider
        raw = first_value(row, (self._schema.provider_field or "",))
        try:
            return Provider(str(raw).strip().lower())
        except ValueError as exc:
            raise ValidationError(f"provider: unsupported value {raw!r}") from exc

    def _canonical(self, provider: Provider, resource_id: str | None) -> str | None:
        return None if resource_id is None else ID_CANONICALIZERS[self._id_case[provider]](resource_id)

    def _resource_id(self, view: _RowView, provider: Provider) -> str:
        return ID_CANONICALIZERS[self._id_case[provider]](view.required_text("resource_id"))

    # --- builders (one per upload kind) ------------------------------------------------------------
    def _line_item(self, view: _RowView, provider: Provider) -> LineItemRecord:
        resource_id = self._resource_id(view, provider)
        usage_type = view.required_text("usage_type")
        service_name = view.required_text("service_name")
        currency = view.text("currency") or self._schema.default_currency
        if currency is None:
            raise ValidationError("missing required field 'currency'")
        return LineItemRecord(
            provider=provider,
            resource_id=resource_id,
            resource_type=self._classify(provider, resource_id, usage_type, service_name),
            service_name=service_name,
            region=view.text("region"),
            usage_type=usage_type,
            charge_period_start=view.required_datetime("charge_period_start"),
            billed_cost=view.required_decimal("billed_cost"),
            currency=currency.upper(),
            usage_quantity=view.decimal("usage_quantity"),
            usage_unit=view.text("usage_unit"),
            account_id=view.text("account_id"),
            tags=view.tags(),
        )

    def _classify(self, provider: Provider, resource_id: str, usage_type: str, service_name: str) -> ResourceType:
        values = {"resource_id": resource_id, "usage_type": usage_type, "service_name": service_name}
        return self._classifier.classify(provider, values)

    def _inventory(self, view: _RowView, provider: Provider) -> InventoryRecord:
        resource_id = self._resource_id(view, provider)
        return InventoryRecord(
            provider=provider,
            resource_id=resource_id,
            resource_type=view.text("resource_type") or self._classify(provider, resource_id, "", ""),
            state=view.required_text("state"),
            attached_to=self._canonical(provider, view.text("attached_to")),
            created_at=view.optional_datetime("created_at"),
        )

    def _metric(self, view: _RowView, provider: Provider) -> MetricRecord:
        cpu = float(view.required_decimal("avg_cpu_pct"))
        if not CPU_PCT_RANGE[0] <= cpu <= CPU_PCT_RANGE[1]:
            raise ValidationError(f"avg_cpu_pct: {cpu} is outside {CPU_PCT_RANGE}")
        period_days = parse_int(view.required_text("period_days"), "period_days")
        if period_days <= 0:
            raise ValidationError("period_days: must be positive")
        return MetricRecord(
            provider=provider,
            resource_id=self._resource_id(view, provider),
            avg_cpu_pct=cpu,
            period_days=period_days,
        )
