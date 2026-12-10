import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class AdminQuestionTransferOverlayTests(unittest.TestCase):
    def test_overlay_patches_only_admin_surface_and_is_repeatable_guarded(self):
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            files = {
                "server": (ROOT / "webapp_server.py", temp_path / "webapp_server.py"),
                "js": (ROOT / "web_static/admin.js", temp_path / "admin.js"),
                "css": (ROOT / "web_static/admin.css", temp_path / "admin.css"),
                "html": (ROOT / "web_static/admin.html", temp_path / "admin.html"),
            }
            for source, target in files.values():
                shutil.copyfile(source, target)

            command = [
                sys.executable,
                str(ROOT / "deploy/patch_admin_question_transfer_overlay.py"),
                str(files["server"][1]), str(files["js"][1]),
                str(files["css"][1]), str(files["html"][1]),
            ]
            subprocess.run(command, check=True, capture_output=True, text=True)
            patched_server = files["server"][1].read_text()
            patched_js = files["js"][1].read_text()
            patched_html = files["html"][1].read_text()
            self.assertIn('"/api/admin/question/{id}/move"', patched_server)
            self.assertIn("UPDATE question_history SET subject=?", patched_server)
            self.assertIn("UPDATE web_google_history SET subject=?", patched_server)
            self.assertIn("question_cycle_seen", patched_server)
            self.assertIn("Перенести в другой предмет", patched_js)
            self.assertIn("admin.js?v=11", patched_html)

            second_run = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(second_run.returncode, 0)
            self.assertIn("already present", second_run.stderr + second_run.stdout)


if __name__ == "__main__":
    unittest.main()
