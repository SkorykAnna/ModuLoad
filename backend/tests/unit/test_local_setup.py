import importlib.util
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from urllib.parse import urlparse

SCRIPT = Path(__file__).resolve().parents[3] / "scripts/setup_local.py"
spec = importlib.util.spec_from_file_location("setup_local", SCRIPT)
assert spec is not None and spec.loader is not None
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class LocalSetupTests(unittest.TestCase):
    def test_generated_credentials_stay_local_and_are_not_printed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            output = io.StringIO()
            with redirect_stdout(output):
                setup.create_local_env(path)
            values = dict(
                line.split("=", 1)
                for line in path.read_text().splitlines()
                if line and not line.startswith("#")
            )
            password = values["TMS_DB_PASSWORD"]
            self.assertGreaterEqual(len(password), 40)
            self.assertNotIn(password, output.getvalue())
            url = urlparse(values["TMS_DATABASE_URL"])
            self.assertEqual(url.hostname, "127.0.0.1")
            self.assertEqual(url.username, "tms_demo")
            self.assertEqual(url.password, password)
            self.assertEqual(url.path, "/tms_demo")

    def test_existing_env_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            original = b"# synthetic existing settings\n"
            path.write_bytes(original)
            with self.assertRaisesRegex(SystemExit, "left unchanged"):
                setup.create_local_env(path)
            self.assertEqual(path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
