"""Memindai folder DPO -> folder Hole ID -> jalankan semua aturan."""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from .excel_reader import read_workbook
from .rules import (ERROR, INFO, WARN, Finding, HoleChecker, detect_project,
                    required_qaqc, TOL, fmt)

IMG_EXT = {".jpg", ".jpeg", ".png"}
MB = 1024 * 1024
RANGE_RE = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*-\s*(\d+(?:[.,]\d+)?)\s*$")
SPECIAL_DIRS = ("KARUNG", "COORD")


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def find_excel(folder: Path) -> list[Path]:
    return sorted(p for p in folder.glob("*.xls*") if not p.name.startswith("~$") and p.suffix.lower() in (".xlsx", ".xlsm"))


def is_hole_folder(folder: Path) -> bool:
    return bool(find_excel(folder))


def check_folder(hole: str, folder: Path, eoh: float | None, has_blank: bool, has_dup: bool) -> tuple[list[Finding], dict]:
    f: list[Finding] = []
    info = {"photo_dirs": [], "small_photos": 0, "large_photos": 0, "photos": 0}

    def add(sev, code, msg, sop=""):
        f.append(Finding(sev, code, "Isi folder", msg, hole, "", str(folder.name), sop))

    excels = find_excel(folder)
    if len(excels) > 1:
        add(WARN, "F01", f"Ada {len(excels)} file Excel di folder: {', '.join(p.name for p in excels)}")
    subdirs = [d for d in folder.iterdir() if d.is_dir()]
    karung = [d for d in subdirs if "KARUNG" in d.name.upper()]
    coord = [d for d in subdirs if "COORD" in d.name.upper() or "KOORD" in d.name.upper()]
    if not karung or not any(p.suffix.lower() in IMG_EXT for p in karung[0].iterdir()):
        add(WARN, "F06", "Foto karung tidak ditemukan (folder KARUNG)", "Logging hal. 23")
    if not coord or not any(coord[0].iterdir()):
        add(WARN, "F07", "Dokumentasi koordinat tidak ditemukan (folder COORDINATE DOCUMENTATION)")
    root_imgs = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMG_EXT]
    names = " ".join(p.stem.upper() for p in root_imgs)
    if has_blank and "BLANK" not in names:
        add(WARN, "F04", "Ada sampel blank di log tetapi foto BLANK tidak ditemukan")
    if has_blank and "BLANK" in names and not ("OPEN" in names and "CLOSE" in names):
        add(INFO, "F04", "Foto blank sebaiknya ada versi OPEN dan CLOSE")
    if has_dup and "DUP" not in names:
        add(WARN, "F05", "Ada sampel duplicate di log tetapi foto DUP tidak ditemukan")
    if not has_dup and "DUP" in names:
        add(WARN, "F05", "Ada foto DUP tetapi tidak ada sampel duplicate di log")

    photo_dirs = [d for d in subdirs if d not in karung and d not in coord]
    if not photo_dirs:
        add(ERROR, "F02", "Folder foto core box tidak ditemukan", "Logging hal. 21")
    all_imgs = []
    for d in photo_dirs:
        imgs = [p for p in d.iterdir() if p.is_file() and p.suffix.lower() in IMG_EXT]
        all_imgs += imgs
        ranges = []
        bad_names = []
        for p in imgs:
            m = RANGE_RE.match(p.stem)
            if m:
                ranges.append((_num(m.group(1)), _num(m.group(2)), p.name))
            else:
                bad_names.append(p.name)
        if bad_names:
            add(WARN, "F02", f"{d.name}: nama foto tidak berformat 'from-to': {', '.join(bad_names[:5])}")
        ranges.sort()
        pos = 0.0
        gaps = []
        for a, b, name in ranges:
            if a > pos + TOL:
                gaps.append(f"{fmt(pos)}–{fmt(a)}")
            elif a < pos - TOL:
                gaps.append(f"tumpang tindih di {name}")
            pos = max(pos, b)
        if eoh is not None and pos + TOL < eoh:
            gaps.append(f"{fmt(pos)}–{fmt(eoh)}")
        if eoh is not None and pos > eoh + TOL:
            gaps.append(f"foto sampai {fmt(pos)} m melebihi EOH {fmt(eoh)} m")
        if gaps:
            add(ERROR, "F02", f"{d.name}: interval foto core box tidak lengkap ({'; '.join(gaps)})", "Logging hal. 21")
        info["photo_dirs"].append({"name": d.name, "count": len(imgs), "covered_to": pos})
    small = [p for p in all_imgs if p.stat().st_size < 5 * MB]
    large = [p for p in all_imgs if p.stat().st_size > 10 * MB]
    info.update(photos=len(all_imgs), small_photos=len(small), large_photos=len(large))
    if small:
        sizes = [p.stat().st_size / MB for p in small]
        add(WARN, "F03", f"{len(small)} dari {len(all_imgs)} foto core box < 5 MB ({min(sizes):.1f}–{max(sizes):.1f} MB)", "Logging hal. 21: foto 5–10 MB")
    if large:
        add(WARN, "F03", f"{len(large)} foto core box > 10 MB", "Logging hal. 21: foto 5–10 MB")
    return f, info


