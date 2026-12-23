# <wtl> project: agents | file: tests/test_scan.py | author: watchthelight </wtl>
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# fixtures are assembled at run time so this file itself stays clean for the scanner
TOKEN = "ghp_" + "a1B2c3D4e5" * 4
WIN = "C:/Us" + "ers/jdoe/project"
WIN_BACK = "C:\\Us" + "ers\\jdoe\\project"


def scan(data: bytes, name="f.txt"):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / name
        p.write_bytes(data)
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "scan.py"), str(p)], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr


class Scan(unittest.TestCase):
    def test_clean_text_passes(self):
        self.assertEqual(scan(b"nothing to see here\nport 8080 and version 1.2.3.4 and v1.2.3.4\n")[0], 0)

    def test_utf8_token_is_found(self):
        self.assertEqual(scan(("key " + TOKEN + "\n").encode())[0], 1)

    def test_home_path_with_forward_slashes_is_found(self):
        self.assertEqual(scan(("see " + WIN + "\n").encode())[0], 1)
        self.assertEqual(scan(("see " + WIN_BACK + "\n").encode())[0], 1)

    def test_known_placeholder_users_pass(self):
        self.assertEqual(scan(b"C:/Users/you/project and /home/runner/work\n")[0], 0)

    def test_private_repo_name_and_local_folders_are_found(self):
        hk, rea = "Hack" + "intosh", "R" + "EA"
        for bad in ("the private " + "project" + "-legion repo", "root C:/Us" + "ers/" + hk + "/x",
                    "root C:\\Us" + "ers\\" + rea + "\\_toolkit", "see ~/" + hk + "/evidence",
                    "see /ho" + "me/me2/" + hk):
            self.assertEqual(scan((bad + "\n").encode())[0], 1, bad)

    def test_private_repo_name_is_found_in_every_form_and_not_told_by_the_scanner(self):
        name = "project" + "-legion"
        for bad in (name, name.upper(), f"https://example.org/some-org/{name}.git", f"copy of my-{name}-old", f"'{name}'"):
            self.assertEqual(scan((bad + "\n").encode())[0], 1, bad)
        for good in (name + "naire", "sub" + name, name.replace("-", " "), name.replace("-", "_")):
            self.assertEqual(scan((good + "\n").encode())[0], 0, good)
        self.assertNotIn(name, (ROOT / "tools" / "scan.py").read_text(encoding="utf-8").lower())

    def test_neutral_words_and_variables_pass(self):
        for good in ("the private project repo in $LEGION_ROOT", "Hackintosh drivers and legion-hackintosh notes",
                     "C:/Users/<workspace>/tools and ~/src/agents", "path $LEGION_ROOT/evidence/native"):
            self.assertEqual(scan((good + "\n").encode())[0], 0, good)

    def test_utf16_file_is_scanned(self):
        code, out = scan(("key " + TOKEN + "\n").encode("utf-16"))
        self.assertEqual(code, 1, out)

    def test_latin1_file_is_scanned(self):
        code, out = scan(("caf\xe9 " + TOKEN + "\n").encode("latin-1"))
        self.assertEqual(code, 1, out)

    def test_clean_utf16_and_latin1_files_pass(self):
        self.assertEqual(scan("hello\n".encode("utf-16"))[0], 0)
        self.assertEqual(scan("caf\xe9\n".encode("latin-1"))[0], 0)

    def test_binary_file_is_reported_as_skipped(self):
        code, out = scan(b"\x00\x01\x02\xff\xfe\x00binary\x00", "blob.bin")
        self.assertEqual(code, 0)
        self.assertIn("skipped", out)


if __name__ == "__main__":
    unittest.main()
