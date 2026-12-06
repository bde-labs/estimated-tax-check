import contextlib
import copy
import io
import os
import unittest
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Tuple

from estimated_tax_check.checks import file_findings, money
from estimated_tax_check.cli import main
from estimated_tax_check.model import InputError, Rate, Taxpayer, load_holidays, load_rates, load_taxpayer, read_json
from estimated_tax_check.penalty import pieces, segment_penalty, total_penalty
from estimated_tax_check.schedule import credit_and_segments, due_dates, events, exception_for, installments, jan31_date, required_annual

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = Decimal


def path(name: str) -> str:
    return os.path.join(ROOT, "samples", name)


RATES = load_rates(read_json(path("rates.json")))
HOLIDAYS = load_holidays(read_json(path("holidays.json")))


def tp(**kw: Any) -> Taxpayer:
    d: Dict[str, Any] = copy.deepcopy(read_json(path("taxpayer_clean.json")))
    for key in ("prior", "withholding", "return"):
        d[key].update(kw.pop(key, {}))
    d.update(kw)
    return load_taxpayer(d)


def annual(t: Taxpayer) -> Decimal:
    return required_annual(t)[0]


def lines(t: Taxpayer, rates: List[Rate] = RATES) -> List[str]:
    return [f.line() for f in file_findings("f", t, rates, HOLIDAYS)]


def has(found: List[str], text: str) -> bool:
    return any(text in x for x in found)


def cli(args: List[str]) -> Tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(args)
    return code, out.getvalue(), err.getvalue()


def run(name: str, rates: str = "rates.json") -> Tuple[int, str, str]:
    return cli(["--rates", path(rates), "--holidays", path("holidays.json"), path(name)])


