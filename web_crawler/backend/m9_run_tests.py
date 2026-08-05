import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(backend_dir))

import pytest

args = ["tests/test_m9_integration.py", "tests/test_m9_utils.py", "-v", "--tb=short"]
print(f"Running: pytest {' '.join(args)}", flush=True)
exit_code = pytest.main(args)
print(f"pytest exit code: {exit_code}", flush=True)
sys.exit(exit_code)
