"""Aturan pengecekan logging & sampling.

Sumber:
- WBN-GEO-SOP-013 Logging & Sampling Rev05 (hal. disebut di setiap temuan)
- SOP End of Hole & Quality Check
- Konvensi lapangan yang dikonfirmasi user:
  * Hole ID 3 huruf + angka = GC, 2 huruf + angka = RDP
  * Rock% boleh kosong untuk LIM/FSAP tanpa minor batuan
  * Serpentinization rate hanya untuk major FSAP, RSAP, BRK
  * Sample duplicate (FD) harus identik dengan induknya (P) kecuali Sample ID
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, asdict

from .excel_reader import HoleWorkbook, Sample, to_num

ERROR, WARN, INFO = "error", "warning", "info"

MAJOR_CODES = {"LIM", "FSAP", "RSAP", "CST", "BRK"}
MINOR_CODES = {"LIM", "FSAP", "RSAP", "CST", "RZ", "BRK"}
ROCKY = {"RSAP", "BRK", "CST", "RZ"}
FINE = {"LIM", "FSAP"}
SERP_MAJORS = {"FSAP", "RSAP", "BRK"}
ROCK_TYPES = {"HZT", "DUN", "PXT", "SEP", "PDT", "BOX", "GB", "BA", "CHE", "LST"}
NON_ULTRAMAFIC = {"GB", "BA", "CHE", "LST"}
MINERAL_CODES = {"Asb", "Bst", "Cr", "Crp", "Grn", "Ma", "Mgh", "Mgt", "Mn", "Pyx", "Si", "Smt", "Sp",
                 "Ta", "Ant", "Chr", "Trm", "Kao", "Pla", "Gth", "Hmt"}
PROFILE_RANK = {"LIM": 1, "FSAP": 2, "RSAP": 3, "BRK": 4}
SILICA_HINT = re.compile(r"\b(SI|SILICA|SILIKA|BOX|BOXWORK|CAVITY|RONGGA)\b", re.I)
RECTEST_HINT = re.compile(r"(RECOVERY TEST|REC TEST|LOW RECOVERY|RE-?DRILL|BERITA ACARA)", re.I)
PAIR_TAG = re.compile(r"[/\s-]*\b(FD|F|D|DUP|P)\s*-?\s*(\d+)\b", re.I)
TOL = 0.011


@dataclass
class Finding:
    severity: str
    code: str
    category: str
    message: str
    hole: str = ""
    sample_id: str = ""
    location: str = ""
    sop: str = ""
    field: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def detect_project(hole_id: str) -> str | None:
    """KRG7913 -> GC (3 huruf), KR7913 -> RDP (2 huruf)."""
    m = re.match(r"^([A-Za-z]+)\d", hole_id.strip())
    if not m:
        return None
    n = len(m.group(1))
    return {3: "GC", 2: "RDP"}.get(n)


def pair_tag(remark: str) -> tuple[str, int] | None:
    """'CORELOSS 0.07 M/P1' -> ('P', 1); '.../FD1' -> ('D', 1)."""
    found = None
    for m in PAIR_TAG.finditer(remark or ""):
        kind = m.group(1).upper()
        found = ("P" if kind == "P" else "D", int(m.group(2)))
    return found


def strip_pair_tag(remark: str) -> str:
    return re.sub(r"\s+", " ", PAIR_TAG.sub("", remark or "")).strip(" /-").upper()


def is_dup_marker(remark: str) -> bool:
    t = pair_tag(remark)
    return bool(t and t[0] == "D") or "DUPLI" in (remark or "").upper()


def fmt(v: float | None) -> str:
    if v is None:
        return "kosong"
    return f"{v:g}"


class HoleChecker:
    def __init__(self, hole_id: str, hw: HoleWorkbook, project: str):
        self.hole = hole_id
        self.hw = hw
        self.project = project
        self.f: list[Finding] = []
        self.regular: list[Sample] = []
        self.blanks: list[Sample] = []
        self.dups: list[Sample] = []
        self.stats: dict = {}

    def add(self, severity, code, category, message, s: Sample | None = None, sop="", field="", location=""):
        self.f.append(Finding(severity, code, category, message, self.hole,
                              s.sample_id if s else "", location or (s.ref if s else ""), sop, field))

    # ------------------------------------------------------------------ util
    def _classify(self):
        intervals = {}
        for s in self.hw.samples:
            if s.is_blank:
                self.blanks.append(s)
                continue
            key = (s.depth_from, s.depth_to)
            if is_dup_marker(s.remark) or (key in intervals and s.depth_from is not None):
                self.dups.append(s)
            else:
                intervals[key] = s
                self.regular.append(s)

    # ---------------------------------------------------------------- header
    def check_structure(self):
        for p in self.hw.problems:
            self.add(ERROR, "X01", "Struktur file", p)
        for sheet, cell, val in self.hw.error_cells:
            self.add(ERROR, "X02", "Struktur file", f"Sel error Excel {val} di {sheet}!{cell}", location=f"{sheet}!{cell}")

    def check_header(self):
        h = self.hw.header
        required = {"eoh": "EOH", "thick_lim": "Thickness of Limonite", "thick_sap": "Thickness of SAP",
                    "total_rec": "Total Rec (%)", "dpo_id": "DPO ID", "number_of_samples": "Number of samples",
                    "core_size": "Core Size"}
        for k, label in required.items():
            if not h.get(k):
                self.add(ERROR, "H00", "Header", f"Header '{label}' kosong", sop="Logging hal. 15", field=k)
        optional = {"date_commence": "Date Commence", "date_completed": "Date Completed", "rig_number": "Rig Number",
                    "geologist": "Geologist Name", "sampled_by": "Sampled By", "driller": "Driller Name"}
        for k, label in optional.items():
            if not h.get(k):
                self.add(WARN, "H00", "Header", f"Header '{label}' kosong", sop="Logging hal. 12", field=k)

        rec_hole = str(self.hw.recovery_header.get("drill hole") or "").strip()
        if rec_hole and rec_hole.upper() != self.hole.upper():
            self.add(ERROR, "H01", "Hole ID", f"Hole ID di sheet RECOVERY '{rec_hole}' ≠ nama folder '{self.hole}'")
        stem = self.hw.path.stem.strip()
        if stem.upper() != self.hole.upper():
            self.add(WARN, "H01", "Hole ID", f"Nama file Excel '{self.hw.path.name}' tidak sama dengan Hole ID '{self.hole}'")

        eoh = to_num(h.get("eoh"))
        last_to = max((s.depth_to for s in self.regular if s.depth_to is not None), default=None)
        rec_depth = to_num(self.hw.recovery_header.get("total depth"))
        last_run = max((r.depth_to for r in self.hw.runs if r.depth_to is not None), default=None)
        self.stats.update(eoh=eoh, last_to=last_to)
        for label, v in (("To terakhir sample log", last_to), ("TOTAL DEPTH recovery", rec_depth), ("To terakhir recovery log", last_run)):
            if eoh is not None and v is not None and abs(v - eoh) > TOL:
                self.add(ERROR, "H02", "Header", f"EOH header {fmt(eoh)} m ≠ {label} {fmt(v)} m", sop="Logging hal. 15")

        def thick(codes):
            return round(sum((s.interval or 0) for s in self.regular if s.major in codes), 3)
        t_lim, t_sap = thick({"LIM"}), thick({"FSAP", "RSAP"})
        self.stats.update(thick_lim=t_lim, thick_sap=t_sap)
        hv = to_num(h.get("thick_lim"))
        if hv is not None and abs(hv - t_lim) > TOL:
            self.add(ERROR, "H03", "Header", f"Thickness of Limonite header {fmt(hv)} m ≠ hitungan log {fmt(t_lim)} m")
        hv = to_num(h.get("thick_sap"))
        if hv is not None and abs(hv - t_sap) > TOL:
            self.add(ERROR, "H04", "Header", f"Thickness of SAP header {fmt(hv)} m ≠ hitungan FSAP+RSAP {fmt(t_sap)} m")

        self._check_number_of_samples()

    def _check_number_of_samples(self):
        val = (self.hw.header.get("number_of_samples") or "").replace(" ", "").upper()
        ids = [s.sample_id.upper() for s in self.hw.samples if s.sample_id]
        if not val or not ids:
            return
        parts = re.split(r"[-–~]|S/D|SD", val)
        if len(parts) == 2 and parts[0] and parts[1]:
            a, b = parts
            for label, sid in (("awal", a), ("akhir", b)):
                if not sid.startswith(self.hole.upper()):
                    self.add(ERROR, "H05", "Number of samples",
                             f"Number of samples: Sample ID {label} '{sid}' tidak diawali Hole ID {self.hole}")
            if a != ids[0]:
                self.add(ERROR, "H05", "Number of samples", f"Number of samples dimulai '{a}' tetapi sample pertama di log '{ids[0]}'")
            last_num = max(ids, key=lambda x: (len(x), x))
            if b != last_num:
                self.add(ERROR, "H05", "Number of samples", f"Number of samples berakhir '{b}' tetapi Sample ID terakhir di log '{last_num}'")
            hole = self.hole.upper()
            ha = a[len(hole):] if a.startswith(hole) else a[-2:]
            hb = b[len(hole):] if b.startswith(hole) else b[-2:]
            if ha.isdigit() and hb.isdigit():
                count = int(hb) - int(ha) + 1
                if count != len(ids):
                    self.add(ERROR, "H05", "Number of samples",
                             f"Number of samples {a}–{b} = {count} sampel, tetapi log berisi {len(ids)} baris sampel (termasuk blank/dup)")
        else:
            n = to_num(val)
            if n is not None and int(n) != len(ids):
                self.add(ERROR, "H05", "Number of samples", f"Number of samples {int(n)} ≠ {len(ids)} sampel di log")

    # ------------------------------------------------------------- sample id
    def check_sample_ids(self):
        hole = self.hole.upper()
        seen: dict[str, Sample] = {}
        nums: list[tuple[int, Sample]] = []
        for idx, s in enumerate(self.hw.samples):
            sid = s.sample_id
            expected = f"{hole}{idx + 1:02d}"
            if not sid:
                self.add(ERROR, "S00", "Sample ID", "Sample ID kosong", s, "Logging hal. 15", "sample_id")
                continue
            if sid != sid.strip() or " " in sid:
                self.add(ERROR, "S01", "Sample ID", f"Sample ID '{sid}' mengandung spasi", s, field="sample_id")
            u = sid.replace(" ", "").upper()
            if sid.replace(" ", "") != u:
                self.add(WARN, "S01", "Sample ID", f"Sample ID '{sid}' memakai huruf kecil", s, field="sample_id")
            if u in seen:
                self.add(ERROR, "S03", "Sample ID", f"Sample ID '{sid}' dobel (juga di {seen[u].ref})", s, field="sample_id")
            seen[u] = s
            if not u.startswith(hole):
                hint = f" — menurut urutan baris seharusnya {expected}"
                if "O" in u[len(re.match(r'^[A-Z]*', hole).group(0)):]:
                    hint += " (huruf 'O' tertulis di bagian angka?)"
                self.add(ERROR, "S01", "Sample ID", f"Sample ID '{sid}' tidak cocok dengan Hole ID {self.hole}{hint}",
                         s, "Logging hal. 15: Sample ID = HOLEID + nomor", "sample_id")
                continue
            tail = u[len(hole):]
            if not re.fullmatch(r"\d{2,3}", tail):
                self.add(ERROR, "S01", "Sample ID", f"Sample ID '{sid}': nomor urut '{tail}' harus 2 digit (01, 02, …)",
                         s, "Logging hal. 15", "sample_id")
                continue
            nums.append((int(tail), s))
        if nums:
            if nums[0][0] != 1:
                self.add(ERROR, "S02", "Sample ID", f"Nomor sampel pertama {nums[0][0]:02d}, seharusnya 01", nums[0][1])
            for (pn, ps), (n, s) in zip(nums, nums[1:]):
                if n == pn:
                    continue
                if n != pn + 1:
                    if n > pn + 1:
                        miss = ", ".join(f"{hole}{k:02d}" for k in range(pn + 1, min(n, pn + 6)))
                        self.add(ERROR, "S02", "Sample ID", f"Urutan Sample ID loncat dari {ps.sample_id} ke {s.sample_id} (hilang: {miss})", s)
                    else:
                        self.add(ERROR, "S02", "Sample ID", f"Urutan Sample ID mundur: {s.sample_id} setelah {ps.sample_id}", s)

    # ---------------------------------------------------------------- depth
    def check_depths(self):
        prev = None
        eoh = self.stats.get("eoh")
        for s in self.regular:
            if s.depth_from is None or s.depth_to is None:
                self.add(ERROR, "D00", "Kedalaman", "Depth From/To kosong", s, "Logging hal. 15")
                continue
            if s.depth_to <= s.depth_from:
                self.add(ERROR, "D01", "Kedalaman", f"Depth To {fmt(s.depth_to)} ≤ From {fmt(s.depth_from)}", s)
                continue
            if prev is None and abs(s.depth_from) > TOL:
                self.add(ERROR, "D02", "Kedalaman", f"Sampel pertama mulai {fmt(s.depth_from)} m, seharusnya 0", s)
            if prev is not None and prev.depth_to is not None:
                gap = round(s.depth_from - prev.depth_to, 3)
                if gap > TOL:
                    self.add(ERROR, "D02", "Kedalaman", f"Ada gap {fmt(gap)} m antara {prev.sample_id} (To {fmt(prev.depth_to)}) dan {s.sample_id} (From {fmt(s.depth_from)})", s)
                elif gap < -TOL:
                    self.add(ERROR, "D02", "Kedalaman", f"Kedalaman tumpang tindih {fmt(-gap)} m dengan {prev.sample_id}", s)
            prev = s
            iv = s.interval
            swelling = "SWELL" in s.remark.upper()
            if iv is not None:
                if iv < 0.25 - TOL:
                    self.add(ERROR, "D04", "Panjang sampel", f"Interval sampel {fmt(iv)} m < minimum 0,25 m", s, "Logging hal. 15")
                if iv > 1 + TOL and not swelling:
                    self.add(ERROR, "D04", "Panjang sampel", f"Interval sampel {fmt(iv)} m > maksimum 1 m", s, "Logging hal. 15")
                if self.project == "GC" and abs(iv - 1) > TOL and not swelling:
                    last = eoh is not None and abs(s.depth_to - eoh) <= TOL
                    if not last:
                        self.add(WARN, "D05", "Panjang sampel", f"GC: 1 core 1 m = 1 sampel, interval ini {fmt(iv)} m", s, "Logging hal. 12, 19")
            if s.length is None:
                self.add(ERROR, "D03", "Panjang sampel", "Sample Length kosong", s, "Logging hal. 15", "length")
            elif iv:
                if s.length > iv + TOL and not swelling:
                    self.add(ERROR, "D03", "Panjang sampel", f"Sample length {fmt(s.length)} m > interval {fmt(iv)} m tanpa keterangan swelling", s, field="length")
                if s.rec is None:
                    self.add(ERROR, "D03", "Recovery sampel", "Sample Rec % kosong", s, "Logging hal. 15", "rec")
                else:
                    calc = round(s.length / iv * 100, 2)
                    if abs(calc - s.rec) > 0.6:
                        self.add(ERROR, "D03", "Recovery sampel", f"Sample Rec {fmt(s.rec)}% ≠ length/(To−From)×100 = {calc:g}%", s, "Logging hal. 15", "rec")
                    if s.rec < 100 - 0.01 and not re.search(r"LOSS", s.remark, re.I):
                        self.add(WARN, "D06", "Recovery sampel", f"Rec {fmt(s.rec)}% tetapi remark tidak mencatat CORELOSS", s, "Logging hal. 6", "remark")
                    if s.rec > 100 + 0.01 and not swelling:
                        self.add(WARN, "D06", "Recovery sampel", f"Rec {fmt(s.rec)}% (>100%) tanpa keterangan SWELLING", s, "Logging hal. 6", "remark")
        if eoh is not None and prev is not None and prev.depth_to is not None and prev.depth_to + TOL < eoh:
            self.add(ERROR, "D02", "Kedalaman", f"Sample log berhenti di {fmt(prev.depth_to)} m, EOH {fmt(eoh)} m", prev)

    # ----------------------------------------------------------------- codes
    def check_codes(self, legend: set[str]):
        minerals_ok = MINERAL_CODES | legend
        prev_rank = 0
        for s in self.regular:
            if not s.major:
                self.add(ERROR, "C01", "Kode", "Major kosong", s, "Logging hal. 15", "major")
            elif s.major == "RZ":
                self.add(ERROR, "C01", "Kode", "RZ tidak boleh menjadi Major (hanya minor)", s, "Logging hal. 11, 26", "major")
            elif s.major not in MAJOR_CODES:
                self.add(ERROR, "C01", "Kode", f"Kode Major '{s.major}' tidak dikenal (LIM/FSAP/RSAP/CST/BRK)", s, "Logging hal. 26", "major")
            if s.minor:
                if s.minor not in MINOR_CODES:
                    self.add(ERROR, "C02", "Kode", f"Kode Minor '{s.minor}' tidak dikenal", s, "Logging hal. 26", "minor")
                if s.minor == s.major:
                    self.add(ERROR, "C02", "Kode", "Minor sama dengan Major", s, field="minor")
                if s.minor_pct is None:
                    self.add(ERROR, "L01", "Minor", "Ada Minor tetapi Minor % kosong", s, "Logging hal. 15", "minor_pct")
                elif not 0 < s.minor_pct < 100:
                    self.add(ERROR, "L01", "Minor", f"Minor % {fmt(s.minor_pct)} di luar 0–100", s, field="minor_pct")
                if s.wd_minor is None:
                    self.add(ERROR, "L01", "Minor", "Ada Minor tetapi Weathering degree minor kosong", s, "Logging hal. 15", "wd_minor")
            else:
                if s.minor_pct is not None:
                    self.add(ERROR, "L01", "Minor", "Minor % terisi padahal Minor kosong", s, field="minor_pct")
                if s.wd_minor is not None:
                    self.add(WARN, "L01", "Minor", "WD minor terisi padahal Minor kosong", s, field="wd_minor")
            # Weathering degree
            if s.wd_major is None:
                self.add(ERROR, "C04", "Weathering", "Weathering degree major kosong", s, "Logging hal. 15", "wd_major")
            for v, name in ((s.wd_major, "major"), (s.wd_minor, "minor")):
                if v is not None and (v < 0 or v > 6 or not float(v).is_integer()):
                    self.add(ERROR, "C04", "Weathering", f"Weathering degree {name} '{fmt(v)}' harus bilangan 0–6", s, field=f"wd_{name}")
            # Rock% & rock type (konvensi user)
            rocky_major = s.major in ROCKY
            rocky_minor = s.minor in ROCKY
            has_rock = rocky_major or rocky_minor
            if has_rock:
                if s.rock_pct is None:
                    self.add(ERROR, "L02", "Rock%", f"Rock% kosong padahal ada material batuan ({s.major if rocky_major else 'minor ' + s.minor})", s, "Logging hal. 15", "rock_pct")
                if not s.rock_type:
                    self.add(ERROR, "L02", "Rock type", "Rock type kosong padahal ada material batuan", s, "Logging hal. 15", "rock_type")
                if rocky_minor and not rocky_major and s.rock_pct is not None and s.minor_pct is not None and abs(s.rock_pct - s.minor_pct) > 0.5:
                    self.add(WARN, "L02", "Rock%", f"Rock% {fmt(s.rock_pct)} ≠ Minor% {fmt(s.minor_pct)} untuk minor batuan {s.minor}", s, field="rock_pct")
                if rocky_major and s.rock_pct is not None and s.rock_pct < 50:
                    self.add(WARN, "L02", "Rock%", f"Major {s.major} tetapi Rock% hanya {fmt(s.rock_pct)}", s, "Logging hal. 27", "rock_pct")
            else:
                if s.rock_pct not in (None, 0):
                    self.add(WARN, "L02", "Rock%", f"Rock% {fmt(s.rock_pct)} terisi tanpa minor batuan (CST/RSAP/RZ)", s, field="rock_pct")
                if s.rock_type and s.major == "LIM":
                    self.add(WARN, "L02", "Rock type", f"Rock type '{s.rock_type}' terisi pada LIM tanpa batuan", s, field="rock_type")
            if s.rock_type and s.rock_type not in ROCK_TYPES:
                self.add(ERROR, "C03", "Kode", f"Rock type '{s.rock_type}' tidak dikenal", s, "Logging hal. 26", "rock_type")
            # Serpentinization rate
            if s.serp:
                if s.serp not in {"L", "M", "H"}:
                    self.add(ERROR, "C05", "Serpentinization", f"Serpentinization rate '{s.serp}' harus L/M/H", s, "Logging hal. 18", "serp")
                if s.major not in SERP_MAJORS:
                    sev = WARN if s.major == "CST" else ERROR
                    self.add(sev, "L03", "Serpentinization", f"Serpentinization rate diisi pada {s.major or 'major kosong'} — hanya untuk FSAP, RSAP, BRK", s, "Logging hal. 18", "serp")
            elif s.major in {"RSAP", "BRK"}:
                self.add(ERROR, "L03", "Serpentinization", f"Serpentinization rate kosong pada {s.major}", s, "Logging hal. 15, 18", "serp")
            # Mineral
            for m in s.minerals:
                if m not in minerals_ok:
                    self.add(WARN, "C06", "Mineral", f"Kode mineral '{m}' tidak ada di kamus SOP", s, "Logging hal. 26", "minerals")
            dupes = {m for m in s.minerals if s.minerals.count(m) > 1}
            if dupes:
                self.add(WARN, "C06", "Mineral", f"Mineral ditulis dobel: {', '.join(sorted(dupes))}", s, field="minerals")
            # Urutan profil
            rank = PROFILE_RANK.get(s.major)
            if rank:
                if rank < prev_rank and not (s.major == "FSAP" and prev_rank == 3 and s.minor):
                    self.add(WARN, "L05", "Profil", f"Profil terbalik: {s.major} di bawah material yang lebih keras — cek apakah seharusnya CST", s, "Logging hal. 10")
                prev_rank = max(prev_rank, rank)

    # ----------------------------------------------------------------- QAQC
    def check_qaqc(self):
        for b in self.blanks:
            if any(v is not None for v in (b.depth_from, b.depth_to, b.length)):
                self.add(WARN, "Q01", "Blank", "Sampel blank memiliki nilai kedalaman — blank seharusnya tanpa From/To", b)
        if self.project == "RDP":
            for d in self.dups:
                self.add(ERROR, "Q02", "Duplicate", "Project RDP tidak memakai sampel duplicate", d, "Logging hal. 22: Duplicates are only for GC")
            return
        parents = {}
        for s in self.regular:
            t = pair_tag(s.remark)
            if t and t[0] == "P":
                parents[t[1]] = s
        used = set()
        for d in self.dups:
            t = pair_tag(d.remark)
            parent = None
            if t and t[0] == "D":
                parent = parents.get(t[1])
                if parent is None:
                    self.add(ERROR, "Q03", "Duplicate", f"Duplicate bertanda FD{t[1]} tetapi tidak ada sampel induk bertanda P{t[1]}", d, field="remark")
            if parent is None:
                parent = next((s for s in self.regular if s.depth_from == d.depth_from and s.depth_to == d.depth_to), None)
                if parent is None:
                    self.add(ERROR, "Q03", "Duplicate", f"Interval duplicate {fmt(d.depth_from)}–{fmt(d.depth_to)} m tidak ditemukan di sampel reguler", d)
                    continue
                if t is None:
                    self.add(WARN, "Q03", "Duplicate", f"Duplicate dari {parent.sample_id} tanpa penanda P/FD di remark", d, field="remark")
            used.add(parent.sample_id)
            diffs = self._compare_pair(parent, d)
            if diffs:
                self.add(ERROR, "Q04", "Duplicate",
                         f"Duplicate {d.sample_id} tidak identik dengan induk {parent.sample_id}: " + "; ".join(diffs),
                         d, "Duplicate = belahan sampel yang sama, isi wajib sama kecuali Sample ID")
        for n, p in parents.items():
            if p.sample_id not in used:
                self.add(ERROR, "Q03", "Duplicate", f"Sampel bertanda P{n} tidak memiliki pasangan duplicate FD{n}", p, field="remark")

    @staticmethod
    def _compare_pair(p: Sample, d: Sample) -> list[str]:
        fields = [("From", p.depth_from, d.depth_from), ("To", p.depth_to, d.depth_to),
                  ("Sample length", p.length, d.length), ("Rec%", p.rec, d.rec), ("Major", p.major, d.major),
                  ("Minor", p.minor, d.minor), ("Minor%", p.minor_pct, d.minor_pct), ("Rock%", p.rock_pct, d.rock_pct),
                  ("Rock type", p.rock_type, d.rock_type), ("Mineral", ",".join(p.minerals), ",".join(d.minerals)),
                  ("WD major", p.wd_major, d.wd_major), ("WD minor", p.wd_minor, d.wd_minor), ("Serp", p.serp, d.serp),
                  ("Remark", strip_pair_tag(p.remark), strip_pair_tag(d.remark))]
        out = []
        for name, a, b in fields:
            if isinstance(a, float) or isinstance(b, float):
                same = (a is None and b is None) or (a is not None and b is not None and abs(a - b) < 1e-6)
            else:
                same = (a or "") == (b or "")
            if not same:
                out.append(f"{name} {a if a not in (None, '') else 'kosong'} ≠ {b if b not in (None, '') else 'kosong'}")
        return out

    # -------------------------------------------------------------- recovery
    def check_recovery(self):
        runs = self.hw.runs
        if not runs:
            return
        notes = self.hw.recovery_notes.get("free_text", "")
        prev = None
        total_core = 0.0
        for r in runs:
            loc = f"RECOVERY!baris {r.row}"
            if r.depth_from is None or r.depth_to is None:
                continue
            iv = round(r.depth_to - r.depth_from, 3)
            if prev is not None and abs(r.depth_from - prev) > TOL:
                self.add(ERROR, "R02", "Recovery log", f"Run {fmt(r.depth_from)}–{fmt(r.depth_to)} m tidak bersambung dengan run sebelumnya (To {fmt(prev)})", location=loc)
            prev = r.depth_to
            if r.run is not None and abs(r.run - iv) > TOL:
                self.add(ERROR, "R01", "Recovery log", f"Drill run {fmt(r.run)} m ≠ To−From {fmt(iv)} m", location=loc)
            if r.core is None:
                self.add(ERROR, "R01", "Recovery log", f"Core recovery kosong pada run {fmt(r.depth_from)}–{fmt(r.depth_to)}", location=loc)
                continue
            total_core += r.core
            run = r.run or iv
            if run:
                calc = round(r.core / run * 100, 2)
                if r.pct is not None and abs(calc - r.pct) > 0.6:
                    self.add(ERROR, "R01", "Recovery log", f"Recovery {fmt(r.pct)}% ≠ core/run×100 = {calc:g}%", location=loc, sop="Logging hal. 14")
                pct = r.pct if r.pct is not None else calc
                if pct < 90 - 1e-6:
                    silica = any(SILICA_HINT.search(" ".join([s.remark, s.rock_type, " ".join(s.minerals)]))
                                 for s in self.regular if s.depth_from is not None and s.depth_to is not None
                                 and s.depth_from < r.depth_to and s.depth_to > r.depth_from)
                    tested = bool(RECTEST_HINT.search(notes)) and (fmt(r.depth_from) in notes or "run" in notes.lower())
                    msg = f"Recovery run {fmt(r.depth_from)}–{fmt(r.depth_to)} m = {fmt(pct)}% (<90%)"
                    if pct < 50 and not silica:
                        self.add(ERROR, "R03", "Recovery", msg + " — di bawah toleransi 50%, kandidat redrill", location=loc, sop="EOH & QC hal. 11–12")
                    elif tested:
                        self.add(INFO, "R03", "Recovery", msg + " — catatan recovery test ditemukan", location=loc, sop="EOH & QC hal. 11–13")
                    else:
                        extra = " (ada indikasi silika/boxwork: toleransi 50% bisa berlaku, tulis alasannya)" if silica else ""
                        self.add(ERROR, "R03", "Recovery", msg + " — wajib recovery test, belum ada catatan di Notes" + extra, location=loc, sop="EOH & QC hal. 11–13")
            if r.core > (r.run or iv) + TOL:
                self.add(WARN, "R01", "Recovery log", f"Core recovery {fmt(r.core)} m > drill run (swelling?)", location=loc)
        depth = self.stats.get("eoh") or (runs[-1].depth_to if runs[-1].depth_to else None)
        if depth:
            total = round(total_core / depth * 100, 2)
            self.stats["total_rec_calc"] = total
            for label, v in (("header LOGGING", to_num(self.hw.header.get("total_rec"))), ("RECOVERY", self.hw.recovery_notes.get("total_rec"))):
                if v is not None and abs(v - total) > 0.05:
                    self.add(ERROR, "R05", "Recovery", f"Total Rec {label} {fmt(v)}% ≠ Σcore/total depth = {total:g}%", sop="Logging hal. 14–15")
        n = self.hw.recovery_notes
        pipa = n.get("pipa") or []
        if pipa:
            total_pipa = sum((p[2] if p[2] is not None else 0) for p in pipa)
            calc = total_pipa + (n.get("sub") or 0) + (n.get("barrel") or 0) - (n.get("sisa_pipa") or 0) - (n.get("stick_up") or 0)
            calc = round(calc, 3)
            self.stats["pipe_depth"] = calc
            for label, v in (("DEPTH di Notes", n.get("depth")), ("EOH", self.stats.get("eoh"))):
                if v is not None and abs(v - calc) > 0.02:
                    self.add(ERROR, "R04", "Rumus pipa", f"Depth dari rumus pipa = {calc:g} m ≠ {label} {fmt(v)} m", sop="Logging hal. 14: Depth = Barrel + Pipa − (Stick up + Sisa pipa)")
        # konsistensi rec sample vs recovery run
        for s in self.regular:
            if s.depth_from is None or s.depth_to is None or s.rec is None or not s.interval:
                continue
            core = 0.0
            for r in runs:
                if r.depth_from is None or r.depth_to is None or r.core is None:
                    continue
                ov = min(s.depth_to, r.depth_to) - max(s.depth_from, r.depth_from)
                if ov > 0:
                    core += r.core * ov / (r.depth_to - r.depth_from)
            calc = core / s.interval * 100
            if abs(calc - s.rec) > 5:
                self.add(WARN, "R06", "Recovery", f"Sample Rec {fmt(s.rec)}% berbeda dari recovery log ({calc:.0f}%) — cek ulang", s, "Logging hal. 31")

    # ------------------------------------------------------------------ EOH
    def check_eoh(self):
        brk = 0.0
        rocks = set()
        for s in reversed(self.regular):
            if s.major == "BRK":
                brk += s.interval or 0
                if s.rock_type:
                    rocks.add(s.rock_type)
            else:
                break
        brk = round(brk, 3)
        self.stats["brk_at_eoh"] = brk
        has_mineralisation = any(m in ("Grn", "Crp") for s in self.regular for m in s.minerals)
        non_um = rocks and rocks <= NON_ULTRAMAFIC
        lo, hi = (3, 5) if non_um else (5, 8)
        if brk == 0:
            rsap = [s for s in self.regular if s.major == "RSAP"]
            msg = "EOH tidak berakhir di bedrock"
            if rsap and rsap[-1] is self.regular[-1]:
                start = rsap[0].depth_from or 0
                need = 12 if start < 10 else 8
                wd2 = sum(s.interval or 0 for s in rsap if s.wd_major is not None and s.wd_major <= 2)
                msg += f" — RSAP mulai {fmt(start)} m, aturan: stop setelah {need} m WD2 (tercatat {wd2:g} m WD≤2)"
            if has_mineralisation:
                msg += "; ada Grn/Crp → aturan stop tidak berlaku"
            self.add(WARN, "E01", "End of Hole", msg, sop="EOH & QC hal. 7–10")
        elif brk < lo - TOL:
            self.add(WARN, "E01", "End of Hole", f"Bedrock di EOH hanya {brk:g} m (target {lo}–{hi} m)", sop="EOH & QC hal. 7, 9")
        elif brk > hi + TOL:
            self.add(WARN, "E02", "End of Hole", f"Overdrill: bedrock {brk:g} m (target {lo}–{hi} m)", sop="EOH & QC hal. 9")

    # ------------------------------------------------------------------ run
    def run(self, legend: set[str]) -> list[Finding]:
        self._classify()
        self.check_structure()
        self.check_header()
        self.check_sample_ids()
        self.check_depths()
        self.check_codes(legend)
        self.check_qaqc()
        self.check_recovery()
        self.check_eoh()
        self.stats.update(
            samples=len(self.hw.samples), regular=len(self.regular),
            blanks=len(self.blanks), dups=len(self.dups),
        )
        return self.f


def required_qaqc(n_samples: int, project: str) -> tuple[int, int]:
    """(min blank, min duplicate) untuk jumlah sampel DPO. Blank 1/50, Dup 1/30 (GC)."""
    def r(x):
        return max(1, int(math.floor(x + 0.5))) if n_samples else 0
    blank = r(n_samples / 50)
    dup = r(n_samples / 30) if project == "GC" else 0
    return blank, dup