def analyze_hole(folder: Path, project_override: str | None = None) -> dict:
    hole = folder.name.strip()
    excels = find_excel(folder)
    project = project_override or detect_project(hole) or "GC"
    result = {"hole": hole, "path": str(folder), "project": project, "project_detected": detect_project(hole),
              "findings": [], "samples": [], "stats": {}, "header": {}}
    if not excels:
        result["findings"].append(Finding(ERROR, "F01", "Isi folder", "File Excel logging tidak ditemukan", hole).to_dict())
        return result
    excel = next((p for p in excels if p.stem.upper() == hole.upper()), excels[0])
    try:
        hw = read_workbook(excel)
    except Exception as e:  # file rusak / terkunci
        result["findings"].append(Finding(ERROR, "X00", "Struktur file", f"Gagal membaca {excel.name}: {e}", hole).to_dict())
        return result
    checker = HoleChecker(hole, hw, project)
    findings = checker.run(hw.legend_codes)
    ff, finfo = check_folder(hole, folder, checker.stats.get("eoh"), bool(checker.blanks), bool(checker.dups))
    findings += ff
    flags: dict[str, list[dict]] = {}
    for fd in findings:
        if fd.sample_id:
            flags.setdefault(fd.sample_id, []).append({"severity": fd.severity, "field": fd.field, "message": fd.message})
    samples = []
    for s in hw.samples:
        d = s.to_dict()
        d["kind"] = "blank" if s in checker.blanks else "dup" if s in checker.dups else "regular"
        d["flags"] = flags.get(s.sample_id, [])
        samples.append(d)
    result.update(
        excel=str(excel), header=hw.header, samples=samples,
        findings=[x.to_dict() for x in findings],
        stats={**checker.stats, **finfo},
        sheets={"logging": hw.logging_sheets, "recovery": hw.recovery_sheet, "skipped": hw.skipped_sheets},
        runs=[{"from": r.depth_from, "to": r.depth_to, "run": r.run, "core": r.core, "pct": r.pct} for r in hw.runs],
    )
    return result


def _counts(findings: list[dict]) -> dict:
    c = Counter(f["severity"] for f in findings)
    return {"error": c.get(ERROR, 0), "warning": c.get(WARN, 0), "info": c.get(INFO, 0)}


