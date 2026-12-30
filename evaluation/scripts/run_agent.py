"""Run the versioned Phase 6 offline suite. No credentials or running API required."""

from __future__ import annotations

import argparse
import asyncio
import json
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "apps/api"), str(ROOT / "evaluation")]

from agent_eval.dataset import fingerprint, load_dataset  # noqa: E402
from agent_eval.metrics import score, summarize  # noqa: E402
from agent_eval.report import compare, write_report  # noqa: E402
from agent_eval.runner import SuiteRunner  # noqa: E402


async def evaluate(k):
    suite = load_dataset()
    runner = SuiteRunner()
    await runner.prepare(suite)
    rows = []
    for case in suite.cases:
        steps = suite.plans[case.plan]
        try:
            async with asyncio.timeout(8):
                trace = await runner.execute(case)
            row = score(case, steps, trace, runner, k)
        except Exception as exc:
            # Count errors as failures and still deliver the other case results.
            error = f"{type(exc).__name__}: {exc}"
            print(case.id, error, file=sys.stderr)
            trace = dict(
                plans=[],
                tools=[],
                reads=[],
                ranks={},
                recovery=None,
                ms=None,
                status="error",
                terminal={},
                error=error,
            )
            row = score(case, steps, trace, runner, k)
        rows.append(row)
    return dict(
        schema=1,
        dataset=fingerprint(suite),
        profile="memory/hash-1024/offline-v1",
        generated=datetime.now(UTC).isoformat(timespec="seconds"),
        python=platform.python_version(),
        k=k,
        metrics=summarize(rows),
        cases=rows,
    )


def result_code(report, *, strict=False, check=False):
    failures = any(not row["passed"] for row in report["cases"])
    regressions = report.get("comparison", {}).get("regressions", [])
    return int(
        any(r["error"] for r in report["cases"])
        or bool(strict and failures)
        or bool(check and regressions)
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--k",
        type=int,
        default=5,
        choices=range(1, 13),
        help="Scoring cutoff, does not change retrieval",
    )
    parser.add_argument("--output-dir", type=Path, default=ROOT / ".tmp/agent-evaluation")
    parser.add_argument(
        "--baseline", type=Path, help="Compare a report with identical labels and K"
    )
    parser.add_argument(
        "--check", action="store_true", help="Fail on regressions relative to --baseline"
    )
    parser.add_argument(
        "--strict", action="store_true", help="Require all individual checks to pass"
    )
    args = parser.parse_args()
    if args.check and not args.baseline:
        parser.error("--check requires --baseline")
    if args.baseline and args.baseline.resolve() == (args.output_dir / "report.json").resolve():
        parser.error("Choose a different --output-dir to preserve the baseline")
    report = asyncio.run(evaluate(args.k))
    if args.baseline:
        try:
            report["comparison"] = compare(report, json.loads(args.baseline.read_bytes()))
        except (ValueError, KeyError, OSError, TypeError) as exc:
            parser.error(str(exc))
    write_report(report, args.output_dir)
    for key, metric in report["metrics"].items():
        print(f"{key:18} {metric['value']}  (N={metric['d']})")
    failures = [r["id"] for r in report["cases"] if not r["passed"]]
    regressions = report.get("comparison", {}).get("regressions", [])
    print("Failed cases:", ", ".join(failures) or "none")
    if args.baseline:
        print("Regressions:", ", ".join(regressions) or "none")
    print("Report:", (args.output_dir / "index.html").resolve())
    return result_code(report, strict=args.strict, check=args.check)


if __name__ == "__main__":
    sys.exit(main())
