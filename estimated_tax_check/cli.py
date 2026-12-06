import sys
from typing import List

from .checks import Finding, file_findings
from .model import InputError, load_file, load_holidays, load_rates, load_taxpayer

USAGE = "error: expected --rates FILE --holidays FILE TAXPAYER..."


def main(argv: List[str]) -> int:
    if len(argv) < 5 or argv[0] != "--rates" or argv[2] != "--holidays" or any(a == "" or a.startswith("--") for a in argv[1:2] + argv[3:]):
        print(USAGE, file=sys.stderr)
        return 2
    found: List[Finding] = []
    try:
        rates = load_file(argv[1], load_rates)
        holidays = load_file(argv[3], load_holidays)
        for name in argv[4:]:
            tp = load_file(name, load_taxpayer)
            try:
                found += file_findings(name, tp, rates, holidays)
            except InputError as exc:
                raise InputError("%s: %s" % (name, exc))
    except InputError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    for f in found:
        print(f.line())
    errors = sum(1 for f in found if f.severity == "error")
    warns = sum(1 for f in found if f.severity == "warn")
    print("files: %d, errors: %d, warnings: %d" % (len(argv) - 4, errors, warns))
    return 1 if errors else 0


def main_cli() -> int:
    return main(sys.argv[1:])
