"""Tes aturan dengan workbook sintetis (tidak memakai data asli perusahaan)."""
import tempfile
import unittest
from pathlib import Path

import openpyxl

from logcheck.analyzer import analyze_dpo
from logcheck.rules import detect_project, pair_tag, required_qaqc

HOLE = "ABC1234"


def make_hole(root: Path, hole=HOLE, mutate=None, log_name="LOGGING", rec_name="RECOVERY", headers=None, extra_sheet=False):
    """Hole 0-10 m: LIM 0-3, FSAP 3-5, RSAP 5-7, blank, BRK 7-10 (2 sheet tidak perlu), + 1 dup."""
    rows = [
        # from,to,len,rec,major,minor,minor%,rock%,rock,min1,min2,wd,wdmin,serp,remark
        [0, 1, 1, 100, "LIM", None, None, None, None, "Gth", "Hmt", 6, None, None, None],
        [1, 2, 1, 100, "LIM", None, None, None, None, "Gth", "Hmt", 6, None, None, None],
        [2, 3, 1, 100, "LIM", None, None, None, None, "Gth", "Mn", 6, None, None, None],
        [3, 4, 1, 100, "FSAP", "RZ", 10, 10, "SEP", "Gth", "Si", 5, 3, "L", "/P1"],
        [4, 5, 1, 100, "FSAP", None, None, None, None, "Gth", "Si", 5, None, None, None],
        [5, 6, 0.8, 80, "RSAP", None, None, 100, "SEP", "Ant", "Si", 3, None, "M", "CORELOSS 0.20 M"],
        [6, 7, 1, 100, "RSAP", None, None, 100, "SEP", "Ant", "Si", 3, None, "M", None],
        "BLANK",
        [7, 8, 1, 100, "BRK", None, None, 100, "SEP", "Pyx", "Cr", 1, None, "H", None],
        [8, 9, 1, 100, "BRK", None, None, 100, "SEP", "Pyx", "Cr", 1, None, "H", None],
        [9, 10, 1, 100, "BRK", None, None, 100, "SEP", "Pyx", "Cr", 1, None, "H", None],
        [3, 4, 1, 100, "FSAP", "RZ", 10, 10, "SEP", "Gth", "Si", 5, 3, "L", "/FD1"],
    ]
    if mutate:
        mutate(rows)
    n = len(rows)
    folder = root / hole
    folder.mkdir(parents=True)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = log_name
    header = [("EOH", "10,00 M"), ("Thickness of  Limonite", "3,00 M"), ("Thickness of SAP (Fsap + Rsap)", "4,00 M"),
              ("Total Rec (%)", "98,00%"), ("DPO ID", "DPO0001"), ("Number of samples", f"{hole}01-{hole}{n:02d}"),
              ("Core Size", "HQ")]
    for i, (k, v) in enumerate(header, start=1):
        ws.cell(i, 1, k); ws.cell(i, 3, ":"); ws.cell(i, 4, v)
    right = [("Date Commence", "01/01/2026"), ("Date Completed", "02/01/2026"), ("Rig Number", "R-1"),
             ("Driller Name", "X"), ("Geologist Name", "Y"), ("Sampled By", "Z")]
    for i, (k, v) in enumerate(right, start=1):
        ws.cell(i, 20, k); ws.cell(i, 24, ":"); ws.cell(i, 25, v)
    top = ["Depth From", "Depth To", "Sample Length", None, "Sample Rec %", "Major", "Minor", "Minor %", "Rock%",
           "Rock Type", "Sample ID", "Mineral", None, None, None, "Weathering degree", None, "Serpentinization rate", "Remark"]
    if headers:
        top = [headers.get(v, v) for v in top]
    for c, v in enumerate(top, start=1):
        ws.cell(11, c, v)
    for c, v in zip(range(12, 18), ["Min 1", "Min 2", "Min 3", "Min 4", "Major", "Minor"]):
        ws.cell(12, c, v)
    r = 13
    for i, row in enumerate(rows, start=1):
        sid = f"{hole}{i:02d}"
        if row == "BLANK":
            ws.cell(r, 11, sid); ws.cell(r, 19, "SAMPEL BLANK")
        else:
            f, t, ln, rec, maj, mi, mip, rp, rt, m1, m2, wd, wdm, sp, rem = row
            vals = {1: f, 2: t, 3: ln, 5: rec, 6: maj, 7: mi, 8: mip, 9: rp, 10: rt, 11: sid, 12: m1, 13: m2,
                    16: wd, 17: wdm, 18: sp, 19: rem}
            for c, v in vals.items():
                if v is not None:
                    ws.cell(r, c, v)
            if isinstance(row[-1], str) and row[-1].startswith("SID="):
                ws.cell(r, 11, row[-1][4:]); ws.cell(r, 19, None)
        r += 1
    ws.cell(r + 1, 1, "Remark")
    if extra_sheet:
        junk = wb.create_sheet("Legenda")
        junk["A1"] = "Kode mineral"; junk["A2"] = "Gth"; junk["B2"] = "Goethite"
    rec = wb.create_sheet(rec_name)
    rec.cell(3, 1, "DRILL HOLE"); rec.cell(3, 2, hole)
    rec.cell(2, 3, "TOTAL DEPTH :"); rec.cell(2, 4, "10,00 M")
    for c, v in enumerate(["DATE", "DRILLING", None, "DRILL RUN (m)", "DRILL CORE RECOVERY (m)", "PERCENTAGE RECOVERY (%)"], start=1):
        rec.cell(6, c, v)
    rec.cell(7, 2, "FROM (m)"); rec.cell(7, 3, "TO (m)")
    rr = 8
    for i in range(10):
        core = 0.8 if i == 5 else 1
        rec.cell(rr, 1, "01/01/2026"); rec.cell(rr, 2, i); rec.cell(rr, 3, i + 1); rec.cell(rr, 4, 1)
        rec.cell(rr, 5, core); rec.cell(rr, 6, core * 100)
        rr += 1
    rec.cell(rr, 1, "Notes :"); rec.cell(rr, 2, "PIPA 3 M ="); rec.cell(rr, 3, 2); rec.cell(rr, 4, 6)
    rec.cell(rr + 1, 2, "PIPA 1 M ="); rec.cell(rr + 1, 3, 2); rec.cell(rr + 1, 4, 2); rec.cell(rr + 1, 6, "98,00%")
    rec.cell(rr + 2, 2, "SUB ="); rec.cell(rr + 2, 4, 0.2)
    rec.cell(rr + 3, 2, "BARREL LENGTH"); rec.cell(rr + 3, 4, 2.6)
    rec.cell(rr + 5, 2, "SISA PIPA")
    rec.cell(rr + 6, 2, "KONSTAN"); rec.cell(rr + 6, 4, 0.8)
    rec.cell(rr + 7, 2, "DEPTH"); rec.cell(rr + 7, 4, 10)
    wb.save(folder / f"{hole}.xlsx")
    return folder


