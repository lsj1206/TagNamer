from pathlib import Path
import unittest


if __name__ == "__main__":
    tools = Path(__file__).resolve().parents[2] / "tools"
    suite = unittest.defaultTestLoader.discover(str(tools), pattern="test_policy.py")
    result = unittest.TextTestRunner().run(suite)
    if not result.testsRun:
        raise SystemExit("No policy tests ran")
    if result.skipped:
        raise SystemExit(f"Skipped {len(result.skipped)} policy tests")
    if not result.wasSuccessful():
        raise SystemExit(1)
