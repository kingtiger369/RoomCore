import ast
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class Python38CompatibilityTests(unittest.TestCase):
    def test_all_sources_parse_with_python_38_grammar(self) -> None:
        source_files = sorted((PROJECT_ROOT / "roomcore").rglob("*.py"))
        source_files += sorted((PROJECT_ROOT / "tests").rglob("*.py"))
        source_files += sorted((PROJECT_ROOT / "firmware").rglob("*.py"))
        self.assertTrue(source_files)

        for path in source_files:
            with self.subTest(path=str(path.relative_to(PROJECT_ROOT))):
                source = path.read_text(encoding="utf-8")
                try:
                    ast.parse(
                        source,
                        filename=str(path),
                        feature_version=(3, 8),
                    )
                except SyntaxError as exc:
                    self.fail("Python 3.8 grammar check failed: {0}".format(exc))


if __name__ == "__main__":
    unittest.main()
