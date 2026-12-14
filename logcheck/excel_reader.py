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
    recovery_sheet: str = ""
    skipped_sheets: list[str] = field(default_factory=list)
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



def compact(v: Any) -> str:
    """'Depth From (m)' -> 'depthfromm', 'Rock %' -> 'rock%'."""
    return re.sub(r"[^a-z0-9%]", "", to_str(v).lower())


# Variasi judul kolom yang dikenali (dicek berurutan: yang lebih spesifik dulu)
SAMPLE_COLUMNS: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = [
    # key, persis sama, diawali dengan
    ("from", ("depthfrom", "depthfromm", "from", "fromm", "dari"), ("depthfrom",)),
    ("to", ("depthto", "depthtom", "to", "tom", "sampai"), ("depthto",)),
    ("length", ("length", "len", "lengthm", "samplelen"), ("samplelength", "samplelen", "panjang")),
    ("rec", ("rec", "rec%", "recovery", "recovery%"), ("samplerec", "sampelrec", "samplerecovery")),
    ("minor_pct", ("minor%", "minorpercent", "minorpct", "persenminor"), ()),
    ("rock_pct", ("rock%", "rockpercent", "rockpct", "persenbatuan"), ()),
    ("rock_type", ("rock", "lithology", "litologi"), ("rocktype", "rocklitho", "lithology")),
    ("major", ("major", "majorproduct", "majorlithology"), ()),
    ("minor", ("minor", "minorproduct", "minorlithology"), ()),
    ("sample_id", ("sample", "sampleid", "sampelid", "sampleno", "sampleno.", "nosample", "nosampel", "idsample"),
     ("sampleid", "sampelid", "samplenumber", "sampleno", "nosample", "nosampel", "kodesampel")),
    ("serp", ("serp", "serpentinization", "serpentinisasi"), ("serpentin",)),
    ("remark", ("remark", "remarks", "keterangan", "ket", "notes", "note", "comment"), ("remark", "keterangan")),
    ("min_start", ("mineral", "minerals", "mineralogi"), ("mineral",)),
    ("wd_start", ("wd", "weathering", "weatheringdegree", "derajatpelapukan"), ("weathering", "derajatpelapukan")),
]


def _match_col(text: str) -> str | None:
    if not text:
        return None
    for key, exact, prefix in SAMPLE_COLUMNS:
        if text in exact or any(text.startswith(p) for p in prefix):
            return key
    return None


def _find_sample_columns(ws) -> tuple[int, dict[str, int]] | None:
    """Cari baris judul tabel sample di kolom mana pun (bukan hanya kolom A) dan petakan kolomnya.

    Baris judul = baris yang memuat kolom 'From', 'To' dan 'Sample ID' (dengan variasi penulisan).
    """
    max_c = min(ws.max_column, 60)
    for r in range(1, min(ws.max_row, 40) + 1):
        top = [compact(ws.cell(r, c).value) for c in range(1, max_c + 1)]
        keys = {}
        for c, t in enumerate(top, start=1):
            k = _match_col(t)
            if k and k not in keys:
                keys[k] = c
        if not {"from", "to", "sample_id"} <= keys.keys():
            continue
        cols = dict(keys)
        sub = [compact(ws.cell(r + 1, c).value) for c in range(1, max_c + 1)]
        for c, s in enumerate(sub, start=1):
            m = re.fullmatch(r"min(?:eral)?([1-4])", s)
            if m:
                cols[f"min{m.group(1)}"] = c
            elif s in ("major", "minor") and "wd_start" in cols and cols["wd_start"] <= c <= cols["wd_start"] + 2:
                cols[f"wd_{s}"] = c
        if "wd_start" in cols:
            cols.setdefault("wd_major", cols["wd_start"])
            cols.setdefault("wd_minor", cols["wd_start"] + 1)
        if "min_start" in cols:
            for i in range(4):
                cols.setdefault(f"min{i + 1}", cols["min_start"] + i)
        # baris data mulai setelah sub-judul (bila sub-judul ada)
        has_sub = any(sub) and to_num(ws.cell(r + 1, cols["from"]).value) is None
        cols["_data_start"] = r + 2 if has_sub else r + 1
        cols["_first_col"] = min(v for k, v in keys.items())
        return r, cols
    return None


