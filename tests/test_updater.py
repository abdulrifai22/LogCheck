"""Regresi bug v1.0.0/1.0.1: skrip update mati tanpa menyalin file (DETACHED_PROCESS)."""
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from logcheck.updater import launch_swap, parse_version


class UpdaterTests(unittest.TestCase):
    def test_parse_version(self):
        self.assertGreater(parse_version("v1.0.2"), parse_version("1.0.1"))
        self.assertEqual(parse_version("1.2"), (1, 2, 0))

    @unittest.skipUnless(sys.platform == "win32", "khusus Windows")
    def test_swap_runs_after_parent_exits(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "src" / "_internal").mkdir(parents=True)
            (t / "src" / "_internal" / "new.txt").write_text("v2")
            (t / "dst").mkdir()
            (t / "stage").mkdir()
            parent = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(2)"])
            log = launch_swap(t / "src", t / "dst", t / "stage", parent.pid, exe_name="tidak_ada.exe")
            # belum boleh menyalin selama proses lama masih hidup
            time.sleep(0.5)
            self.assertFalse((t / "dst" / "_internal" / "new.txt").exists())
            parent.wait()
            for _ in range(30):
                if (t / "dst" / "_internal" / "new.txt").exists():
                    break
                time.sleep(0.5)
            self.assertTrue((t / "dst" / "_internal" / "new.txt").exists(), log.read_text(errors="replace") if log.exists() else "no log")
            time.sleep(1)  # beri waktu cmd selesai sebelum folder sementara dihapus


if __name__ == "__main__":
    unittest.main()
