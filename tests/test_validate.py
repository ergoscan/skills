"""The validator itself: a good skill passes, broken ones fail."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import validate_skills  # noqa: E402


class ValidatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def skill(self, name: str, body: str) -> Path:
        folder = self.tmp / name
        folder.mkdir()
        (folder / "SKILL.md").write_text(body, encoding="utf-8")
        return folder

    def test_repo_skills_pass(self):
        for folder in sorted((ROOT / "skills").iterdir()):
            with self.subTest(folder.name):
                self.assertEqual(validate_skills.check_skill(folder), [])

    def test_name_must_match_folder(self):
        folder = self.skill("one", "---\nname: two\ndescription: x\n---\n")
        self.assertTrue(any("folder name" in p for p in validate_skills.check_skill(folder)))

    def test_folded_description_and_metadata(self):
        folder = self.skill("ok-skill", "---\nname: ok-skill\ndescription: >-\n  line one\n  line two\nmetadata:\n  a: b\n---\n")
        self.assertEqual(validate_skills.check_skill(folder), [])
        meta = validate_skills.frontmatter((folder / "SKILL.md").read_text())
        self.assertEqual(meta["description"], "line one line two")
        self.assertEqual(meta["metadata"], {"a": "b"})

    def test_broken_link_fails(self):
        folder = self.skill("linky", "---\nname: linky\ndescription: x\n---\nSee [ref](references/missing.md).\n")
        self.assertTrue(any("broken link" in p for p in validate_skills.check_skill(folder)))

    def test_missing_frontmatter_fails(self):
        folder = self.skill("bare", "# no frontmatter\n")
        self.assertTrue(validate_skills.check_skill(folder))

    def test_long_description_fails(self):
        folder = self.skill("long", "---\nname: long\ndescription: " + "x" * 1100 + "\n---\n")
        self.assertTrue(any("limit 1024" in p for p in validate_skills.check_skill(folder)))

    def test_garbled_agents_yaml_fails(self):
        folder = self.skill("tool", "---\nname: tool\ndescription: x\n---\n")
        (folder / "agents").mkdir()
        (folder / "agents" / "openai.yaml").write_text(
            'interface:\n  display_name: "Tool"\n  short_description: "Does it"\n  default_prompt: " junk:Use $tool to go."\n'
        )
        self.assertTrue(any("default_prompt" in p for p in validate_skills.check_skill(folder)))
        (folder / "agents" / "openai.yaml").write_text(
            'interface:\n  display_name: "Tool"\n  short_description: "Does it"\n  default_prompt: "Use $tool to go."\n'
        )
        self.assertEqual(validate_skills.check_skill(folder), [])


if __name__ == "__main__":
    unittest.main()
