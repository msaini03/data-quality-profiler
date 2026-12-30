# Data Quality Profiler

A schema-driven local quality check for small CSV datasets. It reports only aggregate counts by schema column; raw record values and unique keys are never included in the generated report. The demo is entirely fictional. There is no AI, network, account or database integration; no paid dependency or secret is required.

## Run

Requires Python 3.10+, standard library only.

```sh
python profile_csv.py examples/items.csv --schema examples/schema.json
python -m unittest discover -s tests -v
```

The included example has 5 records, 2 with required-field/type violations; one duplicate key group containing 2 rows (1 extra); one row excluded from key checking. These metrics overlap by design, and must not be added together as distinct bad rows.

For CI or a data intake gate, add `--strict`: exit 1 on an empty dataset, field violations, duplicate keys or excluded key records; exit 2 on invalid input/schema/usage. Without strict mode, exit 0 means the scan completed, not that the input is clean.

## Schema

```json
{
  "columns": {
    "item": {"type":"string", "required":true},
    "qty": {"type":"integer", "required":true},
    "state": {"type":"enum", "required":false, "values":["A","B"]}
  },
  "unique_key":["item"]
}
```

Supported types and meanings:

- string: any nonempty trimmed value
- integer: signed ASCII integer, up to 18 digits
- decimal: signed ASCII decimal, up to 18 whole and 8 fraction digits, no exponent or separator
- boolean: true/false, case-insensitive
- date: exact YYYY-MM-DD including valid Gregorian dates
- enum: exact case-sensitive membership of declared choices
- required: true means empty/whitespace values fail; optional empties count as missing but do not count as field violations.

Headers must exactly match schema columns, in any order, without duplicates. UTF-8/BOM accepted. Malformed records fail closed. Limits: 10 MiB CSV, 100,000 records, 16,384 characters per trimmed field, 128 columns and 64 KiB schema. A `unique_key` is an ordered list of schema columns or empty (disabled). Composite keys compare **trimmed textual values**, case-sensitive, so numeric representations `01` and `1` differ. Blank/invalid key fields exclude the row and are explicitly counted. Duplicate key rows count every member of a repeated group; extra duplicate rows count members beyond one.

## Privacy

The program makes no network calls and does not save a report itself. Only counts and schema column names are emitted; no data row values, error values, filenames, or example samples. Schema names themselves can still carry sensitive information, so use generic identifiers and review reports before sharing. Small groups/counts may reveal information; this is not a formal anonymization system. Raw keys temporarily reside in memory to compute duplicate counts. Run only authorized datasets locally, never place live data in this repository.

Not a full data-governance system: no provenance attestation, relational joins, streaming beyond stated limits, inferred constraints, repair, normalization beyond whitespace, automated decisions or compliance guarantees.

Released under MIT; see LICENSE.