class EstimatedTaxCheckTests(unittest.TestCase):
    def test_110_percent_rule_and_mfs_threshold(self) -> None:
        self.assertEqual(annual(tp()), D(44000))
        self.assertEqual(annual(tp(filing_status="mfs", prior={"agi": "80000"})), D(44000))
        self.assertEqual(annual(tp(filing_status="mfs", prior={"agi": "75000"})), D(40000))
        self.assertEqual(annual(tp(prior={"agi": "150000"})), D(40000))
        self.assertEqual(annual(tp(prior={"agi": "150001"})), D(44000))
        self.assertEqual(annual(tp(current_tax="30000")), D(27000))

    def test_prior_year_prong_dropped_when_short_year_or_unfiled(self) -> None:
        self.assertEqual(annual(tp(prior={"months": 6})), D(54000))
        self.assertEqual(annual(tp(prior={"filed": False})), D(54000))
        self.assertTrue(has(lines(tp(prior={"months": 6})), "prior-year prong dropped (prior year not 12 months)"))
        self.assertTrue(has(lines(tp(prior={"filed": False})), "no prior return filed"))

    def test_under_1000_uses_withholding_only(self) -> None:
        self.assertEqual(exception_for(tp(current_tax="1500", withholding={"total": "400"}, payments=[{"date": "2026-06-10", "amount": "500"}]), HOLIDAYS), "none")
        self.assertEqual(exception_for(tp(current_tax="1500", withholding={"total": "600"}), HOLIDAYS), "under_1000")
        self.assertEqual(exception_for(tp(current_tax="1500", withholding={"total": "600"}, payments=[{"date": "2026-06-10", "amount": "500"}]), HOLIDAYS), "under_1000")
        self.assertEqual(exception_for(tp(prior={"had_liability": False}), HOLIDAYS), "no_prior_liability")
        self.assertEqual(exception_for(tp(prior={"had_liability": False, "months": 11}), HOLIDAYS), "none")

    def test_jan31_rule_shifts_to_feb1_2027(self) -> None:
        self.assertEqual(jan31_date(2026, HOLIDAYS), date(2027, 2, 1))
        self.assertEqual(exception_for(tp(**{"return": {"filed": "2027-02-01"}}), HOLIDAYS), "jan31")
        self.assertEqual(exception_for(tp(**{"return": {"filed": "2027-02-02"}}), HOLIDAYS), "none")
        self.assertEqual(exception_for(tp(**{"return": {"filed": "2027-01-20", "paid_in_full": False}}), HOLIDAYS), "none")
        found = lines(tp(**{"return": {"filed": "2027-01-20"}}))
        self.assertFalse(has(found, "underpayment installment 4"))
        self.assertTrue(has(found, "penalty 301.48 over 3 segments"))

    def test_due_date_shift_jan_18_2028(self) -> None:
        self.assertEqual(due_dates(2027, HOLIDAYS)[3], date(2028, 1, 18))
        self.assertEqual(due_dates(2027, [])[3], date(2028, 1, 17))
        self.assertEqual(due_dates(2026, HOLIDAYS), [date(2026, 4, 15), date(2026, 6, 15), date(2026, 9, 15), date(2027, 1, 15)])

    def test_crediting_order_form2210_example2(self) -> None:
        t = tp(prior={"tax": "4800", "agi": "50000"}, current_tax="10000", withholding={"total": "700", "actual_dates": [{"date": "2026-04-15", "amount": "700"}]},
               payments=[{"date": "2026-06-10", "amount": "1200"}])
        dues = due_dates(2026, HOLIDAYS)
        req = installments(t, annual(t))
        self.assertEqual(req, [D(1200)] * 4)
        credits, segs = credit_and_segments(req, dues, events(t, dues), date(2027, 4, 15))
        self.assertIn((0, D(500), date(2026, 6, 10)), credits)
        self.assertIn((1, D(700), date(2026, 6, 15)), credits)
        self.assertEqual(segs[0], (1, D(500), date(2026, 4, 15), date(2026, 6, 10)))
        self.assertEqual((segs[0][3] - segs[0][2]).days, 56)
        self.assertEqual(segs[1], (2, D(500), date(2026, 6, 15), date(2027, 4, 15)))

    def test_withholding_actual_dates_election(self) -> None:
        deemed = lines(tp())
        early = lines(tp(withholding={"total": "20000", "actual_dates": [{"date": "2026-04-15", "amount": "20000"}]}))
        self.assertTrue(has(deemed, "penalty 419.84 over 4 segments"))
        self.assertTrue(has(early, "penalty 142.16 over 2 segments"))
        self.assertTrue(has(early, "penalty-and-annualization error: penalty mismatch: expected 142.16, stated 419.84"))
        with self.assertRaises(InputError):
            tp(withholding={"total": "20000", "actual_dates": [{"date": "2026-04-15", "amount": "19000"}]})

    def test_penalty_2026_rate_periods(self) -> None:
        self.assertEqual(sum((n for n, _, _ in pieces(RATES, date(2026, 6, 15), date(2026, 9, 15))), 0), 92)
        self.assertEqual([(n, str(r)) for n, r, _ in pieces(RATES, date(2026, 6, 15), date(2026, 9, 15))], [(15, "0.06"), (77, "0.07")])
        self.assertEqual([(n, str(r)) for n, r, _ in pieces(RATES, date(2026, 9, 15), date(2027, 1, 15))], [(15, "0.07"), (92, "0.07"), (15, "0.08")])
        self.assertTrue(has(lines(tp()), "penalty 419.84 over 4 segments"))
        flat = [Rate(date(2026, 1, 1), date(2027, 3, 31), D("0.07"))]
        found = lines(tp(), flat)
        self.assertTrue(has(found, "penalty 414.25 over 4 segments"))
        self.assertTrue(has(found, "penalty-and-annualization error: penalty mismatch: expected 414.25, stated 419.84"))

    def test_leap_year_divisor_366(self) -> None:
        rates = [Rate(date(2027, 1, 1), date(2028, 12, 31), D("0.08"))]
        self.assertEqual(pieces(rates, date(2027, 12, 25), date(2028, 1, 3)), [(6, D("0.08"), 2027), (3, D("0.08"), 2028)])
        self.assertEqual(money(segment_penalty(rates, (1, D(3660), date(2028, 1, 1), date(2028, 2, 1)))), "24.80")
        self.assertEqual(money(segment_penalty(rates, (1, D(3650), date(2027, 1, 1), date(2027, 2, 1)))), "24.80")
        self.assertEqual(total_penalty(rates, [(1, D(3660), date(2028, 1, 1), date(2028, 2, 1))]), D("24.80"))

    def test_schedule_ai_recapture(self) -> None:
        t = tp(annualized_tax=["20000", "36000", "64000", "60000"])
        self.assertEqual(installments(t, annual(t)), [D(4500), D(11700), D(16800), D(11000)])
        self.assertTrue(has(lines(t), "annualized installments: 4500.00, 11700.00, 16800.00, 11000.00"))
        self.assertTrue(has(lines(t), "penalty-and-annualization error: installment 1 mismatch: expected 4500.00, stated 11000.00"))

    def test_rate_table_gap_exit_2(self) -> None:
        code, out, err = run("taxpayer_clean.json", "rates_gap.json")
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: " + path("rates_gap.json") + ": rate table has a gap or overlap before 2026-07-02" + chr(10))
        short = [Rate(date(2026, 1, 1), date(2026, 12, 31), D("0.07"))]
        with self.assertRaises(InputError):
            lines(tp(), short)

    def test_float_input_exit_2(self) -> None:
        code, out, err = run("taxpayer_float.json")
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: " + path("taxpayer_float.json") + ": a float literal is not allowed; use a decimal string" + chr(10))
        self.assertEqual(cli(["--bogus"])[2], "error: expected --rates FILE --holidays FILE TAXPAYER..." + chr(10))

    def test_cli_clean_sample_exit_0(self) -> None:
        code, out, err = run("taxpayer_clean.json")
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("files: 1, errors: 0, warnings: 0" + chr(10)))

    def test_cli_bad_sample_exit_1(self) -> None:
        code, out, err = run("taxpayer_bad.json")
        self.assertEqual((code, err), (1, ""))
        self.assertTrue(out.endswith("files: 1, errors: 4, warnings: 0" + chr(10)))


if __name__ == "__main__":
    unittest.main()
