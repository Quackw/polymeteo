import os
import unittest

from project_paths import DATA_DIR, DOCS_DIR, LOGS_DIR, RUNTIME_DIR, data_file


class ProjectPathsTests(unittest.TestCase):
    def test_runtime_directories_exist(self):
        self.assertTrue(DATA_DIR.exists())
        self.assertTrue(DOCS_DIR.exists())
        self.assertTrue(LOGS_DIR.exists())
        self.assertTrue(RUNTIME_DIR.exists())

    def test_data_file_prefers_project_path_for_new_files(self):
        target = data_file("unit_test_sample.json")
        self.assertEqual(target.parent, DATA_DIR)


if __name__ == "__main__":
    unittest.main()
