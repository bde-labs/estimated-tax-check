"""Simple-interest penalty by rate period (26 U.S.C. 6654(a), 6621(b)(2)(B), 6622(b))."""
import calendar
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import List, Tuple

from .model import InputError, Rate
from .schedule import CENT, Segment

Piece = Tuple[int, Decimal, int]


def pieces(rates: List[Rate], start: date, end: date) -> List[Piece]:
    """Days after start through end, split by rate period: (days, rate, calendar year)."""
    out: List[Piece] = []
    cur = start + timedelta(days=1)
    while cur <= end:
        stop = min(end, date(cur.year, 12, 31))
        if cur.month == 4 and cur.day <= 15:
            look, stop = date(cur.year, 3, 31), min(stop, date(cur.year, 4, 15))
        else:
            look = cur
        hit = [r for r in rates if r.start <= look <= r.end]
        if not hit:
            raise InputError("rate table does not cover %s" % look)
        if look == cur:
            stop = min(stop, hit[0].end)
            if cur <= date(cur.year, 3, 31):
                stop = min(stop, date(cur.year, 3, 31))
        out.append(((stop - cur).days + 1, hit[0].rate, cur.year))
        cur = stop + timedelta(days=1)
    return out


def segment_penalty(rates: List[Rate], seg: Segment) -> Decimal:
    total = Decimal(0)
    for days, rate, year in pieces(rates, seg[2], seg[3]):
        total += seg[1] * days / (366 if calendar.isleap(year) else 365) * rate
    return total


def total_penalty(rates: List[Rate], segs: List[Segment]) -> Decimal:
    return sum((segment_penalty(rates, s) for s in segs), Decimal(0)).quantize(CENT, rounding=ROUND_HALF_UP)
