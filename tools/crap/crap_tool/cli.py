"""Command line for the CRAP collector.

Exit codes: 0 = valid measurement and every function is below 30;
1 = invalid or incomplete measurement (nothing may be concluded);
2 = valid measurement, but at least one function scores 30 or more.
"""

import argparse
import sys
from pathlib import Path
from typing import Any

from .collect import collect, regenerate
from .errors import MeasurementError
from .profile import load_profile
from .scoring import THRESHOLD

EXIT_OK = 0
EXIT_INVALID = 1
EXIT_GATE_FAILED = 2
DEFAULT_PROFILE = "tools/crap/profile.toml"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="crap_tool", description=__doc__)
    parser.add_argument("--root", default=".", help="project root (default: current directory)")
    parser.add_argument("--profile", help=f"profile file (default: <root>/{DEFAULT_PROFILE})")
    commands = parser.add_subparsers(dest="command", required=True)
    collect_cmd = commands.add_parser("collect", help="run tests under coverage and score")
    collect_cmd.add_argument("--output", help="new run directory inside coverage/")
    report_cmd = commands.add_parser("report", help="regenerate reports for an existing run")
    report_cmd.add_argument("--run", required=True, help="existing run directory")
    for command in (collect_cmd, report_cmd):
        command.add_argument("--baseline", help="not supported by this project's policy")
    return parser


def _summary(root: Path, run_dir: Path, report: dict[str, Any]) -> str:
    lines = []
    for function in report["functions"]:
        verdict = "ok  " if function["passes"] else "FAIL"
        lines.append(
            f"{verdict} crap={function['crap']!r} complexity={function['complexity']} "
            f"covered={function['covered']}/{function['total']} ({function['coverage_basis']}) "
            f"{function['id']}"
        )
    rollup = report["rollup"]
    tests = report["tests"]
    lines += [
        f"crap: profile {report['profile']['name']}; {tests['passed']} tests passed, "
        f"{tests['skipped']} skipped",
        f"crap: {rollup['function_count']} functions scored, {rollup['failing_count']} at or "
        f"above {THRESHOLD}; highest {rollup['max_crap']!r} ({rollup['max_crap_id']})",
        f"crap: run directory {run_dir.relative_to(root)}",
        "crap: outcome: "
        + ("pass" if report["outcome"] == "pass" else f"GATE FAILED (need < {THRESHOLD})"),
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.baseline:
            raise MeasurementError(
                "BASELINE is not supported: this project gates every function strictly "
                f"below {THRESHOLD} and uses no baseline ratchet"
            )
        root = Path(args.root).resolve()
        profile = load_profile(Path(args.profile) if args.profile else root / DEFAULT_PROFILE)
        if args.command == "collect":
            run_dir, report = collect(root, profile, args.output)
        else:
            run_dir, report = regenerate(root, profile, args.run)
    except MeasurementError as exc:
        print(f"crap: INVALID measurement: {exc}", file=sys.stderr)
        return EXIT_INVALID
    print(_summary(root, run_dir, report))
    return EXIT_OK if report["outcome"] == "pass" else EXIT_GATE_FAILED
