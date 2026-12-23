"""ESA DORA ITS (EU) 2024/2956 Register of Information (15 xBRL-CSV templates) schema definitions."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple

ESA_ROI_TAXONOMY_VERSION = "2024-2956-v1.0"
DEFAULT_REFERENCE_DATE = "2026-12-31"

VALID_ICT_SERVICE_TYPES = {f"S{i:02d}" for i in range(1, 20)}
VALID_CRITICALITY = {"eba_ZZ:x794", "eba_ZZ:x795", "CRITICAL_OR_IMPORTANT", "NON_CRITICAL", "YES", "NO"}
VALID_CURRENCIES = {
    "EUR", "USD", "GBP", "CHF", "SEK", "NOK", "DKK", "PLN", "CZK", "HUF",
    "RON", "BGN", "JPY", "SGD", "AUD", "CAD", "HKD", "INR", "KRW",
}
EU_EEA_AND_GLOBAL_COUNTRIES = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU",
    "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES",
    "SE", "IS", "LI", "NO", "GB", "CH", "US", "SG", "JP", "KR", "IN", "AU", "CA",
    "HK", "TW", "AE", "IL", "BR", "MX", "CN",
}


@dataclass(frozen=True)
class TemplateSpec:
    code: str
    filename: str
    title: str
    required_columns: Tuple[str, ...]
    lei_columns: Tuple[str, ...] = ()
    optional_lei_columns: Tuple[str, ...] = ()
    date_columns: Tuple[str, ...] = ()
    currency_columns: Tuple[str, ...] = ()
    country_columns: Tuple[str, ...] = ()
    min_rows: int = 0


# All 15 official ESA DORA Register of Information xBRL-CSV templates
ROI_TEMPLATES: Dict[str, TemplateSpec] = {
    "b_01.01": TemplateSpec(
        code="b_01.01",
        filename="b_01.01.csv",
        title="Entity maintaining the register of information",
        required_columns=("c0010", "c0020", "c0030", "c0040", "c0050", "c0060"),
        lei_columns=("c0010",),
        country_columns=("c0030",),
        date_columns=("c0060",),
        min_rows=1,
    ),
    "b_01.02": TemplateSpec(
        code="b_01.02",
        filename="b_01.02.csv",
        title="List of entities within the scope of consolidation",
        required_columns=("c0010", "c0020", "c0030", "c0040", "c0050", "c0060", "c0070", "c0080", "c0090", "c0100", "c0110"),
        lei_columns=("c0010",),
        optional_lei_columns=("c0060",),
        country_columns=("c0030",),
        currency_columns=("c0100",),
        date_columns=("c0070",),
        min_rows=1,
    ),
    "b_01.03": TemplateSpec(
        code="b_01.03",
        filename="b_01.03.csv",
        title="List of branches",
        required_columns=("c0010", "c0020", "c0030", "c0040"),
        lei_columns=("c0020",),
        country_columns=("c0040",),
        min_rows=0,
    ),
    "b_02.01": TemplateSpec(
        code="b_02.01",
        filename="b_02.01.csv",
        title="Contractual arrangements - General information",
        required_columns=("c0010", "c0020", "c0030", "c0040", "c0050"),
        currency_columns=("c0040",),
        min_rows=1,
    ),
    "b_02.02": TemplateSpec(
        code="b_02.02",
        filename="b_02.02.csv",
        title="Contractual arrangements - Specific information",
        required_columns=(
            "c0010", "c0020", "c0030", "c0040", "c0050", "c0060", "c0070",
            "c0080", "c0090", "c0100", "c0110", "c0120", "c0130", "c0140",
            "c0150", "c0160", "c0170", "c0180",
        ),
        lei_columns=("c0020",),
        optional_lei_columns=("c0030",),
        date_columns=("c0070", "c0080"),
        country_columns=("c0120", "c0150", "c0160"),
        min_rows=1,
    ),
    "b_02.03": TemplateSpec(
        code="b_02.03",
        filename="b_02.03.csv",
        title="List of intra-group contractual arrangements",
        required_columns=("c0010", "c0020", "c0030"),
        min_rows=0,
    ),
    "b_03.01": TemplateSpec(
        code="b_03.01",
        filename="b_03.01.csv",
        title="Entities signing the contractual arrangements for receiving ICT services",
        required_columns=("c0010", "c0020"),
        lei_columns=("c0020",),
        min_rows=1,
    ),
    "b_03.02": TemplateSpec(
        code="b_03.02",
        filename="b_03.02.csv",
        title="ICT third-party service providers signing the contractual arrangements",
        required_columns=("c0010", "c0020", "c0030"),
        optional_lei_columns=("c0020",),
        min_rows=1,
    ),
    "b_03.03": TemplateSpec(
        code="b_03.03",
        filename="b_03.03.csv",
        title="Entities signing the contractual arrangements for providing ICT services",
        required_columns=("c0010", "c0020"),
        lei_columns=("c0020",),
        min_rows=0,
    ),
    "b_04.01": TemplateSpec(
        code="b_04.01",
        filename="b_04.01.csv",
        title="Entities making use of the ICT services",
        required_columns=("c0010", "c0020", "c0030", "c0040"),
        lei_columns=("c0020",),
        min_rows=1,
    ),
    "b_05.01": TemplateSpec(
        code="b_05.01",
        filename="b_05.01.csv",
        title="ICT third-party service provider identification",
        required_columns=("c0010", "c0020", "c0030", "c0040", "c0050", "c0060", "c0070", "c0080", "c0090", "c0100", "c0110", "c0120"),
        optional_lei_columns=("c0010", "c0110"),
        country_columns=("c0080",),
        currency_columns=("c0090",),
        min_rows=1,
    ),
    "b_05.02": TemplateSpec(
        code="b_05.02",
        filename="b_05.02.csv",
        title="ICT service supply chains (subcontracting)",
        required_columns=("c0010", "c0020", "c0030", "c0040", "c0050", "c0060", "c0070"),
        optional_lei_columns=("c0030", "c0060"),
        min_rows=0,
    ),
    "b_06.01": TemplateSpec(
        code="b_06.01",
        filename="b_06.01.csv",
        title="Functions identification",
        required_columns=("c0010", "c0020", "c0030", "c0040", "c0050", "c0060", "c0070", "c0080", "c0090", "c0100"),
        lei_columns=("c0040",),
        date_columns=("c0070",),
        min_rows=1,
    ),
    "b_07.01": TemplateSpec(
        code="b_07.01",
        filename="b_07.01.csv",
        title="Assessments of the ICT services",
        required_columns=("c0010", "c0020", "c0030", "c0040", "c0050", "c0060", "c0070", "c0080", "c0090", "c0100", "c0110"),
        optional_lei_columns=("c0020",),
        date_columns=("c0090",),
        min_rows=1,
    ),
    "b_99.01": TemplateSpec(
        code="b_99.01",
        filename="b_99.01.csv",
        title="Definitions from entities making use of the ICT services",
        required_columns=("c0010", "c0020"),
        min_rows=0,
    ),
}
