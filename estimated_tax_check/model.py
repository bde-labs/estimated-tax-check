"""Load and validate the rates, holidays and taxpayer files. Every problem raises InputError (exit 2). No floats."""
import json
from datetime import date, timedelta
from decimal import Decimal, getcontext
from typing import Any, Callable, Dict, List, Optional, Tuple

getcontext().prec = 80
DIGITS = "0123456789"
STATUSES = ("single", "mfj", "mfs", "hoh")
EXCEPTIONS = ("under_1000", "no_prior_liability", "jan31")


class InputError(Exception):
    pass


class Rate:
    def __init__(self, start: date, end: date, rate: Decimal) -> None:
        self.start, self.end, self.rate = start, end, rate


class Taxpayer:
    def __init__(self, v: Dict[str, Any]) -> None:
        self.__dict__.update(v)


def _obj(v: Any, keys: Tuple[str, ...], where: str) -> Dict[str, Any]:
    if not isinstance(v, dict) or sorted(v) != sorted(keys):
        raise InputError("%s must be an object with exactly the keys %s" % (where, ", ".join(keys)))
    return v


def _dec(v: Any, where: str) -> Decimal:
    if not isinstance(v, str) or not 0 < len(v) <= 24 or v.count(".") > 1 or v[0] == "." or v[-1] == "." or any(c not in DIGITS + "." for c in v):
        raise InputError("%s must be an unsigned decimal string" % where)
    return Decimal(v)


def _int(v: Any, where: str, low: int, high: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not low <= v <= high:
        raise InputError("%s must be an integer from %d to %d" % (where, low, high))
    return v


def _bool(v: Any, where: str) -> bool:
    if not isinstance(v, bool):
        raise InputError("%s must be true or false" % where)
    return v


def _date(v: Any, where: str) -> date:
    if not isinstance(v, str) or len(v) != 10 or v[4] != "-" or v[7] != "-" or any(c not in DIGITS for c in v[:4] + v[5:7] + v[8:]):
        raise InputError("%s must be a date like 2026-04-15" % where)
    try:
        return date(int(v[:4]), int(v[5:7]), int(v[8:]))
    except ValueError:
        raise InputError("%s must be a real date" % where)


def _list(v: Any, where: str, high: int, item: Callable[[Any, str], Any], low: int = 0) -> List[Any]:
    if not isinstance(v, list) or not low <= len(v) <= high:
        raise InputError("%s must be a list of %d to %d items" % (where, low, high))
    return [item(x, where) for x in v]


def _dated(x: Any, w: str) -> Tuple[date, Decimal]:
    o = _obj(x, ("date", "amount"), w)
    return _date(o["date"], w), _dec(o["amount"], w)


def load_rates(data: Any) -> List[Rate]:
    def one(x: Any, w: str) -> Rate:
        o = _obj(x, ("from", "to", "rate"), w)
        r = Rate(_date(o["from"], w), _date(o["to"], w), _dec(o["rate"], w))
        if r.end < r.start or not 0 < r.rate <= 1:
            raise InputError("%s must have from <= to and a rate above 0 and at most 1" % w)
        return r
    rates = _list(data, "rates", 100, one, 1)
    for a, b in zip(rates, rates[1:]):
        if b.start != a.end + timedelta(days=1):
            raise InputError("rate table has a gap or overlap before %s" % b.start)
    return rates


def load_holidays(data: Any) -> List[date]:
    return _list(data, "holidays", 400, _date)


def load_taxpayer(data: Any) -> Taxpayer:
    keys = ("tax_year", "filing_status", "prior", "current_tax", "withholding", "payments", "return", "annualized_tax", "stated")
    d = dict(_obj(data, keys, "taxpayer"))
    d["tax_year"] = _int(d["tax_year"], "tax_year", 2000, 2100)
    if d["filing_status"] not in STATUSES:
        raise InputError("filing_status must be one of %s" % ", ".join(STATUSES))
    p = _obj(d["prior"], ("months", "filed", "tax", "agi", "had_liability", "us_resident_all_year"), "prior")
    d.update(prior_months=_int(p["months"], "prior.months", 0, 12), prior_filed=_bool(p["filed"], "prior.filed"), prior_tax=_dec(p["tax"], "prior.tax"),
             prior_agi=_dec(p["agi"], "prior.agi"), prior_liability=_bool(p["had_liability"], "prior.had_liability"),
             prior_resident=_bool(p["us_resident_all_year"], "prior.us_resident_all_year"))
    d["current_tax"] = _dec(d["current_tax"], "current_tax")
    w = _obj(d["withholding"], ("total", "actual_dates"), "withholding")
    d["withholding_total"] = _dec(w["total"], "withholding.total")
    d["actual_dates"] = None if w["actual_dates"] is None else _list(w["actual_dates"], "withholding.actual_dates", 50, _dated)
    if d["actual_dates"] is not None and sum((a for _, a in d["actual_dates"]), Decimal(0)) != d["withholding_total"]:
        raise InputError("withholding.actual_dates must add up to withholding.total")
    d["payments"] = _list(d["payments"], "payments", 100, _dated)
    r = _obj(d["return"], ("filed", "paid_in_full"), "return")
    d["return_filed"] = None if r["filed"] is None else _date(r["filed"], "return.filed")
    d["return_paid"] = _bool(r["paid_in_full"], "return.paid_in_full")
    d["annualized"] = None if d["annualized_tax"] is None else _list(d["annualized_tax"], "annualized_tax", 4, lambda x, y: _dec(x, y), 4)
    st = d["stated"]
    if st is not None:
        s = _obj(st, ("required_annual_payment", "installments", "penalty", "exception"), "stated")
        if s["exception"] is not None and s["exception"] not in EXCEPTIONS:
            raise InputError("stated.exception must be null or one of %s" % ", ".join(EXCEPTIONS))
        d["stated"] = {"annual": _dec(s["required_annual_payment"], "stated.required_annual_payment"),
                       "installments": _list(s["installments"], "stated.installments", 4, lambda x, y: _dec(x, y), 4),
                       "penalty": _dec(s["penalty"], "stated.penalty"), "exception": s["exception"] or "none"}
    return Taxpayer(d)


def _no_float(text: str) -> Any:
    raise InputError("a float literal is not allowed; use a decimal string")


def read_json(path: str) -> Any:
    try:
        with open(path, "rb") as fh:
            raw = fh.read(1000001)
    except OSError:
        raise InputError("cannot read file")
    if len(raw) > 1000000:
        raise InputError("larger than 1000000 bytes")
    try:
        return json.loads(raw.decode("utf-8"), parse_float=_no_float, parse_constant=_no_float)
    except UnicodeDecodeError:
        raise InputError("not valid UTF-8")
    except (ValueError, RecursionError):
        raise InputError("invalid JSON")


def load_file(path: str, loader: Callable[[Any], Any]) -> Any:
    try:
        return loader(read_json(path))
    except InputError as exc:
        raise InputError("%s: %s" % (path, exc))
