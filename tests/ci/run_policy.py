from pathlib import Path
import unittest


if __name__ == "__main__":
    tools = Path(__file__).resolve().parents[2] / "tools"
    for name in ("test_policy.py", "test_release.py"):
        suite = unittest.defaultTestLoader.discover(str(tools), pattern=name)
        result = unittest.TextTestRunner(buffer=True).run(suite)
        if not result.testsRun:
            raise SystemExit(f"No tests ran in {name}")
        if result.skipped:
            raise SystemExit(f"Skipped {len(result.skipped)} tests in {name}")
        if not result.wasSuccessful():
            raise SystemExit(1)
