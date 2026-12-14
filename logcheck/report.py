"""Export hasil pengecekan ke Excel."""
from __future__ import annotations

from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from . import __version__

FILL = {"error": "FDECEA", "warning": "FFF4E5", "info": "E6F1FA"}


def export_excel(result: dict, path: str) -> str:
    wb = Workbook()
    ws = wb.active
    ws.title = "Ringkasan"
    q = result["qaqc"]
    rows = [
        ("LogCheck", f"v{__version__}"),
        ("Tanggal cek", datetime.now().strftime("%d/%m/%Y %H:%M")),
        ("Folder", result["path"]),
        ("DPO ID", result["dpo_id"]),
        ("Type project", result["project"]),
        ("Jumlah hole", len(result["holes"])),
        ("Total sampel", q["samples"]),
        ("Sample blank", f"{q['blank']} (min {q['need_blank']})"),
        ("Sample duplicate", f"{q['dup']} (min {q['need_dup']})" if result["project"] == "GC" else f"{q['dup']} (RDP: tidak dipakai)"),
        ("Error", result["counts"]["error"]),
        ("Warning", result["counts"]["warning"]),
        ("Status", "PERLU CEK MANUAL" if result["manual_check"] else "Sesuai SOP"),
    ]
    for r in rows:
        ws.append(r)
    for c in ws["A"]:
        c.font = Font(bold=True)
    ws.append([])
    ws.append(["Hole ID", "EOH", "Sampel", "Blank", "Dup", "Total Rec hitung", "Error", "Warning", "Status"])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    for h in result["holes"]:
        st = h.get("stats", {})
        ws.append([h["hole"], st.get("eoh"), st.get("samples"), st.get("blanks"), st.get("dups"),
                   st.get("total_rec_calc"), h["counts"]["error"], h["counts"]["warning"], h["status"].upper()])
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 60

    wf = wb.create_sheet("Temuan")
    head = ["Tingkat", "Kode", "Kategori", "Hole ID", "Sample ID", "Lokasi", "Temuan", "Acuan SOP", "Sudah dicek"]
    wf.append(head)
    for c in wf[1]:
        c.font = Font(bold=True)
    order = {"error": 0, "warning": 1, "info": 2}
    allf = result["findings"] + [f for h in result["holes"] for f in h["findings"]]
    for f in sorted(allf, key=lambda f: (order.get(f["severity"], 3), f["hole"], f["sample_id"])):
        wf.append([f["severity"].upper(), f["code"], f["category"], f["hole"], f["sample_id"], f["location"], f["message"], f["sop"], ""])
        fill = PatternFill("solid", fgColor=FILL.get(f["severity"], "FFFFFF"))
        wf.cell(wf.max_row, 1).fill = fill
    for col, w in zip("ABCDEFGHI", (10, 7, 18, 12, 14, 22, 90, 30, 12)):
        wf.column_dimensions[col].width = w
    for row in wf.iter_rows(min_row=2):
        row[6].alignment = Alignment(wrap_text=True, vertical="top")
    wf.freeze_panes = "A2"
    wf.auto_filter.ref = wf.dimensions
    wb.save(path)
    return path
