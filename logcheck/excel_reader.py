"""Membaca file Excel logging (sheet LOGGING*, RECOVERY) menjadi struktur data."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import openpyxl

EXCEL_ERRORS = ("#VALUE!", "#REF!", "#DIV/0!", "#N/A", "#NAME?", "#NUM!", "#NULL!")


def to_num(v: Any) -> float | None:
    """'35,00 M' -> 35.0, '97,31%' -> 97.31, 1 -> 1.0, '' -> None."""
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().upper().replace("%", "").replace("M", "").strip()
    if not s:
        return None
    s = s.replace(" ", "")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def to_str(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def norm(s: Any) -> str:
    return re.sub(r"\s+", " ", to_str(s)).strip().lower()


@dataclass
class Sample:
    sheet: str
    row: int
    depth_from: float | None
    depth_to: float | None
    length: float | None
    rec: float | None
    major: str
    minor: str
    minor_pct: float | None
    rock_pct: float | None
    rock_type: str
    sample_id: str
    minerals: list[str]
    wd_major: float | None
    wd_minor: float | None
    serp: str
    remark: str
    raw: dict = field(default_factory=dict)

    @property
    def interval(self) -> float | None:
        if self.depth_from is None or self.depth_to is None:
            return None
        return round(self.depth_to - self.depth_from, 4)

    @property
    def is_blank(self) -> bool:
        return "BLANK" in self.remark.upper()

    @property
    def ref(self) -> str:
        return f"{self.sheet}!baris {self.row}"

    def to_dict(self) -> dict:
        return {
            "sheet": self.sheet, "row": self.row,
            "from": self.depth_from, "to": self.depth_to, "length": self.length,
            "rec": self.rec, "major": self.major, "minor": self.minor,
            "minor_pct": self.minor_pct, "rock_pct": self.rock_pct,
            "rock_type": self.rock_type, "sample_id": self.sample_id,
            "minerals": self.minerals, "wd_major": self.wd_major,
            "wd_minor": self.wd_minor, "serp": self.serp, "remark": self.remark,
        }


@dataclass
class Run:
    row: int
    date: Any
    depth_from: float | None
    depth_to: float | None
    run: float | None
    core: float | None
    pct: float | None


@dataclass
class HoleWorkbook:
    path: Path
    header: dict[str, str] = field(default_factory=dict)
    samples: list[Sample] = field(default_factory=list)
    runs: list[Run] = field(default_factory=list)
    recovery_header: dict[str, Any] = field(default_factory=dict)
    recovery_notes: dict[str, Any] = field(default_factory=dict)
    error_cells: list[tuple[str, str, str]] = field(default_factory=list)  # sheet, cell, value
    legend_codes: set[str] = field(default_factory=set)
    logging_sheets: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # masalah struktur file


# Label header di sheet LOGGING -> key
HEADER_LABELS = {
    "eoh": "eoh",
    "thickness of limonite": "thick_lim",
    "thickness of sap": "thick_sap",
    "total rec": "total_rec",
    "dpo id": "dpo_id",
    "number of samples": "number_of_samples",
    "core size": "core_size",
    "date commence": "date_commence",
    "date completed": "date_completed",
    "rig number": "rig_number",
    "rig type": "rig_type",
    "date logged": "date_logged",
    "driller name": "driller",
    "geologist name": "geologist",
    "sampled by": "sampled_by",
}


def _row_value_after(row: tuple, idx: int) -> Any:
    for v in row[idx + 1:]:
        if v is None:
            continue
        if isinstance(v, str) and v.strip() in ("", ":"):
            continue
        return v
    return None


def _read_header(ws, header: dict[str, str]) -> None:
    for row in ws.iter_rows(min_row=1, max_row=12, values_only=True):
        for idx, v in enumerate(row):
            if not isinstance(v, str):
                continue
            n = norm(v)
            for label, key in HEADER_LABELS.items():
                if n.startswith(label) and key not in header:
                    val = _row_value_after(row, idx)
                    if hasattr(val, "strftime"):
                        val = val.strftime("%d/%m/%Y")
                    header[key] = to_str(val)


def _find_sample_columns(ws) -> tuple[int, dict[str, int]] | None:
    """Cari baris judul tabel sample ('Depth From') dan peta kolomnya."""
    for r in range(1, min(ws.max_row, 40) + 1):
        a = norm(ws.cell(r, 1).value)
        if a == "depth from":
            cols: dict[str, int] = {}
            top = [norm(ws.cell(r, c).value) for c in range(1, ws.max_column + 1)]
            sub = [norm(ws.cell(r + 1, c).value) for c in range(1, ws.max_column + 1)]
            for c, t in enumerate(top, start=1):
                if t == "depth from":
                    cols["from"] = c
                elif t == "depth to":
                    cols["to"] = c
                elif t.startswith("sample length"):
                    cols["length"] = c
                elif t.startswith("sample rec"):
                    cols["rec"] = c
                elif t == "major":
                    cols["major"] = c
                elif t == "minor":
                    cols["minor"] = c
                elif t.startswith("minor %") or t == "minor%":
                    cols["minor_pct"] = c
                elif t.startswith("rock%") or t.startswith("rock %"):
                    cols["rock_pct"] = c
                elif t.startswith("rock type"):
                    cols["rock_type"] = c
                elif t.startswith("sample id"):
                    cols["sample_id"] = c
                elif t.startswith("serpentinization"):
                    cols["serp"] = c
                elif t.startswith("remark"):
                    cols["remark"] = c
                elif t.startswith("mineral"):
                    cols["min_start"] = c
                elif t.startswith("weathering"):
                    cols["wd_start"] = c
            for c, s in enumerate(sub, start=1):
                if s.startswith("min "):
                    cols[s.replace(" ", "")] = c  # min1..min4
            if "wd_start" in cols:
                for c in range(cols["wd_start"], cols["wd_start"] + 3):
                    s = sub[c - 1] if c - 1 < len(sub) else ""
                    if s == "major":
                        cols["wd_major"] = c
                    elif s == "minor":
                        cols["wd_minor"] = c
                cols.setdefault("wd_major", cols["wd_start"])
                cols.setdefault("wd_minor", cols["wd_start"] + 1)
            if "min_start" in cols:
                for i in range(4):
                    cols.setdefault(f"min{i + 1}", cols["min_start"] + i)
            return r, cols
    return None


def _read_samples(ws, hw: HoleWorkbook) -> None:
    found = _find_sample_columns(ws)
    if not found:
        hw.problems.append(f"Sheet '{ws.title}': tabel sample (kolom 'Depth From') tidak ditemukan")
        return
    hdr_row, cols = found
    for key in ("from", "to", "sample_id", "major"):
        if key not in cols:
            hw.problems.append(f"Sheet '{ws.title}': kolom '{key}' tidak ditemukan")
            return

    def g(r: int, key: str) -> Any:
        c = cols.get(key)
        return ws.cell(r, c).value if c else None

    for r in range(hdr_row + 2, ws.max_row + 1):
        a = norm(ws.cell(r, 1).value)
        if a.startswith("remark"):
            # legenda kode di bawah tabel
            for rr in range(r, min(ws.max_row, r + 15) + 1):
                for c in range(1, ws.max_column + 1):
                    v = ws.cell(rr, c).value
                    if isinstance(v, str) and re.fullmatch(r"[A-Z][a-z]{0,3}", v.strip()):
                        hw.legend_codes.add(v.strip())
            break
        sid = to_str(g(r, "sample_id"))
        vals = [g(r, k) for k in ("from", "to", "length", "rec", "major")]
        if not sid and all(v in (None, "") for v in vals):
            continue
        minerals = [to_str(g(r, f"min{i}")) for i in range(1, 5)]
        s = Sample(
            sheet=ws.title, row=r,
            depth_from=to_num(g(r, "from")), depth_to=to_num(g(r, "to")),
            length=to_num(g(r, "length")), rec=to_num(g(r, "rec")),
            major=to_str(g(r, "major")).upper(), minor=to_str(g(r, "minor")).upper(),
            minor_pct=to_num(g(r, "minor_pct")), rock_pct=to_num(g(r, "rock_pct")),
            rock_type=to_str(g(r, "rock_type")).upper(), sample_id=to_str(g(r, "sample_id")),
            minerals=[m for m in minerals if m],
            wd_major=to_num(g(r, "wd_major")), wd_minor=to_num(g(r, "wd_minor")),
            serp=to_str(g(r, "serp")).upper(),
            remark=" ".join(t for t in (to_str(ws.cell(r, c).value) for c in range(cols.get("remark", 0), ws.max_column + 1))
                            if cols.get("remark") and t and t != ":").strip(),
        )
        s.raw = {"wd_major_raw": to_str(g(r, "wd_major")), "rock_pct_raw": to_str(g(r, "rock_pct"))}
        hw.samples.append(s)


def _read_recovery(ws, hw: HoleWorkbook) -> None:
    rows = list(ws.iter_rows(values_only=True))
    for row in rows[:12]:
        for idx, v in enumerate(row):
            if not isinstance(v, str):
                continue
            n = norm(v).rstrip(":").strip()
            if n in ("total depth", "barrel length", "stick up", "rod", "drill hole", "prospect", "rig no"):
                hw.recovery_header[n] = _row_value_after(row, idx)
    start = None
    for i, row in enumerate(rows):
        if row and norm(row[0]) == "date":
            start = i + 2
            break
    if start is None:
        hw.problems.append("Sheet RECOVERY: tabel run tidak ditemukan")
        return
    notes_at = None
    for i in range(start, len(rows)):
        row = rows[i]
        if row and isinstance(row[0], str) and norm(row[0]).startswith("notes"):
            notes_at = i
            break
        f, t = to_num(row[1]) if len(row) > 1 else None, to_num(row[2]) if len(row) > 2 else None
        if f is None and t is None:
            continue
        hw.runs.append(Run(row=i + 1, date=row[0], depth_from=f, depth_to=t,
                           run=to_num(row[3]), core=to_num(row[4]), pct=to_num(row[5])))
    if notes_at is not None:
        free_text = []
        pipa = []
        for row in rows[notes_at:notes_at + 12]:
            label = norm(row[1]) if len(row) > 1 else ""
            a = to_str(row[0])
            if a and not norm(a).startswith("notes"):
                free_text.append(a)
            if label.startswith("pipa"):
                pipa.append((to_str(row[1]), to_num(row[2]), to_num(row[3])))
            elif label.startswith("sub"):
                hw.recovery_notes["sub"] = to_num(row[3])
            elif label.startswith("barrel"):
                hw.recovery_notes["barrel"] = to_num(row[3])
            elif label.startswith("sisa pipa"):
                hw.recovery_notes["sisa_pipa"] = to_num(row[3])
            elif label.startswith("konstan") or label.startswith("stick up"):
                hw.recovery_notes["stick_up"] = to_num(row[3])
            elif label.startswith("depth"):
                hw.recovery_notes["depth"] = to_num(row[3])
            for v in row[5:]:
                if isinstance(v, str) and "%" in v:
                    hw.recovery_notes["total_rec"] = to_num(v)
        hw.recovery_notes["pipa"] = pipa
        hw.recovery_notes["free_text"] = " ".join(free_text)


def read_workbook(path: Path) -> HoleWorkbook:
    hw = HoleWorkbook(path=path)
    wb = openpyxl.load_workbook(path, data_only=True)
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.strip() in EXCEL_ERRORS:
                    hw.error_cells.append((ws.title, c.coordinate, c.value.strip()))
    logging_sheets = [ws for ws in wb.worksheets if ws.title.upper().startswith("LOGGING")]
    if not logging_sheets:
        hw.problems.append("Tidak ada sheet bernama LOGGING")
    for i, ws in enumerate(logging_sheets):
        hw.logging_sheets.append(ws.title)
        if i == 0:
            _read_header(ws, hw.header)
        else:
            other: dict[str, str] = {}
            _read_header(ws, other)
            for k, v in other.items():
                if k in hw.header and hw.header[k] != v:
                    hw.problems.append(f"Header '{k}' berbeda antara sheet {logging_sheets[0].title} ({hw.header[k]}) dan {ws.title} ({v})")
        _read_samples(ws, hw)
    rec = next((ws for ws in wb.worksheets if ws.title.upper().startswith("RECOVERY")), None)
    if rec is None:
        hw.problems.append("Tidak ada sheet RECOVERY")
    else:
        _read_recovery(rec, hw)
    return hw
