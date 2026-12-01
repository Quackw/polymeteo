import unittest

from analysis.operator_lessons_parser import parse_operator_lesson_casebook


class OperatorLessonsParserTests(unittest.TestCase):
    def test_parses_sections_and_fields(self):
        sample = """# Operator Lesson Casebook

## TEST_LESSON

- **Source:** https://example.com/market
- **Station:** Test Airport / TSTT
- **Date:** 2026-05-05
- **Pattern:** sample pattern
- **Status:** casebook only

## SECOND_LESSON

- **Station:** Second Station / ABCD
- **Machine rule:** no new live rule yet.
"""
        lessons = parse_operator_lesson_casebook(sample)
        self.assertEqual(len(lessons), 2)
        first = lessons[0]
        self.assertEqual(first["lesson_id"], "TEST_LESSON")
        self.assertEqual(first["source_url"], "https://example.com/market")
        self.assertEqual(first["station_icao"], "TSTT")
        second = lessons[1]
        self.assertEqual(second["lesson_id"], "SECOND_LESSON")
        self.assertEqual(second["station_icao"], "ABCD")
        self.assertIn("machine_rule", second)


if __name__ == "__main__":
    unittest.main()
