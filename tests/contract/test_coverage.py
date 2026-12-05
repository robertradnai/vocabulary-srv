"""Every acceptance row of ARCHITECTURE.md has exactly one contract test, and vice versa."""
import ast
import re
from collections import Counter
from pathlib import Path

CONTRACT_DIR = Path(__file__).resolve().parent
ARCHITECTURE = CONTRACT_DIR.parents[1] / "ARCHITECTURE.md"
ROW_ID = re.compile(r"^\|\s*(SRV-[A-Z]+-[0-9]+)\s*\|")
# A contract test is named test_<row id> or test_<row id>_<suffix>, in any test file under tests/.
ROW_TEST = re.compile(r"^(test_srv_[a-z]+_[0-9]+)(?:_.*)?$")
TESTS_DIR = CONTRACT_DIR.parent


def _row_ids():
    ids = []
    for line in ARCHITECTURE.read_text(encoding="utf-8").splitlines():
        match = ROW_ID.match(line)
        if match and not match.group(1).startswith("SRV-DEV-"):
            ids.append(match.group(1))
    return ids


def _row_test_names():
    names = Counter()
    for path in sorted(TESTS_DIR.rglob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                match = ROW_TEST.match(node.name)
                if match:
                    names[match.group(1)] += 1
    return names


def test_every_row_has_exactly_one_test():
    """Each acceptance row has exactly one test named after it, and no test is named after a non-existent row."""
    row_ids = _row_ids()
    assert row_ids, "no acceptance rows found in ARCHITECTURE.md"
    expected = {row_id.lower().replace("-", "_").join(["test_", ""]) for row_id in row_ids}
    names = _row_test_names()
    missing = sorted(expected - set(names))
    duplicated = sorted(name for name, count in names.items() if count > 1)
    unknown = sorted(set(names) - expected)
    assert not missing, f"rows without a test: {missing}"
    assert not duplicated, f"rows with more than one test: {duplicated}"
    assert not unknown, f"tests named after non-existent rows: {unknown}"
