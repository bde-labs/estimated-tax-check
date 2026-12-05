"""Required payment, exceptions, due dates, crediting order and underpayment segments."""
from datetime import date, timedelta
from decimal import Decimal
from typing import List, Optional, Tuple

from .model import Taxpayer

D = Decimal
CENT = D("0.01")
Event = Tuple[date, Decimal]
Credit = Tuple[int, Decimal, date]
Segment = Tuple[int, Decimal, date, date]


def next_business(d: date, holidays: List[date]) -> date:
    while d.weekday() >= 5 or d in holidays:
        d += timedelta(days=1)
    return d


def due_dates(year: int, holidays: List[date]) -> List[date]:
    return [next_business(x, holidays) for x in (date(year, 4, 15), date(year, 6, 15), date(year, 9, 15), date(year + 1, 1, 15))]


def jan31_date(year: int, holidays: List[date]) -> date:
    return next_business(date(year + 1, 1, 31), holidays)


def required_annual(tp: Taxpayer) -> Tuple[Decimal, str]:
    ninety = tp.current_tax * D("0.9")
    if tp.prior_months != 12 or not tp.prior_filed:
        return ninety, "prior-year prong dropped (%s)" % ("prior year not 12 months" if tp.prior_months != 12 else "no prior return filed")
    pct = D("1.1") if tp.prior_agi > (D(75000) if tp.filing_status == "mfs" else D(150000)) else D(1)
    return min(ninety, tp.prior_tax * pct), "prior-year prong at %d%%" % int(pct * 100)


def exception_for(tp: Taxpayer, holidays: List[date]) -> str:
    if tp.current_tax - tp.withholding_total < 1000:
        return "under_1000"
    if not tp.prior_liability and tp.prior_months == 12 and tp.prior_resident:
        return "no_prior_liability"
    if tp.return_filed is not None and tp.return_paid and tp.return_filed <= jan31_date(tp.tax_year, holidays):
        return "jan31"
    return "none"


def installments(tp: Taxpayer, annual: Decimal) -> List[Decimal]:
    regular = annual / 4
    if tp.annualized is None:
        return [regular] * 4
    out: List[Decimal] = []
    unrecaptured = D(0)
    paid = D(0)
    for tax, pct in zip(tp.annualized, ("0.225", "0.45", "0.675", "0.9")):
        cap = regular + unrecaptured
        req = min(max(D(0), tax * D(pct) - paid), cap)
        unrecaptured = cap - req
        paid += req
        out.append(req)
    return out


def events(tp: Taxpayer, dues: List[date]) -> List[Event]:
    held = tp.actual_dates if tp.actual_dates is not None else [(d, tp.withholding_total / 4) for d in dues]
    return sorted(held + tp.payments, key=lambda e: e[0])


def credit_and_segments(req: List[Decimal], dues: List[date], evs: List[Event], end: date) -> Tuple[List[Credit], List[Segment]]:
    need = list(req)
    credits: List[Credit] = []
    for when, amount in evs:
        if when > end:
            continue
        for j in range(4):
            take = min(need[j], amount)
            if take > 0:
                credits.append((j, take, max(when, dues[j])))
                need[j] -= take
                amount -= take
    segs: List[Segment] = []
    for j in range(4):
        balance, cur = req[j], dues[j]
        for _, take, eff in sorted((c for c in credits if c[0] == j), key=lambda c: c[2]):
            if eff > cur and balance > 0:
                segs.append((j + 1, balance, cur, eff))
            balance -= take
            cur = max(cur, eff)
        if balance > 0:
            segs.append((j + 1, balance, cur, end))
    return credits, segs
