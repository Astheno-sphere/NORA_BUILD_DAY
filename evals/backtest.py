"""CI eval gate wrapper; implementation lives in nbd.backtest_gate."""

from __future__ import annotations

import sys

from nbd.backtest_gate import check_records, run_gate

__all__ = ["check_records", "run_gate"]


def main() -> int:
    result = run_gate(write=True)
    import json
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