def _read_samples(ws, hw: HoleWorkbook, found) -> None:
    hdr_row, cols = found
    if "major" not in cols:
        hw.problems.append(f"Sheet '{ws.title}': kolom Major tidak ditemukan")

    def g(r: int, key: str) -> Any:
        c = cols.get(key)
        return ws.cell(r, c).value if c else None

    first = cols["_first_col"]
    remark_col = cols.get("remark")
    for r in range(cols["_data_start"], ws.max_row + 1):
        a = norm(ws.cell(r, first).value)
        if a.startswith("remark") or a.startswith("keterangan") or a.startswith("legend"):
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
        if not sid and not isinstance(g(r, "from"), (int, float)) and to_num(g(r, "from")) is None:
            continue  # baris teks lain (judul ulang, catatan)
        minerals = [to_str(g(r, f"min{i}")) for i in range(1, 5)]
        remark = ""
        if remark_col:
            remark = " ".join(t for t in (to_str(ws.cell(r, c).value) for c in range(remark_col, ws.max_column + 1))
                              if t and t != ":").strip()
        s = Sample(
            sheet=ws.title, row=r,
            depth_from=to_num(g(r, "from")), depth_to=to_num(g(r, "to")),
            length=to_num(g(r, "length")), rec=to_num(g(r, "rec")),
            major=to_str(g(r, "major")).upper(), minor=to_str(g(r, "minor")).upper(),
            minor_pct=to_num(g(r, "minor_pct")), rock_pct=to_num(g(r, "rock_pct")),
            rock_type=to_str(g(r, "rock_type")).upper(), sample_id=to_str(g(r, "sample_id")),
            minerals=[m for m in minerals if m],
            wd_major=to_num(g(r, "wd_major")), wd_minor=to_num(g(r, "wd_minor")),
            serp=to_str(g(r, "serp")).upper(), remark=remark,
        )
        hw.samples.append(s)


def _find_recovery_table(ws) -> dict | None:
    """Tabel recovery dikenali dari judul 'Drill run' / 'Core recovery' + From/To, di sheet mana pun."""
    rows = list(ws.iter_rows(min_row=1, max_row=min(ws.max_row, 25), values_only=True))
    for i, row in enumerate(rows):
        cells = [compact(v) for v in row]
        run_c = next((c for c, t in enumerate(cells) if t.startswith("drillrun") or t in ("run", "runm", "panjangrun")), None)
        core_c = next((c for c, t in enumerate(cells) if "corerecovery" in t or t in ("core", "corem", "corelength", "panjangcore")), None)
        if run_c is None or core_c is None:
            continue
        cols = {"run": run_c, "core": core_c}
        cols["pct"] = next((c for c, t in enumerate(cells) if t.startswith("percentage") or t in ("%", "rec%", "recovery%")), None)
        cols["date"] = next((c for c, t in enumerate(cells) if t in ("date", "tanggal")), None)
        data_start = i + 1
        for j in (i, i + 1):
            if j >= len(rows):
                continue
            sub = [compact(v) for v in rows[j]]
            f = next((c for c, t in enumerate(sub) if t in ("from", "fromm", "dari", "depthfrom")), None)
            t_ = next((c for c, t in enumerate(sub) if t in ("to", "tom", "sampai", "depthto")), None)
            if f is not None and t_ is not None:
                cols["from"], cols["to"] = f, t_
                data_start = j + 1
        if "from" not in cols:
            continue
        cols["_data_start"] = data_start
        return cols
    return None


