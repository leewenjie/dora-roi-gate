# Hillmere EU DORA RoI Zero-Egress Gate

Deterministic, 100% offline/zero-egress validator, offline GLEIF LEI enricher, and ESA xBRL-CSV ZIP packager for the **EU Digital Operational Resilience Act (DORA) Register of Information (ITS (EU) 2024/2956)**.

- **2027 NCA Submission Window:** Reference date `2026-12-31`, NCA portals open **18 Jan - 31 Mar 2027**.
- **Zero-Egress Architecture:** Pure Python standard library at runtime. Confidential ICT vendor contracts, spend totals, and subcontractor graphs never leave your CI runner or air-gapped compliance workstation.
- **All 15 ESA Templates:** Validates `b_01.01` through `b_99.01`, ISO 7064 Mod 97-10 LEI check digits, cross-table foreign keys (`b_02.01` <-> `b_02.02` <-> `b_05.01` <-> `b_05.02` <-> `b_06.01` <-> `b_07.01`), DORA Annex III ICT service codes (`S01`-`S19`), and offline GLEIF LEI + ultimate parent enrichment.

## Quickstart (CLI)

```bash
python3 -m dora_gate.cli \
  --input-dir examples/sample_roi_pack \
  --lei-index examples/sample_lei_index.json \
  --package-zip \
  --output-dir dora-roi-out
```

## Commercial Offline GLEIF LEI + Ultimate Parent Pack

Hillmere Private Limited (Singapore ACRA UEN `201806463W`) licenses weekly-refreshed offline SQLite/Parquet GLEIF LEI + Ultimate Parent + UK/APAC entity snapshots (3.39M+ LEIs, 495k+ parent edges, zero personal PII) for air-gapped DORA RoI compliance teams.

- Enquiries: `enquiries@hillmerehouse.com`
- Docs: `https://hillmerehouse.com/products/`