def codes(result, sev="error"):
    return [f["code"] for h in result["holes"] for f in h["findings"] if f["severity"] == sev and f["category"] != "Isi folder"]


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "DPO0001"

    def tearDown(self):
        self.tmp.cleanup()

    def run_hole(self, mutate=None):
        make_hole(self.root, mutate=mutate)
        return analyze_dpo(str(self.root))

    def test_clean_hole_has_no_logging_errors(self):
        r = self.run_hole()
        self.assertEqual(codes(r), ["R03"])  # hanya recovery 80% tanpa catatan recovery test
        self.assertEqual(r["holes"][0]["stats"]["dups"], 1)
        self.assertEqual(r["holes"][0]["stats"]["blanks"], 1)

    def test_project_detection(self):
        self.assertEqual(detect_project("KRG7913"), "GC")
        self.assertEqual(detect_project("KR7913"), "RDP")
        self.assertIsNone(detect_project("7913"))

    def test_pair_tag(self):
        self.assertEqual(pair_tag("CORELOSS 0.07 M/P1"), ("P", 1))
        self.assertEqual(pair_tag("CORELOSS 0.07 M/FD1"), ("D", 1))
        self.assertEqual(pair_tag("F2"), ("D", 2))

    def test_serp_on_limonite(self):
        def m(rows): rows[1][13] = "L"
        self.assertIn("L03", codes(self.run_hole(m)))

    def test_rock_pct_blank_ok_for_fine_without_rocky_minor(self):
        r = self.run_hole()
        self.assertNotIn("L02", codes(r))

    def test_sample_id_typo(self):
        def m(rows): rows[2][-1] = "SID=ABC12303X"
        r = self.run_hole(m)
        msgs = [f["message"] for f in r["holes"][0]["findings"] if f["code"] == "S01"]
        self.assertTrue(any("ABC123403" in x for x in msgs), msgs)

    def test_duplicate_must_match_parent(self):
        def m(rows): rows[-1][4] = "RSAP"
        r = self.run_hole(m)
        self.assertIn("Q04", codes(r))

    def test_number_of_samples_mismatch(self):
        make_hole(self.root)
        wb = openpyxl.load_workbook(self.root / HOLE / f"{HOLE}.xlsx")
        wb["LOGGING"]["D6"] = f"{HOLE}01-{HOLE}10"
        wb.save(self.root / HOLE / f"{HOLE}.xlsx")
        r = analyze_dpo(str(self.root))
        self.assertIn("H05", codes(r))

    def test_hole_id_mismatch_recovery(self):
        make_hole(self.root)
        wb = openpyxl.load_workbook(self.root / HOLE / f"{HOLE}.xlsx")
        wb["RECOVERY"]["B3"] = "ABC1243"
        wb.save(self.root / HOLE / f"{HOLE}.xlsx")
        self.assertIn("H01", codes(analyze_dpo(str(self.root))))

    def test_other_sheet_names_are_read(self):
        make_hole(self.root, log_name="Log", rec_name="Rec", extra_sheet=True)
        r = analyze_dpo(str(self.root))
        self.assertEqual(codes(r), ["R03"])
        self.assertEqual(r["holes"][0]["stats"]["samples"], 12)

    def test_column_header_variants(self):
        variants = {"Depth From": "From (m)", "Depth To": "To (m)", "Sample ID": "Sample No", "Sample Rec %": "Rec %",
                    "Sample Length": "Length", "Remark": "Keterangan", "Rock Type": "Lithology"}
        make_hole(self.root, log_name="Sample Log", headers=variants)
        r = analyze_dpo(str(self.root))
        self.assertEqual(codes(r), ["R03"])

    def test_no_logging_sheet_reported(self):
        make_hole(self.root, headers={"Sample ID": "Xyz", "Depth From": "Abc"})
        self.assertIn("X01", codes(analyze_dpo(str(self.root))))

    def test_required_qaqc(self):
        self.assertEqual(required_qaqc(100, "GC"), (2, 3))
        self.assertEqual(required_qaqc(37, "GC"), (1, 1))
        self.assertEqual(required_qaqc(100, "RDP"), (2, 0))


if __name__ == "__main__":
    unittest.main()
