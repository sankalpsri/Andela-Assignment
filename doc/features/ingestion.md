# Feature: Ingestion (uploads → normalized records)

| Field | Value |
|---|---|
| Status | Done (M2) |
| Owner | Claude (Lead Architect session) |
| Last updated | 2026-12-05 |

## 1. Pre-Implementation Assessment (AGENTS.md §2)
1. **Problem & scope:** accept uploaded billing, inventory and metrics files (CSV/JSON) for AWS and Azure, detect their format, normalize them into the FOCUS-inspired tables, and report accepted, skipped and rejected rows. **Out of scope:** Parquet (R11; gzip was added in M8), CUR files without resource IDs (rows are skipped), and API-key auth (M4).
2. **Acceptance criteria:**
   - All 7 data files in `sample_data/` ingest through `POST /api/v1/uploads` and are auto-detected.
   - Row counts match the generator. AWS Tax lines are skipped.
   - Azure IDs are lower-cased (G2), so inventory, metrics and billing IDs join.
   - Re-uploading the same file returns 409.
   - An overlapping export (the same data as JSON after CSV) does not duplicate line items (R6).
   - Oversized files return 413 and unknown formats return 422.
3. **Architecture fit:**
   - `app/core/ingestion/` (pure): schema config, readers, `MappedNormalizer`, `ResourceTypeClassifier`, registries and `UploadService`.
   - `app/db/repositories.py` + `unit_of_work.py` implement the core ports.
   - `app/api/routes/uploads.py` is the transport.
   - `app/bootstrap.py` does the wiring.
4. **Interfaces:**
   - `RecordReader` and `Normalizer` (extended with `name` and `provider`).
   - `UploadRepository`, `RecordSink`, `IngestionRepositories` and `UnitOfWork` (new ports in `app/core/interfaces.py`).
   - Endpoints: `POST /uploads`, `GET /uploads`, `GET /uploads/{id}`.
5. **Configuration:**
   - `ingestion.schemas_file`, `ingestion.max_upload_mb`, `ingestion.chunk_size`, `ingestion.rejected_sample_size`, `ingestion.json_envelopes`, `pagination.default_limit`, `pagination.max_limit`.
   - **Every export format is described in `config/ingestion_schemas.yaml`:** column paths, signature, date formats, skip filters, constants, resource-type rules and ID casing.
6. **Data:** no schema change. Line items are upserted on the natural key (R6), and inventory and metrics on `(provider, resource_id)`.
7. **Failure modes:**

   | Failure | Handling |
   |---|---|
   | File > `max_upload_mb` | `PayloadTooLargeError` → 413 |
   | Unknown extension or format, empty file, malformed CSV/JSON | `ValidationError` → 422 |
   | Explicit provider contradicts the detected format | `ValidationError` → 422 |
   | Same file (SHA-256) already uploaded | `ConflictError` → 409 |
   | Bad row (missing field, bad number or date) | Counted as rejected; up to N samples with row number and reason are kept. The upload continues. |
   | Non-usage row (Tax, no resource ID) | Counted as skipped |
   | DB failure mid-upload | One transaction, so the whole upload rolls back (`PersistenceError` → 503) |
8. **Security:**
   - Size cap before parsing.
   - `json.load` with `parse_float=Decimal`. There is no `eval` or pickle, and YAML uses `safe_load`.
   - Filenames are only stored, never used as paths.
   - Row values are never logged; only counts are logged.
9. **Performance:**
   - O(rows). CSV is streamed; JSON is parsed whole within the size cap.
   - Rows are written in chunks of `chunk_size`, deduplicated by key within each chunk, as one bulk upsert per chunk.
   - About 2.4k rows ingest in well under a second.
10. **Test plan:**
    - Unit: readers, path resolution, date and decimal parsing, the classifier, detection for every sample file, and skipping and rejecting rows.
    - Integration: ingest all samples, duplicate and overlap behaviour, rollback.
    - API: 201, 409, 413, 422, list and get.
