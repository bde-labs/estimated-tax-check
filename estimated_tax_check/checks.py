"""The four checks for one taxpayer file."""
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import List

from .model import Rate, Taxpayer
from .penalty import total_penalty
from .schedule import CENT, credit_and_segments, due_dates, events, exception_for, installments, required_annual

REQUIRED = "required-payment"
EXCEPTIONS = "exceptions"
DUES = "due-dates-and-crediting"
PENALTY = "penalty-and-annualization"


def money(d: Decimal) -> str:
    return format((d + Decimal(0)).quantize(CENT, rounding=ROUND_HALF_UP), "f")


class Finding:
    def __init__(self, name: str, check: str, severity: str, message: str) -> None:
        self.name, self.check, self.severity, self.message = name, check, severity, message

    def line(self) -> str:
        return "%s: %s %s: %s" % (self.name, self.check, self.severity, self.message)


def _differs(expected: Decimal, stated: Decimal) -> bool:
    return abs(expected - stated) > CENT


def file_findings(name: str, tp: Taxpayer, rates: List[Rate], holidays: List[date]) -> List[Finding]:
    out: List[Finding] = []

    def add(check: str, sev: str, msg: str) -> None:
        out.append(Finding(name, check, sev, msg))

    st = tp.stated
    annual, why = required_annual(tp)
    ninety = tp.current_tax * Decimal("0.9")
    add(REQUIRED, "info", "required annual payment %s (90%% of current tax %s; %s)" % (money(annual), money(ninety), why))
    if st is not None and _differs(annual, st["annual"]):
        add(REQUIRED, "error", "required_annual_payment mismatch: expected %s, stated %s" % (money(annual), money(st["annual"])))
    req = installments(tp, annual)
    if tp.annualized is None and st is not None:
        for i, (e, s) in enumerate(zip(req, st["installments"]), 1):
            if _differs(e, s):
                add(REQUIRED, "error", "installment %d mismatch: expected %s, stated %s" % (i, money(e), money(s)))

    exc = exception_for(tp, holidays)
    add(EXCEPTIONS, "info", "exception: %s" % exc)
    if st is not None and st["exception"] != exc:
        add(EXCEPTIONS, "error", "exception mismatch: expected %s, stated %s" % (exc, st["exception"]))

    dues = due_dates(tp.tax_year, holidays)
    end = date(tp.tax_year + 1, 4, 15)
    add(DUES, "info", "due dates: %s" % ", ".join(str(d) for d in dues))
    evs = events(tp, dues)
    for when, amount in evs:
        if when > end:
            add(DUES, "warn", "payment of %s on %s is after %s and is ignored" % (money(amount), when, end))
    _, segs = credit_and_segments(req, dues, evs, end)
    if exc == "jan31":
        segs = [s for s in segs if s[0] != 4]
    for n, amount, start, stop in segs:
        add(DUES, "info", "underpayment installment %d: %s from %s to %s (%d days)" % (n, money(amount), start, stop, (stop - start).days))

    if tp.annualized is not None:
        add(PENALTY, "info", "annualized installments: %s" % ", ".join(money(x) for x in req))
        if st is not None:
            for i, (e, s) in enumerate(zip(req, st["installments"]), 1):
                if _differs(e, s):
                    add(PENALTY, "error", "installment %d mismatch: expected %s, stated %s" % (i, money(e), money(s)))
    penalty = Decimal(0) if exc in ("under_1000", "no_prior_liability") else total_penalty(rates, segs)
    add(PENALTY, "info", "penalty %s over %d segments" % (money(penalty), len(segs)))
    if st is not None and _differs(penalty, st["penalty"]):
        add(PENALTY, "error", "penalty mismatch: expected %s, stated %s" % (money(penalty), money(st["penalty"])))
    return out
