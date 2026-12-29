# Customer data onboarding

## The scenario

Acme Retail, a fictional customer, is moving to your product. They send a CSV
export with their own column names, three date formats, and some broken rows.
They want to go live with the good data now, and a clear list of what to fix.

## What it does

1. Maps the customer's columns to yours, using a small config file.
2. Cleans names, emails, dates, and amounts.
3. Loads the valid rows into a SQLite database. Loading again updates rows
   instead of duplicating them.
4. Writes a report, in plain language, of every row that was held back and why.

## Run it

You need Python 3.9 or later and nothing else. On Windows, use `py` if `python`
is not found. From this folder:

```
python onboard.py data/acme_export.csv --config config/acme.json
```

It prints `Loaded 4 rows, 6 need fixing.` and writes three files to `output/`:

| File | For |
| --- | --- |
| `customers.db` | The product: the clean rows |
| `rejected_rows.csv` | The customer's data owner: the rows to fix |
| `report.md` | The go-live meeting: a one-page summary |

Row numbers count data rows, so row 1 is the first row under the header.

## Run the tests

```
python -m unittest discover tests
```

## Add another customer

Copy `config/acme.json`, then change the column names and date formats. No code
changes are needed. Formats are tried in order, so list only the ones the
customer uses: `03/02/2025` is 3 February with `%d/%m/%Y`, but 2 March with
`%m/%d/%Y`.

## Ideas for extending it

- Load into PostgreSQL instead of SQLite.
- Read the export from an S3 bucket or an API.
- Compare each new export with the last one and report what changed.
