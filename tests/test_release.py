import importlib.util
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("skill_release_packager", ROOT/"tools/package_release.py")
packager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packager)


class ReleaseTests(unittest.TestCase):
    def test_release_excludes_private_work_and_is_byte_repeatable(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            skill = root/"skills/hidrawing-ip-design"
            skill.mkdir(parents=True)
            (skill/"SKILL.md").write_text("public fixture", encoding="utf-8")
            (root/"README.md").write_text("public readme", encoding="utf-8")
            for folder in [".venv", ".qa", "work", "outputs"]:
                (root/folder).mkdir()
                (root/folder/"private.png").write_bytes(b"private user artwork")
            (root/".env").write_text("FAKE_SECRET=not-public", encoding="utf-8")
            (skill/"__pycache__").mkdir()
            (skill/"__pycache__/not-public.pyc").write_bytes(b"compiled")
            with mock.patch.object(packager, "ROOT", root):
                first = packager.package()
                second = packager.package()
            self.assertEqual(first["artifacts"], second["artifacts"])
            self.assertEqual(len(first["artifacts"]), 1)
            self.assertEqual(first["artifacts"][0]["file"], "hidrawing-ip-design-skill.zip")
            with zipfile.ZipFile(root/"dist"/first["artifacts"][0]["file"]) as archive:
                self.assertIsNone(archive.testzip())
                self.assertEqual(set(archive.namelist()), {"hidrawing-ip-design-skill/README.md", "hidrawing-ip-design-skill/skills/hidrawing-ip-design/SKILL.md", "hidrawing-ip-design-skill/release-manifest.json"})
                inventory = json.loads(archive.read("hidrawing-ip-design-skill/release-manifest.json"))
                self.assertEqual(inventory["version"], packager.VERSION)
                self.assertEqual(inventory["source_files"], first["source_files"])
                for item in inventory["source_files"]:
                    data = archive.read("hidrawing-ip-design-skill/" + item["path"])
                    self.assertEqual(item["bytes"], len(data))
                    self.assertEqual(item["sha256"], hashlib.sha256(data).hexdigest())
                self.assertNotIn(b"FAKE_SECRET", b"".join(archive.read(name) for name in archive.namelist()))


if __name__ == "__main__":
    unittest.main()
