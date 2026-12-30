# SPDX-License-Identifier: GPL-3.0-or-later
"""Failure cases for the collection test prerequisite."""

import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import stage_collections as stage


class StageTests(unittest.TestCase):
    def test_changed_archive_rejected_before_extract(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(stage.urllib.request, "urlopen", side_effect=lambda *_a, **_k: io.BytesIO(b"changed")):
                with self.assertRaisesRegex(SystemExit, "Source digest mismatch"):
                    stage.source_tree(stage.SOURCES[0], Path(tmp))
                with self.assertRaisesRegex(SystemExit, "Collection digest mismatch"):
                    stage.common_release(Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_existing_unmanaged_directory_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / ".cache" / "ansible-network-check"
            directory.mkdir(parents=True)
            with patch.object(Path, "home", return_value=Path(tmp)):
                with patch.dict(os.environ, ANSIBLE_WORKSPACE=str(directory)):
                    with self.assertRaisesRegex(SystemExit, "unmanaged directory"):
                        stage.main()
            self.assertTrue(directory.is_dir())


if __name__ == "__main__":
    unittest.main()
