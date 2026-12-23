"""ISO 17442 LEI validation (ISO 7064 Mod 97-10) and offline GLEIF enrichment."""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

LEI_RE = re.compile(r"^[0-9A-Z]{18}[0-9]{2}$")
NON_ALNUM_RE = re.compile(r"[^A-Z0-9]+")


def normalize_entity_name(name: str) -> str:
    """Normalize a corporate name for deterministic offline matching."""
    cleaned = NON_ALNUM_RE.sub(" ", (name or "").upper()).strip()
    return re.sub(r"\s+", " ", cleaned)


def compute_lei_check_digits(prefix18: str) -> str:
    """Compute the 2-digit ISO 7064 Mod 97-10 check digits for an 18-char LEI prefix."""
    p = (prefix18 or "").strip().upper()
    if len(p) != 18 or not re.match(r"^[0-9A-Z]{18}$", p):
        raise ValueError(f"Invalid 18-char LEI prefix: {prefix18!r}")
    expanded = []
    for ch in p + "00":
        if ch.isdigit():
            expanded.append(ch)
        else:
            expanded.append(str(ord(ch) - 55))
    rem = int("".join(expanded)) % 97
    check = 98 - rem
    return f"{check:02d}"


def validate_lei(lei: str) -> tuple[bool, str]:
    """Validate format and ISO 7064 Mod 97-10 checksum of a 20-char GLEIF LEI."""
    raw = (lei or "").strip().upper()
    if not raw:
        return False, "empty_lei"
    if len(raw) != 20:
        return False, f"invalid_length_{len(raw)}"
    if not LEI_RE.match(raw):
        return False, "invalid_characters"
    expanded = []
    for ch in raw:
        if ch.isdigit():
            expanded.append(ch)
        else:
            expanded.append(str(ord(ch) - 55))
    if int("".join(expanded)) % 97 != 1:
        return False, "invalid_iso7064_checksum"
    return True, "ok"


@dataclass(frozen=True)
class LeiRecord:
    lei: str
    legal_name: str
    country_code: str
    entity_status: str
    registration_status: str
    ultimate_parent_lei: str = ""


class LeiDirectory:
    """Offline zero-egress LEI directory backed by JSON or SQLite."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self._by_lei: Dict[str, LeiRecord] = {}
        self._by_norm_name: Dict[str, LeiRecord] = {}
        self._conn: Optional[sqlite3.Connection] = None
        if path is not None:
            self.load(path)

    def load(self, path: Path) -> None:
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"LEI index not found: {p}")
        if p.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
            self._conn = sqlite3.connect(str(p))
            return
        data = json.loads(p.read_text(encoding="utf-8"))
        rows = data.get("records", data) if isinstance(data, dict) else data
        for r in rows:
            rec = LeiRecord(
                lei=str(r.get("lei", "")).strip().upper(),
                legal_name=str(r.get("legal_name", "")).strip(),
                country_code=str(r.get("country_code", "")).strip().upper(),
                entity_status=str(r.get("entity_status", "ACTIVE")).strip().upper(),
                registration_status=str(r.get("registration_status", "ISSUED")).strip().upper(),
                ultimate_parent_lei=str(r.get("ultimate_parent_lei", "")).strip().upper(),
            )
            if rec.lei:
                self._by_lei[rec.lei] = rec
                norm = normalize_entity_name(rec.legal_name)
                if norm and norm not in self._by_norm_name:
                    self._by_norm_name[norm] = rec

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def lookup_lei(self, lei: str) -> Optional[LeiRecord]:
        key = (lei or "").strip().upper()
        if not key:
            return None
        if key in self._by_lei:
            return self._by_lei[key]
        if self._conn is not None:
            cur = self._conn.execute(
                "SELECT lei, legal_name, country_code, entity_status, registration_status, ultimate_parent_lei "
                "FROM lei_records WHERE lei = ? LIMIT 1",
                (key,),
            )
            row = cur.fetchone()
            if row:
                return LeiRecord(*[str(x or "") for x in row])
        return None

    def lookup_name(self, name: str, country_code: str = "") -> Optional[LeiRecord]:
        norm = normalize_entity_name(name)
        if not norm:
            return None
        if norm in self._by_norm_name:
            rec = self._by_norm_name[norm]
            if not country_code or not rec.country_code or rec.country_code == country_code.upper():
                return rec
        if self._conn is not None:
            if country_code:
                cur = self._conn.execute(
                    "SELECT lei, legal_name, country_code, entity_status, registration_status, ultimate_parent_lei "
                    "FROM lei_records WHERE norm_name = ? AND country_code = ? ORDER BY registration_status='ISSUED' DESC LIMIT 1",
                    (norm, country_code.upper()),
                )
                row = cur.fetchone()
                if row:
                    return LeiRecord(*[str(x or "") for x in row])
            cur = self._conn.execute(
                "SELECT lei, legal_name, country_code, entity_status, registration_status, ultimate_parent_lei "
                "FROM lei_records WHERE norm_name = ? ORDER BY registration_status='ISSUED' DESC LIMIT 1",
                (norm,),
            )
            row = cur.fetchone()
            if row:
                return LeiRecord(*[str(x or "") for x in row])
        return None
