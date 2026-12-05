# Feature: Sample Data Generator

| Field | Value |
|---|---|
| Status | Done |
| Owner | Claude (Lead Architect session) |
| Last updated | 2026-12-05 |

## 1. Pre-Implementation Assessment (AGENTS.md §2)
1. **Problem & scope:** produce reproducible AWS and Azure billing exports, inventory and metrics with **known, planted waste** and **decoys**, so that ingestion and rules (M2/M3) can be tested against exact expectations. **Out of scope:** realistic pricing for every SKU, Parquet/gzip, CUR 2.0 columns.
2. **Acceptance criteria:**
   - A fixed seed gives byte-identical output.
   - No real account IDs.
   - Exactly 13 planted findings: AWS 3 unattached volumes, 2 IdleAddress IPs, 2 idle EC2 (1–3% CPU), 2 snapshots billed ≥ 90 days; Azure 2 unattached disks, 1 idle VM, 1 unassociated public IP.
   - Decoys are present.
   - `expected_findings.json` is written.
   - The script prints a summary.
3. **Architecture fit:**
   - `scripts/generate_samples.py`: the CLI.
   - `scripts/sample_generator/`: `config`, `model`, `aws`, `azure`, `expectations` and `writers` modules, one responsibility each.
   - `config/sample_data.yaml`: all tunables.
   - The generator is dev tooling, not part of `app/`.
4. **Interfaces:** `generate(cfg, output_dir) -> GenerationResult`, plus one scenario builder per provider with a `build() -> ProviderScenario` method.
5. **Configuration:** `config/sample_data.yaml` holds the seed, period, prices, counts, CPU ranges, snapshot ages, the expectations map and placeholder IDs. It is validated by Pydantic (`extra="forbid"`).
6. **Data:** about 2.4k AWS rows and 1.1k Azure rows (120 days, daily).
7. **Failure modes:**
   - An invalid config fails fast with a Pydantic `ValidationError`.
   - I/O errors propagate as `OSError`.
8. **Security:**
   - Uses the AWS documentation example account `123456789012` and an all-zero Azure subscription UUID.
   - YAML is loaded with `yaml.safe_load`.
   - The RNG is non-cryptographic on purpose (synthetic data only).
9. **Performance:** O(resources × days), which is trivial at this size.
10. **Test plan:** `tests/unit/test_sample_generator.py` checks exact counts, decoys, CPU ranges, snapshot ages, determinism and placeholder IDs.
11. **Risks & alternatives:** Faker or Mimesis were considered and rejected, because they add a dependency with no benefit at this size.
12. **Docs impact:** this file, the README, `CHANGELOG.md`.

## 2. What gets planted (seed 20261205, period 2026-08-03 → 2026-11-30, 120 days)
| Provider | Role | Count | Expected finding | Signal the rule will use |
|---|---|---|---|---|
| AWS | `unattached_volume` (gp3, gp2, st1) | 3 | `unattached_disk` / high | `describe-volumes` `State=available`, empty `Attachments` |
| AWS | `idle_public_ip` | 2 | `idle_public_ip` / high | Usage type `PublicIPv4:IdleAddress` (explicit) |
| AWS | `idle_instance` (t3.medium) | 2 | `idle_vm` / high | `metrics.csv` CPU 1–3% while `BoxUsage` billed 24h/day |
| AWS | `old_snapshot` | 2 | `old_snapshot` / suspected | Billed continuously for 120 and 95 days (≥ 90). Billing only, no inventory. |
| Azure | `unattached_disk` | 2 | `unattached_disk` / high | `az disk list` `diskState=Unattached`, `managedBy=null` |
| Azure | `idle_vm` | 1 | `idle_vm` / high | CPU 1–3% |
| Azure | `unassociated_public_ip` | 1 | `idle_public_ip` / suspected | Billing only: the IP sits in a resource group (`rg-legacy-network`) with no billed VM. See note N3. |

**Decoys (must NOT be flagged):**

| Provider | Role | Count | Notes |
|---|---|---|---|
| AWS | `attached_volume` | 4 | Root volumes, `in-use` |
| AWS | `busy_instance` | 2 | About 40% CPU, with daily data transfer |
| AWS | `in_use_public_ip` | 2 | `PublicIPv4:InUseAddress` |
| AWS | `young_snapshot` | 1 | Billed for 30 days |
| AWS | `s3_bucket` | 1 | Noise |
| Azure | `attached_disk` | 2 | OS disks |
| Azure | `busy_vm` | 1 | About 40% CPU |
| Azure | `associated_public_ip` | 2 | One per VM, in the VM's resource group |

## 3. Realism notes (things the normalizers and rules must handle)
- **N1:** usage types in AWS regions other than us-east-1 carry a region prefix (`EU-EBS:VolumeUsage.gp3`, `EU-PublicIPv4:IdleAddress`). The prefix map is in config, and rules must match with an optional prefix.
- **N2:** Azure cost exports use **lower-cased** ARM IDs, while `az disk list` and the metrics keep the original casing (`resourceGroups/RG-APP-IDLE-01`). Joins must be case-insensitive. `expected_findings.json` uses the lower-cased form.
- **N3 (decided 2026-12-05, C4: resource-group rule):** the requested Azure billing columns (`ResourceId`, `MeterCategory`, `ResourceGroup`, `ResourceLocation`, `Date`, `CostInBillingCurrency`) contain no association signal for public IPs. The planted IP is therefore detectable by billing alone **only** through a resource-group heuristic: a public IP in a resource group with no billed VM. This refines the rule in PROJECT_PLAN §5 ("billed with no bandwidth"), whose signal isn't present in these columns. It is to be confirmed in M3.
- **N4:** snapshots appear in CUR as ARNs (`arn:aws:ec2:<region>:<account>:snapshot/snap-…`). Public IPv4 charges use product code `AmazonVPC` and allocation IDs (`eipalloc-…`).
- **N5:** Azure `Date` is `MM/DD/YYYY`. AWS `UsageStartDate` is ISO-8601 UTC.
- **N7 (extended 2026-12-05, C3/C5):** billing files carry extra real-world columns.
  - AWS: `lineItem/UsageAmount`, `lineItem/CurrencyCode` and `lineItem/LineItemType`, plus one account-level **Tax** line per month with an empty `ResourceId`. Ingestion must skip non-usage lines (R7).
  - Azure: `MeterSubCategory`, `Quantity` and `BillingCurrency`.
  - JSON billing: `aws_billing.json` is an array of CUR records with the same keys and string values as the CSV. `azure_billing.json` follows the Usage Details REST API shape (`{"value": [{"id", "name", "type", "kind", "properties": {...}}]}`) with camelCase properties, numeric cost and quantity, and ISO dates.
- **N6:** `describe-volumes` covers volumes only, and `az disk list` covers disks only. There is no inventory for IPs, instances or snapshots, so those rules rely on billing signals and metrics.

## 4. Usage
```powershell
python -m uv run python scripts/generate_samples.py            # writes sample_data/
python -m uv run python scripts/generate_samples.py --output C:\temp\samples
```

## 5. Change History
| Date | Change |
|---|---|
| 2026-12-05 | Initial generator (M2, part 1). |
| 2026-12-05 | Extra billing columns, AWS Tax lines, JSON billing files (C3, C5). |
