"""
Standalone 30-Scenario AI Shopping Agent Evaluation Runner (Day 7).

Usage:
    python evals/run_30_scenarios.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Keep automated evaluation runs in offline log mode so fake test emails never hit SMTP
os.environ["EMAIL_MODE"] = "log"

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tests.test_day7_security_and_30_evals import run_eval_scenario


def main() -> None:
    print("=" * 74)
    print("MYNTRA AI SHOPPING AGENT — 30-SCENARIO EVALUATION SCORECARD")
    print("=" * 74)

    passed_count = 0
    for sid in range(1, 31):
        passed, detail = run_eval_scenario(sid)
        status = "PASS" if passed else "FAIL"
        if passed:
            passed_count += 1
        print(f"[{status}] Scenario {sid:02d}/30: {detail}")

    print("=" * 74)
    print(f"FINAL SCORE: {passed_count}/30 PASSED ({(passed_count / 30) * 100:.1f}%)")
    print("=" * 74)
    if passed_count != 30:
        sys.exit(1)


if __name__ == "__main__":
    main()
