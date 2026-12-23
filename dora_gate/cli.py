"""CLI entry point for Hillmere EU DORA Register of Information (RoI) Zero-Egress Gate."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .lei import LeiDirectory
from .schema import DEFAULT_REFERENCE_DATE
from .validator import build_xbrl_csv_package, validate_and_enrich_roi, write_audit_dossier


def _write_github_outputs(values: dict[str, str]) -> None:
    out_file = os.environ.get("GITHUB_OUTPUT")
    if not out_file:
        return
    with open(out_file, "a", encoding="utf-8") as fh:
        for k, v in values.items():
            fh.write(f"{k}={v}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Zero-egress EU DORA Register of Information (RoI) xBRL-CSV validator, LEI enricher, and packager."
    )
    parser.add_argument("--input-dir", required=True, help="Directory containing ESA DORA RoI CSV templates (b_01.01.csv .. b_99.01.csv)")
    parser.add_argument("--reference-date", default=DEFAULT_REFERENCE_DATE, help="Expected reporting reference date (default 2026-12-31)")
    parser.add_argument("--lei-index", default="", help="Optional path to local offline GLEIF LEI JSON or SQLite index")
    parser.add_argument("--output-dir", default="dora-roi-out", help="Output directory for audit dossier, enriched CSVs, and xBRL-CSV ZIP")
    parser.add_argument("--package-zip", action="store_true", help="Emit NCA-ready xBRL-CSV report package ZIP")
    parser.add_argument("--base-currency", default="EUR", help="Base reporting currency for xBRL-CSV parameters.csv")
    parser.add_argument("--strict", action="store_true", help="Fail (exit 3) on warnings such as lapsed GLEIF LEIs")
    args = parser.parse_args(argv)

    in_dir = Path(args.input_dir)
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    lei_dir = LeiDirectory(Path(args.lei_index)) if args.lei_index else None
    enriched_dir = out_dir / "enriched_csv" if lei_dir is not None else None
    try:
        result = validate_and_enrich_roi(
            in_dir,
            reference_date=args.reference_date,
            lei_dir=lei_dir,
            enriched_output_dir=enriched_dir,
        )
    finally:
        if lei_dir is not None:
            lei_dir.close()

    pkg_zip = None
    if args.package_zip and result.compliant:
        source_dir = enriched_dir if enriched_dir is not None else in_dir
        b0101 = source_dir / "b_01.01.csv"
        reporting_lei = "00000000000000000000"
        if b0101.exists():
            lines = [ln.strip() for ln in b0101.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
            if len(lines) >= 2:
                reporting_lei = lines[1].split(",")[0].strip().strip('"')
        pkg_zip = build_xbrl_csv_package(
            source_dir,
            out_dir / f"dora_roi_{reporting_lei}_{args.reference_date}.zip",
            reporting_entity_lei=reporting_lei,
            reference_date=args.reference_date,
            base_currency=args.base_currency,
        )

    artifacts = write_audit_dossier(result, out_dir, package_zip=pkg_zip)
    _write_github_outputs(
        {
            "compliant": "true" if result.compliant else "false",
            "readiness_score": str(result.readiness_score),
            "blocking_errors": str(result.blocking_errors),
            "warnings": str(result.warnings),
            "enrichments_applied": str(len(result.enrichments)),
            "dossier_json": str(artifacts["json"]),
            "dossier_md": str(artifacts["md"]),
            "package_zip": str(pkg_zip or ""),
            "sha256_manifest": str(artifacts["sha256"]),
        }
    )

    print(
        f"DORA RoI Gate: score={result.readiness_score}/100 compliant={result.compliant} "
        f"errors={result.blocking_errors} warnings={result.warnings} "
        f"lei={result.lei_checks_passed}/{result.lei_checks_total} enrichments={len(result.enrichments)}"
    )
    if not result.compliant:
        return 2
    if args.strict and result.warnings > 0:
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
