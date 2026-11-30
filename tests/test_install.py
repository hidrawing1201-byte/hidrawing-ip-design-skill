import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("skill_local_installer", ROOT/"install.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root/"source"
        self.source.mkdir()
        (self.source/"SKILL.md").write_text("---\nname: hidrawing-ip-design\ndescription: fixture\n---\n", encoding="utf-8")
        (self.source/"scripts").mkdir()
        (self.source/"scripts/helper.py").write_text("print('fixture')\n", encoding="utf-8")
        self.target = self.root/"user/.agents/skills"
        self.addCleanup(self.temp.cleanup)

    def test_install_copies_only_portable_sources_and_reuses_identical_installation(self):
        (self.source/".env").write_text("FAKE_KEY=do-not-copy", encoding="utf-8")
        (self.source/"scripts/__pycache__").mkdir()
        (self.source/"scripts/__pycache__/helper.pyc").write_bytes(b"not-public")
        installed = installer.install(self.source, self.target)
        destination = Path(installed["destination"])
        self.assertFalse((destination/".env").exists())
        self.assertFalse((destination/"scripts/__pycache__").exists())
        self.assertEqual((destination/"scripts/helper.py").read_bytes(), (self.source/"scripts/helper.py").read_bytes())
        self.assertEqual(installer.install(self.source, self.target)["status"], "already-installed")

    def test_upgrade_preserves_prior_bytes_outside_discovered_skills(self):
        installed = installer.install(self.source, self.target)
        original = Path(installed["destination"])/"scripts/helper.py"
        original.write_bytes(b"prior user customization")
        with self.assertRaisesRegex(ValueError, "--upgrade"):
            installer.install(self.source, self.target)
        result = installer.install(self.source, self.target, upgrade=True)
        backup = Path(result["backup"])
        self.assertEqual((backup/"scripts/helper.py").read_bytes(), b"prior user customization")
        self.assertFalse(backup.is_relative_to(self.target))
        self.assertEqual(len(list(self.target.glob("*/SKILL.md"))), 1)
        self.assertEqual(original.read_bytes(), (self.source/"scripts/helper.py").read_bytes())

    def test_dry_run_and_same_source_guard_do_not_write_user_directories(self):
        self.assertEqual(installer.install(self.source, self.target, dry_run=True)["status"], "dry-run")
        self.assertFalse(self.target.exists())
        source = self.root/installer.NAME
        source.mkdir()
        (source/"SKILL.md").write_text("fixture", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "must differ"):
            installer.install(source, self.root)

    def test_symlinked_source_is_rejected_when_supported(self):
        target = self.root/"private.txt"
        target.write_text("private", encoding="utf-8")
        link = self.source/"scripts/private.py"
        try:
            link.symlink_to(target)
        except OSError:
            self.skipTest("Symlink creation unavailable on this account")
        with self.assertRaisesRegex(ValueError, "symlink"):
            installer.install(self.source, self.target)
        self.assertFalse(self.target.exists())


if __name__ == "__main__":
    unittest.main()
