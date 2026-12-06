# estimated-tax-check

Check a made-up Form 2210 estimated-tax penalty against IRC section 6654.

[![Checks](https://github.com/bde-labs/estimated-tax-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/estimated-tax-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing
uvx --from git+https://github.com/bde-labs/estimated-tax-check estimated-tax-check --rates path/to/rates.json --holidays path/to/holidays.json path/to/taxpayer.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/estimated-tax-check
estimated-tax-check --rates path/to/rates.json --holidays path/to/holidays.json path/to/taxpayer.json

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/estimated-tax-check.git && cd estimated-tax-check
python3 -B -m estimated_tax_check --rates samples/rates.json --holidays samples/holidays.json samples/taxpayer_clean.json
```

The bundled clean sample exits 0:

```
samples/taxpayer_clean.json: required-payment info: required annual payment 44000.00 (90% of current tax 54000.00; prior-year prong at 110%)
samples/taxpayer_clean.json: exceptions info: exception: none
samples/taxpayer_clean.json: due-dates-and-crediting info: due dates: 2026-04-15, 2026-06-15, 2026-09-15, 2027-01-15
samples/taxpayer_clean.json: due-dates-and-crediting info: underpayment installment 1: 6000.00 from 2026-04-15 to 2026-06-10 (56 days)
samples/taxpayer_clean.json: due-dates-and-crediting info: underpayment installment 2: 6000.00 from 2026-06-15 to 2026-09-15 (92 days)
samples/taxpayer_clean.json: due-dates-and-crediting info: underpayment installment 3: 6000.00 from 2026-09-15 to 2027-01-15 (122 days)
samples/taxpayer_clean.json: due-dates-and-crediting info: underpayment installment 4: 6000.00 from 2027-01-15 to 2027-04-15 (90 days)
samples/taxpayer_clean.json: penalty-and-annualization info: penalty 419.84 over 4 segments
files: 1, errors: 0, warnings: 0
```

An engineering checker and teaching aid for the US estimated-tax penalty (IRC 6654, Form 2210), run on made-up taxpayers. It is not tax advice or planning, and it holds no real return, name or SSN. Standard library only, Python 3.9, offline, no floats.

    python3 -B -m estimated_tax_check --rates RATES.json --holidays HOLIDAYS.json TAXPAYER.json...
    bash check

One line per finding, `<file>: <check-id> <severity>: <message>`, then `files: N, errors: X, warnings: W`. Exit 1 on any `error`, 0 otherwise, 2 on malformed input or a rate table that does not cover the penalty period. Money and rates are decimal strings. Rates and DC holidays are declared fixtures: the 2026 values (7%, 6% in Q2, 7%, 7%) and 8% for 2027 Q1 come from IRS quarterly interest rates and Rev. Rul. 2026-25; the last period also covers Apr 1-15 of the next year (6621(b)(2)(B)).

## Checks

1. `required-payment` (6654(d)(1)): the smaller of 90% of current tax and 100% (110% when prior AGI is above $150,000, or $75,000 for a current `mfs` filer) of prior tax; the prior prong is dropped for a short prior year or no prior return. Installments are 25% each.
2. `exceptions` (6654(e), (h)): `under_1000` (current tax minus withholding only is under $1,000), `no_prior_liability`, and `jan31` (return filed and paid in full by Jan 31, moved to the next business day).
3. `due-dates-and-crediting` (6654(b)(3), (c), (g)): due dates Apr 15, Jun 15, Sep 15 and Jan 15 moved to the next business day; withholding is deemed paid 25% on each due date unless `actual_dates` is given; each payment goes to the earliest unpaid installment and an early or excess payment counts on the later installment's due date. Each underpayment is a segment (installment, amount, start, end); the end is the payment or Apr 15 of the next year.
4. `penalty-and-annualization` (6654(a), (d)(2), 6622(b)): simple interest, amount x days / 365 (366 in a leap calendar year) x rate for each rate period, rounded half-up once at the end; a stated penalty more than $0.01 away is an `error`. With `annualized_tax`, an installment is the smaller of the annualized amount (22.5, 45, 67.5 and 90 percent of annualized tax less earlier installments) and the regular amount plus the unrecaptured reduction.

Not modelled: corporations, farmers, nonresident aliens, estates and trusts, the 6654(e)(3) waivers, income tax computation, state tax.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/estimated-tax-check/issues) or start a [discussion](https://github.com/bde-labs/estimated-tax-check/discussions). Run `bash check` from the repository root to verify all tests offline.
