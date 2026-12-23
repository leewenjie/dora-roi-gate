"""Tests for Hillmere EU DORA Register of Information (RoI) Zero-Egress Gate."""
from __future__ import annotations

import csv
import json
import zipfile
from pathlib import Path

import pytest

from dora_gate.cli import main as cli_main
from dora_gate.lei import LeiDirectory, compute_lei_check_digits, validate_lei
from dora_gate.schema import ROI_TEMPLATES
from dora_gate.validator import build_xbrl_csv_package, validate_and_enrich_roi


def _make_lei(prefix18: str) -> str:
    return prefix18 + compute_lei_check_digits(prefix18)


def _write_csv(path: Path, headers: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(headers)
        w.writerows(rows)


def _build_valid_roi_pack(root: Path, *, omit_provider_lei: bool = False, bad_subcontractor: bool = False) -> dict[str, str]:
    entity_lei = _make_lei("549300HILLMEREFIN0")
    cloud_lei = _make_lei("549300CLOUDPROV001")
    parent_lei = _make_lei("549300CLOUDHOLD001")
    sub_lei = _make_lei("549300SUBCDN000001")

    for code, spec in ROI_TEMPLATES.items():
        _write_csv(root / spec.filename, list(spec.required_columns), [])

    _write_csv(
        root / "b_01.01.csv",
        list(ROI_TEMPLATES["b_01.01"].required_columns),
        [[entity_lei, "Hillmere EU Capital S.A.", "LU", "Investment firm", "CSSF", "2026-12-31"]],
    )
    _write_csv(
        root / "b_01.02.csv",
        list(ROI_TEMPLATES["b_01.02"].required_columns),
        [[entity_lei, "Hillmere EU Capital S.A.", "LU", "Investment firm", "PARENT", "", "2026-12-31", "2020-01-01", "", "EUR", "25000000"]],
    )
    _write_csv(
        root / "b_02.01.csv",
        list(ROI_TEMPLATES["b_02.01"].required_columns),
        [["CTR-001", "STANDALONE", "", "EUR", "420000"]],
    )
    _write_csv(
        root / "b_02.02.csv",
        list(ROI_TEMPLATES["b_02.02"].required_columns),
        [[
            "CTR-001", entity_lei, cloud_lei, "LEI", "FN-001", "S06", "2025-01-01", "2028-12-31",
            "RENEWAL", "90", "90", "LU", "YES", "HIGH", "DE", "IE", "YES", "LOW",
        ]],
    )
    _write_csv(
        root / "b_03.01.csv",
        list(ROI_TEMPLATES["b_03.01"].required_columns),
        [["CTR-001", entity_lei]],
    )
    _write_csv(
        root / "b_03.02.csv",
        list(ROI_TEMPLATES["b_03.02"].required_columns),
        [["CTR-001", cloud_lei, "LEI"]],
    )
    _write_csv(
        root / "b_04.01.csv",
        list(ROI_TEMPLATES["b_04.01"].required_columns),
        [["CTR-001", entity_lei, "DIRECT", "YES"]],
    )
    _write_csv(
        root / "b_05.01.csv",
        list(ROI_TEMPLATES["b_05.01"].required_columns),
        [
            ["" if omit_provider_lei else cloud_lei, "LEI", "", "", "EuroCloud Infrastructure GmbH", "EuroCloud Infrastructure GmbH", "LEGAL_PERSON", "DE", "EUR", "420000", "", ""],
            [sub_lei, "LEI", "", "", "Nordic Edge CDN AB", "Nordic Edge CDN AB", "LEGAL_PERSON", "SE", "EUR", "80000", parent_lei, "LEI"],
        ],
    )
    sub_target = _make_lei("549300UNKNOWN99999") if bad_subcontractor else sub_lei
    _write_csv(
        root / "b_05.02.csv",
        list(ROI_TEMPLATES["b_05.02"].required_columns),
        [["CTR-001", "S06", cloud_lei, "LEI", "1", sub_target, "LEI"]],
    )
    _write_csv(
        root / "b_06.01.csv",
        list(ROI_TEMPLATES["b_06.01"].required_columns),
        [["FN-001", "PORTFOLIO_ADMIN", "Core Trade Ledger", entity_lei, "CRITICAL_OR_IMPORTANT", "Regulatory reporting", "2026-11-15", "4", "1", "HIGH"]],
    )
    _write_csv(
        root / "b_07.01.csv",
        list(ROI_TEMPLATES["b_07.01"].required_columns),
        [["CTR-001", cloud_lei, "LEI", "S06", "MEDIUM", "PARTIAL", "2026-10-01", "YES", "2026-10-01", "YES", "HIGH"]],
    )
    return {"entity_lei": entity_lei, "cloud_lei": cloud_lei, "parent_lei": parent_lei, "sub_lei": sub_lei}


def test_lei_iso7064_checksum() -> None:
    good = _make_lei("549300ABCD12345678")
    assert validate_lei(good) == (True, "ok")
    bad = good[:-1] + ("0" if good[-1] != "0" else "1")
    ok, reason = validate_lei(bad)
    assert not ok
    assert reason == "invalid_iso7064_checksum"


def test_valid_15_template_pack_and_zip(tmp_path: Path) -> None:
    roi_dir = tmp_path / "roi"
    ids = _build_valid_roi_pack(roi_dir)
    res = validate_and_enrich_roi(roi_dir, reference_date="2026-12-31")
    assert res.compliant is True
    assert res.readiness_score == 100
    assert res.blocking_errors == 0
    assert res.templates_present == 15

    zpath = build_xbrl_csv_package(roi_dir, tmp_path / "out.zip", reporting_entity_lei=ids["entity_lei"])
    with zipfile.ZipFile(zpath, "r") as zf:
        names = set(zf.namelist())
        assert "META-INF/reportPackage.json" in names
        assert "reports/report.json" in names
        assert "reports/parameters.csv" in names
        assert "reports/FilingIndicators.csv" in names
        assert "reports/b_05.01.csv" in names


def test_offline_gleif_lei_and_parent_enrichment(tmp_path: Path) -> None:
    roi_dir = tmp_path / "roi"
    ids = _build_valid_roi_pack(roi_dir, omit_provider_lei=True)
    index_path = tmp_path / "lei_index.json"
    index_path.write_text(
        json.dumps(
            {
                "records": [
                    {
                        "lei": ids["cloud_lei"],
                        "legal_name": "EuroCloud Infrastructure GmbH",
                        "country_code": "DE",
                        "entity_status": "ACTIVE",
                        "registration_status": "ISSUED",
                        "ultimate_parent_lei": ids["parent_lei"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    lei_dir = LeiDirectory(index_path)
    out_csv = tmp_path / "enriched"
    res = validate_and_enrich_roi(roi_dir, lei_dir=lei_dir, enriched_output_dir=out_csv)
    assert res.compliant is True
    assert len(res.enrichments) == 2
    enriched_text = (out_csv / "b_05.01.csv").read_text(encoding="utf-8")
    assert ids["cloud_lei"] in enriched_text
    assert ids["parent_lei"] in enriched_text


def test_detects_broken_subcontractor_foreign_key(tmp_path: Path) -> None:
    roi_dir = tmp_path / "roi"
    _build_valid_roi_pack(roi_dir, bad_subcontractor=True)
    res = validate_and_enrich_roi(roi_dir)
    assert res.compliant is False
    assert any(f.rule_id == "ESA-FK-PROVIDER" and f.template == "b_05.02" for f in res.findings)


def test_cli_end_to_end(tmp_path: Path) -> None:
    roi_dir = tmp_path / "roi"
    out_dir = tmp_path / "out"
    _build_valid_roi_pack(roi_dir)
    rc = cli_main(["--input-dir", str(roi_dir), "--package-zip", "--output-dir", str(out_dir)])
    assert rc == 0
    assert (out_dir / "dora_roi_validation.json").exists()
    assert (out_dir / "dora_roi_audit_dossier.md").exists()
    assert (out_dir / "SHA256SUMS.txt").exists()
    assert list(out_dir.glob("dora_roi_*.zip"))
