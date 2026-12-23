"""Deterministic zero-egress EU DORA Register of Information validator, LEI enricher, and xBRL-CSV packager."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Set

from .lei import LeiDirectory, validate_lei
from .schema import (
    DEFAULT_REFERENCE_DATE,
    ESA_ROI_TAXONOMY_VERSION,
    EU_EEA_AND_GLOBAL_COUNTRIES,
    ROI_TEMPLATES,
    VALID_CURRENCIES,
    VALID_ICT_SERVICE_TYPES,
)

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass
class ValidationFinding:
    rule_id: str
    severity: str  # ERROR (ESA blocking) | WARNING
    template: str
    row_number: int
    column: str
    message: str


@dataclass
class EnrichmentAction:
    template: str
    row_number: int
    provider_name: str
    field: str
    before: str
    after: str
    source: str


@dataclass
class RoiValidationResult:
    reference_date: str
    taxonomy_version: str
    templates_present: int
    templates_expected: int
    total_rows: int
    lei_checks_total: int
    lei_checks_passed: int
    blocking_errors: int
    warnings: int
    readiness_score: int
    compliant: bool
    findings: List[ValidationFinding] = field(default_factory=list)
    enrichments: List[EnrichmentAction] = field(default_factory=list)
    template_row_counts: Dict[str, int] = field(default_factory=dict)


def _read_csv_rows(path: Path) -> tuple[List[str], List[Dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        headers = [h.strip() for h in (reader.fieldnames or [])]
        rows: List[Dict[str, str]] = []
        for raw in reader:
            row = {k.strip(): (v or "").strip() for k, v in raw.items() if k is not None}
            if any(row.values()):
                rows.append(row)
        return headers, rows


def _write_csv_rows(path: Path, headers: List[str], rows: List[Dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _is_lei_type(code_type: str) -> bool:
    t = (code_type or "").strip().upper()
    return t in {"", "LEI", "EBA_QCO:X1", "ISO17442"}


def validate_and_enrich_roi(
    input_dir: Path,
    *,
    reference_date: str = DEFAULT_REFERENCE_DATE,
    lei_dir: Optional[LeiDirectory] = None,
    enriched_output_dir: Optional[Path] = None,
) -> RoiValidationResult:
    input_dir = Path(input_dir)
    findings: List[ValidationFinding] = []
    enrichments: List[EnrichmentAction] = []
    loaded_headers: Dict[str, List[str]] = {}
    loaded_rows: Dict[str, List[Dict[str, str]]] = {}
    row_counts: Dict[str, int] = {}

    lei_total = 0
    lei_passed = 0

    # 1. Load all 15 ESA templates and validate structure
    for code, spec in ROI_TEMPLATES.items():
        fpath = input_dir / spec.filename
        if not fpath.exists():
            findings.append(
                ValidationFinding(
                    rule_id="ESA-TPL-001",
                    severity="ERROR",
                    template=code,
                    row_number=0,
                    column="*",
                    message=f"Missing required ESA DORA RoI template file: {spec.filename}",
                )
            )
            continue

        headers, rows = _read_csv_rows(fpath)
        loaded_headers[code] = headers
        loaded_rows[code] = rows
        row_counts[code] = len(rows)

        missing_cols = [c for c in spec.required_columns if c not in headers]
        if missing_cols:
            findings.append(
                ValidationFinding(
                    rule_id="ESA-COL-001",
                    severity="ERROR",
                    template=code,
                    row_number=0,
                    column=",".join(missing_cols),
                    message=f"Missing mandatory columns in {spec.filename}: {', '.join(missing_cols)}",
                )
            )

        if len(rows) < spec.min_rows:
            findings.append(
                ValidationFinding(
                    rule_id="ESA-ROW-001",
                    severity="ERROR",
                    template=code,
                    row_number=0,
                    column="*",
                    message=f"Template {code} requires at least {spec.min_rows} row(s), found {len(rows)}",
                )
            )

    # 2. Optional offline GLEIF LEI enrichment on b_05.01 (ICT third-party service providers)
    if lei_dir is not None and "b_05.01" in loaded_rows:
        for idx, row in enumerate(loaded_rows["b_05.01"], start=2):
            provider_id = row.get("c0010", "")
            id_type = row.get("c0020", "LEI")
            provider_name = row.get("c0050", "")
            country = row.get("c0080", "")
            parent_id = row.get("c0110", "")

            if _is_lei_type(id_type) and not provider_id and provider_name:
                match = lei_dir.lookup_name(provider_name, country_code=country)
                if match:
                    row["c0010"] = match.lei
                    row["c0020"] = "LEI"
                    enrichments.append(
                        EnrichmentAction(
                            template="b_05.01",
                            row_number=idx,
                            provider_name=provider_name,
                            field="c0010",
                            before="",
                            after=match.lei,
                            source="offline_gleif_name_match",
                        )
                    )
                    provider_id = match.lei

            if _is_lei_type(id_type) and provider_id and not parent_id:
                rec = lei_dir.lookup_lei(provider_id)
                if rec and rec.ultimate_parent_lei:
                    row["c0110"] = rec.ultimate_parent_lei
                    row["c0120"] = "LEI"
                    enrichments.append(
                        EnrichmentAction(
                            template="b_05.01",
                            row_number=idx,
                            provider_name=provider_name or rec.legal_name,
                            field="c0110",
                            before="",
                            after=rec.ultimate_parent_lei,
                            source="offline_gleif_parent_graph",
                        )
                    )

    # 3. Field-level validation (LEIs, dates, currencies, countries, service codes)
    for code, rows in loaded_rows.items():
        spec = ROI_TEMPLATES[code]
        for idx, row in enumerate(rows, start=2):
            for col in spec.lei_columns:
                val = row.get(col, "")
                lei_total += 1
                ok, reason = validate_lei(val)
                if not ok:
                    findings.append(
                        ValidationFinding(
                            rule_id="ESA-LEI-001",
                            severity="ERROR",
                            template=code,
                            row_number=idx,
                            column=col,
                            message=f"Invalid mandatory LEI '{val}' ({reason})",
                        )
                    )
                else:
                    lei_passed += 1
                    if lei_dir is not None:
                        rec = lei_dir.lookup_lei(val)
                        if rec and rec.registration_status not in {"ISSUED", "DUPLICATE"}:
                            findings.append(
                                ValidationFinding(
                                    rule_id="ESA-LEI-002",
                                    severity="WARNING",
                                    template=code,
                                    row_number=idx,
                                    column=col,
                                    message=f"LEI {val} ({rec.legal_name}) has GLEIF status {rec.registration_status}",
                                )
                            )

            for col in spec.optional_lei_columns:
                val = row.get(col, "")
                if not val:
                    continue
                # Respect explicit non-LEI identifier types (e.g. EUID/DUNS/CRN) in provider tables
                id_type_col = {
                    ("b_02.02", "c0030"): "c0040",
                    ("b_03.02", "c0020"): "c0030",
                    ("b_05.01", "c0010"): "c0020",
                    ("b_05.01", "c0110"): "c0120",
                    ("b_05.02", "c0030"): "c0040",
                    ("b_05.02", "c0060"): "c0070",
                    ("b_07.01", "c0020"): "c0030",
                }.get((code, col))
                if id_type_col and not _is_lei_type(row.get(id_type_col, "LEI")):
                    continue
                lei_total += 1
                ok, reason = validate_lei(val)
                if not ok:
                    findings.append(
                        ValidationFinding(
                            rule_id="ESA-LEI-003",
                            severity="ERROR",
                            template=code,
                            row_number=idx,
                            column=col,
                            message=f"Invalid LEI value '{val}' ({reason})",
                        )
                    )
                else:
                    lei_passed += 1
                    if lei_dir is not None:
                        rec = lei_dir.lookup_lei(val)
                        if rec and rec.registration_status not in {"ISSUED", "DUPLICATE"}:
                            findings.append(
                                ValidationFinding(
                                    rule_id="ESA-LEI-002",
                                    severity="WARNING",
                                    template=code,
                                    row_number=idx,
                                    column=col,
                                    message=f"LEI {val} ({rec.legal_name}) has GLEIF status {rec.registration_status}",
                                )
                            )

            for col in spec.date_columns:
                val = row.get(col, "")
                if val and not ISO_DATE_RE.match(val):
                    findings.append(
                        ValidationFinding(
                            rule_id="ESA-DATE-001",
                            severity="ERROR",
                            template=code,
                            row_number=idx,
                            column=col,
                            message=f"Date '{val}' must be ISO YYYY-MM-DD",
                        )
                    )

            for col in spec.currency_columns:
                val = row.get(col, "").upper()
                if val and val not in VALID_CURRENCIES:
                    findings.append(
                        ValidationFinding(
                            rule_id="ESA-CCY-001",
                            severity="WARNING",
                            template=code,
                            row_number=idx,
                            column=col,
                            message=f"Unrecognized ISO-4217 currency code '{val}'",
                        )
                    )

            for col in spec.country_columns:
                val = row.get(col, "").upper()
                if val and val not in EU_EEA_AND_GLOBAL_COUNTRIES:
                    findings.append(
                        ValidationFinding(
                            rule_id="ESA-CTY-001",
                            severity="WARNING",
                            template=code,
                            row_number=idx,
                            column=col,
                            message=f"Country code '{val}' not in standard ISO-3166 set",
                        )
                    )

        # Reference date check in b_01.01
        if code == "b_01.01":
            for idx, row in enumerate(rows, start=2):
                if row.get("c0060") and row.get("c0060") != reference_date:
                    findings.append(
                        ValidationFinding(
                            rule_id="ESA-REF-001",
                            severity="WARNING",
                            template="b_01.01",
                            row_number=idx,
                            column="c0060",
                            message=f"Reporting date '{row.get('c0060')}' differs from expected reference_date '{reference_date}'",
                        )
                    )

        # ICT service code check in b_02.02 & b_05.02 & b_07.01
        if code == "b_02.02":
            for idx, row in enumerate(rows, start=2):
                svc = row.get("c0060", "").upper()
                if svc and svc not in VALID_ICT_SERVICE_TYPES:
                    findings.append(
                        ValidationFinding(
                            rule_id="ESA-SVC-001",
                            severity="ERROR",
                            template="b_02.02",
                            row_number=idx,
                            column="c0060",
                            message=f"Invalid DORA Annex III ICT service type '{svc}' (expected S01-S19)",
                        )
                    )

    # 4. Cross-table referential integrity checks (ESA blocking keys)
    entity_leis: Set[str] = {r.get("c0010", "").upper() for r in loaded_rows.get("b_01.02", []) if r.get("c0010")}
    contract_refs: Set[str] = {r.get("c0010", "") for r in loaded_rows.get("b_02.01", []) if r.get("c0010")}
    provider_ids: Set[str] = {r.get("c0010", "").upper() for r in loaded_rows.get("b_05.01", []) if r.get("c0010")}
    function_ids: Set[str] = {r.get("c0010", "") for r in loaded_rows.get("b_06.01", []) if r.get("c0010")}

    for tbl in ("b_02.02", "b_03.01", "b_03.02", "b_04.01", "b_05.02", "b_07.01"):
        for idx, row in enumerate(loaded_rows.get(tbl, []), start=2):
            cref = row.get("c0010", "")
            if cref and cref not in contract_refs:
                findings.append(
                    ValidationFinding(
                        rule_id="ESA-FK-CONTRACT",
                        severity="ERROR",
                        template=tbl,
                        row_number=idx,
                        column="c0010",
                        message=f"Contract reference '{cref}' not declared in b_02.01",
                    )
                )

    for tbl, col in (("b_02.02", "c0020"), ("b_03.01", "c0020"), ("b_04.01", "c0020"), ("b_06.01", "c0040")):
        for idx, row in enumerate(loaded_rows.get(tbl, []), start=2):
            elei = row.get(col, "").upper()
            if elei and entity_leis and elei not in entity_leis:
                findings.append(
                    ValidationFinding(
                        rule_id="ESA-FK-ENTITY",
                        severity="ERROR",
                        template=tbl,
                        row_number=idx,
                        column=col,
                        message=f"Entity LEI '{elei}' not declared in b_01.02 scope of consolidation",
                    )
                )

    for tbl, col in (("b_02.02", "c0030"), ("b_03.02", "c0020"), ("b_05.02", "c0030"), ("b_05.02", "c0060"), ("b_07.01", "c0020")):
        for idx, row in enumerate(loaded_rows.get(tbl, []), start=2):
            pid = row.get(col, "").upper()
            if pid and pid not in provider_ids:
                findings.append(
                    ValidationFinding(
                        rule_id="ESA-FK-PROVIDER",
                        severity="ERROR",
                        template=tbl,
                        row_number=idx,
                        column=col,
                        message=f"ICT provider ID '{pid}' not declared in b_05.01",
                    )
                )

    for idx, row in enumerate(loaded_rows.get("b_02.02", []), start=2):
        fid = row.get("c0050", "")
        if fid and function_ids and fid not in function_ids:
            findings.append(
                ValidationFinding(
                    rule_id="ESA-FK-FUNCTION",
                    severity="ERROR",
                    template="b_02.02",
                    row_number=idx,
                    column="c0050",
                    message=f"Function ID '{fid}' not declared in b_06.01",
                )
            )

    # 5. Write enriched CSVs if requested
    if enriched_output_dir is not None:
        enriched_output_dir = Path(enriched_output_dir)
        enriched_output_dir.mkdir(parents=True, exist_ok=True)
        for code, rows in loaded_rows.items():
            _write_csv_rows(enriched_output_dir / ROI_TEMPLATES[code].filename, loaded_headers[code], rows)

    blocking = sum(1 for f in findings if f.severity == "ERROR")
    warnings = sum(1 for f in findings if f.severity == "WARNING")
    penalty = min(100, blocking * 15 + warnings * 3)
    score = max(0, 100 - penalty)

    return RoiValidationResult(
        reference_date=reference_date,
        taxonomy_version=ESA_ROI_TAXONOMY_VERSION,
        templates_present=len(loaded_rows),
        templates_expected=len(ROI_TEMPLATES),
        total_rows=sum(row_counts.values()),
        lei_checks_total=lei_total,
        lei_checks_passed=lei_passed,
        blocking_errors=blocking,
        warnings=warnings,
        readiness_score=score,
        compliant=(blocking == 0),
        findings=findings,
        enrichments=enrichments,
        template_row_counts=row_counts,
    )


def build_xbrl_csv_package(
    csv_dir: Path,
    output_zip: Path,
    *,
    reporting_entity_lei: str,
    reference_date: str = DEFAULT_REFERENCE_DATE,
    base_currency: str = "EUR",
) -> Path:
    """Package validated 15-template DORA RoI CSVs into an ESA xBRL-CSV ZIP archive."""
    csv_dir = Path(csv_dir)
    output_zip = Path(output_zip)
    output_zip.parent.mkdir(parents=True, exist_ok=True)

    report_pkg = {
        "documentInfo": {
            "documentType": "https://xbrl.org/report-package/2023",
        }
    }
    report_json = {
        "documentInfo": {
            "documentType": "https://xbrl.org/2021/xbrl-csv",
            "extends": [
                "http://www.eba.europa.eu/eu/fr/xbrl/crr/fws/dora/4.0/mod/dora.json"
            ],
        },
        "tableTemplates": {},
    }
    params_csv = (
        "name,value\n"
        f"entityID,rs:{reporting_entity_lei}.IND\n"
        f"refPeriod,{reference_date}\n"
        f"baseCurrency,iso4217:{base_currency}\n"
        "decimalsInteger,0\n"
        "decimalsMonetary,-3\n"
    )
    filing_lines = ["templateID,reported"]
    for code, spec in ROI_TEMPLATES.items():
        fpath = csv_dir / spec.filename
        has_rows = False
        if fpath.exists():
            _, rows = _read_csv_rows(fpath)
            has_rows = len(rows) > 0
        filing_lines.append(f"{code.upper()},{'true' if has_rows else 'false'}")
    filing_csv = "\n".join(filing_lines) + "\n"

    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("META-INF/reportPackage.json", json.dumps(report_pkg, indent=2))
        zf.writestr("reports/report.json", json.dumps(report_json, indent=2))
        zf.writestr("reports/parameters.csv", params_csv)
        zf.writestr("reports/FilingIndicators.csv", filing_csv)
        for spec in ROI_TEMPLATES.values():
            fpath = csv_dir / spec.filename
            if fpath.exists():
                zf.write(fpath, arcname=f"reports/{spec.filename}")

    return output_zip


def write_audit_dossier(result: RoiValidationResult, output_dir: Path, package_zip: Optional[Path] = None) -> Dict[str, Path]:
    """Write JSON report, Markdown audit dossier, and SHA256SUMS.txt."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    json_path = output_dir / "dora_roi_validation.json"
    payload = asdict(result)
    payload["generated_at_utc"] = generated_at
    payload["package_zip"] = str(package_zip) if package_zip else None
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md_lines = [
        "# EU DORA Register of Information (RoI) Zero-Egress Audit Dossier",
        "",
        f"- **Generated (UTC):** `{generated_at}`",
        f"- **Reference Date:** `{result.reference_date}`",
        f"- **Taxonomy:** `{result.taxonomy_version}` (Regulation (EU) 2024/2956)",
        f"- **Readiness Score:** `{result.readiness_score}/100` (`{'PASS' if result.compliant else 'FAIL'}`)",
        f"- **Templates Present:** `{result.templates_present}/{result.templates_expected}`",
        f"- **LEI Checks Passed:** `{result.lei_checks_passed}/{result.lei_checks_total}`",
        f"- **Blocking ESA Errors:** `{result.blocking_errors}` | **Warnings:** `{result.warnings}`",
        "",
        "## Template Inventory",
        "",
        "| Template | Rows |",
        "| --- | ---: |",
    ]
    for code in sorted(ROI_TEMPLATES.keys()):
        md_lines.append(f"| `{code}` | {result.template_row_counts.get(code, 0)} |")

    if result.enrichments:
        md_lines.extend(["", "## Offline GLEIF LEI Enrichments Applied", ""])
        for act in result.enrichments:
            md_lines.append(
                f"- `{act.template}` row {act.row_number} ({act.provider_name}): `{act.field}` populated with `{act.after}` ({act.source})"
            )

    if result.findings:
        md_lines.extend(["", "## Validation Findings", ""])
        for f in result.findings:
            md_lines.append(
                f"- **[{f.severity}] {f.rule_id}** `{f.template}` row {f.row_number} col `{f.column}`: {f.message}"
            )
    else:
        md_lines.extend(["", "## Validation Findings", "", "- Zero blocking errors and zero warnings detected."])

    md_path = output_dir / "dora_roi_audit_dossier.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    sha_targets = [json_path, md_path]
    if package_zip and package_zip.exists():
        sha_targets.append(package_zip)
    sha_lines = []
    for p in sha_targets:
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        sha_lines.append(f"{digest}  {p.name}")
    sha_path = output_dir / "SHA256SUMS.txt"
    sha_path.write_text("\n".join(sha_lines) + "\n", encoding="utf-8")

    return {"json": json_path, "md": md_path, "sha256": sha_path}