def _read_recovery(ws, hw: HoleWorkbook, cols: dict) -> None:
    rows = list(ws.iter_rows(values_only=True))
    for row in rows[:cols["_data_start"]]:
        for idx, v in enumerate(row):
            if not isinstance(v, str):
                continue
            n = norm(v).rstrip(":").strip()
            for key in ("total depth", "barrel length", "stick up", "rod", "drill hole", "hole id", "prospect", "rig no"):
                if n == key or (n.startswith(key) and len(n) <= len(key) + 2):
                    hw.recovery_header["drill hole" if key == "hole id" else key] = _row_value_after(row, idx)

    def cell(row, key):
        c = cols.get(key)
        return row[c] if c is not None and c < len(row) else None

    notes_at = None
    for i in range(cols["_data_start"], len(rows)):
        row = rows[i]
        texts = [norm(v) for v in row if isinstance(v, str)]
        if any(t.startswith("notes") or t.startswith("catatan") for t in texts):
            notes_at = i
            break
        f, t = to_num(cell(row, "from")), to_num(cell(row, "to"))
        if f is None and t is None:
            continue
        hw.runs.append(Run(row=i + 1, date=cell(row, "date"), depth_from=f, depth_to=t,
                           run=to_num(cell(row, "run")), core=to_num(cell(row, "core")), pct=to_num(cell(row, "pct"))))
    if notes_at is None:
        return
    free_text, pipa = [], []
    for row in rows[notes_at:notes_at + 14]:
        nums_after = lambda idx: [to_num(v) for v in row[idx + 1:] if to_num(v) is not None and not (isinstance(v, str) and "%" in v)]
        for idx, v in enumerate(row):
            if not isinstance(v, str):
                continue
            label = norm(v)
            if label.startswith("notes") or label.startswith("catatan"):
                continue
            if label.startswith("pipa"):
                n = nums_after(idx)
                pipa.append((to_str(v), n[0] if len(n) > 1 else None, n[-1] if n else None))
            elif label.startswith("sub"):
                n = nums_after(idx); hw.recovery_notes["sub"] = n[-1] if n else None
            elif label.startswith("barrel"):
                n = nums_after(idx); hw.recovery_notes["barrel"] = n[-1] if n else None
            elif label.startswith("sisa pipa"):
                n = nums_after(idx); hw.recovery_notes["sisa_pipa"] = n[-1] if n else None
            elif label.startswith("konstan") or label.startswith("stick up"):
                n = nums_after(idx); hw.recovery_notes["stick_up"] = n[-1] if n else None
            elif label == "depth" or label.startswith("depth "):
                n = nums_after(idx); hw.recovery_notes["depth"] = n[-1] if n else None
            elif "%" in v and to_num(v) is not None:
                hw.recovery_notes["total_rec"] = to_num(v)
            elif idx == 0 and not label.startswith("total"):
                free_text.append(to_str(v))
    hw.recovery_notes["pipa"] = pipa
    hw.recovery_notes["free_text"] = " ".join(free_text)


def read_workbook(path: Path) -> HoleWorkbook:
    """Baca workbook. Sheet dikenali dari ISI-nya, bukan dari nama sheet
    (LOGGING, Log, LOG 2, Sample Log, RECOVERY, Rec, ... semuanya bisa)."""
    hw = HoleWorkbook(path=path)
    wb = openpyxl.load_workbook(path, data_only=True)
    logging_found = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.strip() in EXCEL_ERRORS:
                    hw.error_cells.append((ws.title, c.coordinate, c.value.strip()))
        if ws.sheet_state != "visible" and not ws.max_row > 5:
            continue
        found = _find_sample_columns(ws)
        if found:
            logging_found.append((ws, found))
            continue
        rec_cols = _find_recovery_table(ws)
        if rec_cols and not hw.recovery_sheet:
            hw.recovery_sheet = ws.title
            _read_recovery(ws, hw, rec_cols)
        elif rec_cols:
            hw.problems.append(f"Ada lebih dari satu sheet recovery ('{hw.recovery_sheet}' dan '{ws.title}'); yang dipakai '{hw.recovery_sheet}'")
        else:
            hw.skipped_sheets.append(ws.title)
    if not logging_found:
        hw.problems.append("Tidak ada sheet berisi tabel sample log (kolom From, To, Sample ID). Sheet yang ada: "
                           + ", ".join(ws.title for ws in wb.worksheets))
    for i, (ws, found) in enumerate(logging_found):
        hw.logging_sheets.append(ws.title)
        other: dict[str, str] = {}
        _read_header(ws, other)
        for k, v in other.items():
            if k not in hw.header or not hw.header[k]:
                hw.header[k] = v
            elif v and hw.header[k] != v:
                hw.problems.append(f"Header '{k}' berbeda antara sheet {logging_found[0][0].title} ({hw.header[k]}) dan {ws.title} ({v})")
        _read_samples(ws, hw, found)
    if not hw.recovery_sheet:
        hw.problems.append("Tidak ada sheet recovery (tabel Drill run / Core recovery tidak ditemukan)")
    return hw