11. **Risks & alternatives:** a hand-written normalizer class per format was rejected. One config-driven `MappedNormalizer` keeps formats data-only, so adding CUR 2.0 or another export is a YAML change. Streaming JSON with `ijson` is deferred to keep dependencies small.
12. **Docs impact:** this file, `configuration.md`, `api.md`, `architecture.md`, `CHANGELOG.md`.

## 2. Design
```
UploadService.ingest(filename, content, kind, provider?)
  ├─ size check ─► sha256 ─► ReaderRegistry.for_filename ─► first row
  ├─ NormalizerRegistry.detect(kind, provider, first_row)   # signature match, no if/else on formats
  └─ UnitOfWork: duplicate check ─► create upload ─► for chunk: normalize ─► sink[kind].upsert ─► set counts
```
- **`MappedNormalizer(schema)`** works for every format. Fields are dotted paths (`properties.resourceId`, `Attachments.0.InstanceId`), and a list of paths is tried in order. Records are built through a `kind → builder` map.
- **Skips:**
  - `include_only` (e.g. `lineItem/LineItemType ∈ {Usage, DiscountedUsage, SavingsPlanCoveredUsage}`, R7).
  - `skip_if_missing` (e.g. no resource ID).
- **Provider:** fixed per schema, or read per row (`provider_field`) for mixed metrics files (C2).
- **IDs:** canonicalized per provider by `id_case` (`azure: lower`; G2), including `attached_to`.
- **`resource_type`:** comes from ordered regex rules per provider over `resource_id` and `usage_type`. The patterns allow region prefixes such as `EU-` (G3, G5). Inventory schemas set it as a constant.
- **Dates:** each schema lists its formats; `iso` means `datetime.fromisoformat` (Python 3.11+ accepts `Z` and Azure's 7-digit fractions directly). Values without a timezone are taken as UTC.

## 3. Supported formats (`config/ingestion_schemas.yaml`)
| Schema | Kind | Provider | Detected by |
|---|---|---|---|
| `aws_cur_legacy` | billing | aws | `lineItem/ResourceId`, `lineItem/UsageType`, `lineItem/UnblendedCost` (CSV or JSON records) |
| `aws_cur_2` | billing | aws | `line_item_resource_id`, `line_item_usage_type`, `line_item_unblended_cost` |
| `azure_cost_details_csv` | billing | azure | `ResourceId`, `MeterCategory`, `CostInBillingCurrency` |
| `azure_usage_details_json` | billing | azure | `properties.resourceId`, `properties.costInBillingCurrency` |
| `aws_describe_volumes` | inventory | aws | `VolumeId`, `State`, `Attachments` (in the `Volumes` envelope) |
| `azure_disk_list` | inventory | azure | `id`, `diskState`, `managedBy` |
| `metrics_generic` | metrics | per row | `provider`, `resource_id`, `avg_cpu_pct`, `period_days` |

## 4. API
See [api.md](../api.md).

## 5. Change History
| Date | Change |
|---|---|
| 2026-12-05 | Initial ingestion (M2). |
| 2026-12-06 | `kind` is optional: when omitted, the kind of the detected format is used; columns matching formats of more than one kind give 422 asking for the kind. |
| 2026-12-06 | Tests added; docs aligned (date parsing note, 7 data files). |
| 2026-12-06 | M8: `GzipReader` accepts `.csv.gz` / `.json.gz` (uploads and cloud sync), capped at `INGESTION__MAX_UPLOAD_MB` after decompression (413), corrupt gzip → 422. |

## 6. Tests
- `tests/unit/test_ingestion_fields.py`, `test_ingestion_readers.py`, `test_normalizers.py`: paths, parsing, readers, detection, skip and reject rules, config errors.
- `tests/integration/test_upload_service.py`: every sample file, duplicate, R6 overlap, Azure ID joins, rejected samples, rollback.
- `tests/api/test_uploads_api.py`: 201, 409, 413, 422, list, get, 404, pagination cap.