def analyze_dpo(path: str, project_override: str | None = None) -> dict:
    root = Path(path)
    if not root.is_dir():
        raise FileNotFoundError(f"Folder tidak ditemukan: {path}")
    if is_hole_folder(root):
        hole_dirs = [root]
    else:
        hole_dirs = sorted(d for d in root.iterdir() if d.is_dir() and is_hole_folder(d))
    holes = [analyze_hole(d, project_override) for d in hole_dirs]
    dpo_findings: list[Finding] = []
    name = root.name

    def add(sev, code, msg, sop=""):
        dpo_findings.append(Finding(sev, code, "DPO", msg, "", "", name, sop))

    if not holes:
        add(ERROR, "P00", "Tidak ada folder Hole ID berisi file Excel logging di folder ini")
    projects = {h["project"] for h in holes}
    project = project_override or (projects.pop() if len(projects) == 1 else "GC")
    if len({h["project_detected"] for h in holes if h["project_detected"]}) > 1:
        add(ERROR, "P01", "Hole ID dalam satu DPO bercampur GC (3 huruf) dan RDP (2 huruf)")
    for h in holes:
        if h["project_detected"] is None:
            add(WARN, "P01", f"Type project {h['hole']} tidak bisa dideteksi dari Hole ID (bukan 2/3 huruf + angka)")
    dpo_ids = Counter(h["header"].get("dpo_id", "") for h in holes if h["header"].get("dpo_id"))
    dpo_id = dpo_ids.most_common(1)[0][0] if dpo_ids else ""
    if len(dpo_ids) > 1:
        add(ERROR, "P02", "DPO ID berbeda antar hole: " + ", ".join(f"{k} ({v} hole)" for k, v in dpo_ids.items()))
    for h in holes:
        hid = h["header"].get("dpo_id", "")
        if dpo_id and hid and hid != dpo_id:
            add(ERROR, "P02", f"{h['hole']}: DPO ID '{hid}' berbeda dari DPO lain '{dpo_id}'")
    if dpo_id and len(hole_dirs) > 1 and re.search(r"\d", name) and dpo_id.upper() not in name.upper():
        add(WARN, "P02", f"Nama folder '{name}' tidak memuat DPO ID '{dpo_id}'")
    all_ids = Counter(s["sample_id"].upper() for h in holes for s in h["samples"] if s["sample_id"])
    for sid, n in all_ids.items():
        if n > 1 and len(holes) > 1:
            add(ERROR, "P03", f"Sample ID {sid} muncul {n}x dalam DPO")

    n_samples = sum(len(h["samples"]) for h in holes)
    n_blank = sum(h["stats"].get("blanks", 0) for h in holes)
    n_dup = sum(h["stats"].get("dups", 0) for h in holes)
    need_blank, need_dup = required_qaqc(n_samples, project)
    qaqc_ok = True
    if n_blank < need_blank:
        qaqc_ok = False
        add(ERROR, "Q10", f"Sample blank kurang: {n_blank} dari minimal {need_blank} untuk {n_samples} sampel (1 per 50)", "Logging hal. 21–22")
    if project == "GC" and n_dup < need_dup:
        qaqc_ok = False
        add(ERROR, "Q11", f"Sample duplicate kurang: {n_dup} dari minimal {need_dup} untuk {n_samples} sampel (1 per 30, GC)", "Logging hal. 21–22")
    if project == "RDP" and n_dup:
        qaqc_ok = False
        add(ERROR, "Q11", f"Project RDP tetapi ada {n_dup} sampel duplicate", "Logging hal. 22")
    if n_samples > 130:
        add(WARN, "Q12", f"DPO berisi {n_samples} sampel (normal ±100)", "Logging hal. 23")
    for h in holes:
        if h["samples"] and not h["stats"].get("blanks") and not h["stats"].get("dups"):
            add(INFO, "Q13", f"{h['hole']} tidak memiliki blank maupun duplicate")

    dpo_f = [x.to_dict() for x in dpo_findings]
    for h in holes:
        h["counts"] = _counts(h["findings"])
        h["status"] = "error" if h["counts"]["error"] else "warning" if h["counts"]["warning"] else "ok"
    all_f = dpo_f + [f for h in holes for f in h["findings"]]
    return {
        "path": str(root), "name": name, "dpo_id": dpo_id or name, "project": project,
        "holes": holes, "findings": dpo_f,
        "qaqc": {"samples": n_samples, "blank": n_blank, "dup": n_dup, "need_blank": need_blank,
                 "need_dup": need_dup, "ok": qaqc_ok},
        "counts": _counts(all_f),
        "manual_check": (not qaqc_ok) or any(f["severity"] == ERROR for f in all_f),
    }
