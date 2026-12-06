# Ops Review

Ops Review checks CSV and Excel spreadsheets against editable column rules. Select All, Ready, Needs review, or Duplicates to view and export that group. The built-in sample uses synthetic work logs.

## Run locally

Use Python 3.12 or newer.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt uvicorn httpx2
.venv/bin/python -m uvicorn function_app:web --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Upload a UTF-8 CSV or Excel `.xlsx` workbook up to 512 KB and 2,000 records. Choose a worksheet for Excel files. The first row must contain unique header names. Older `.xls` files need to be saved as `.xlsx` first.

Each imported column gets an editable rule. Match its name to the spreadsheet header, choose Text, ID, Date, Email, Number, or a non-negative Whole number, then choose whether values are Required or Unique. Header matching ignores case and surrounding spaces. Add or remove rules to choose which columns are checked, up to 50 columns. Extra columns stay in the output. Text rules check presence when Required is selected. Use more specific types for format checks.

On mobile, open **Validation rules** to edit these checks in a separate panel. Edits stay in place when you close it. Desktop keeps the inline editor.

The built-in operations sample starts with four rules. Any duplicate value in a column marked Unique is flagged. A row with invalid values goes to Needs review, including its duplicate warnings.

Each CSV export includes all rows matching the selected filter and keeps the source columns. Needs review adds original row numbers and the reasons for each flag. Correct those values, then upload again. Excel dates are read as calendar dates. Formula cells must be replaced with their calculated values before review. Exported cells that could be interpreted as spreadsheet formulas receive an apostrophe. Excel import preserves cell values, while CSV exports contain plain data.

Run the checks with `.venv/bin/python -m unittest discover -s tests -v`.

## Azure setup

1. Create a Linux Azure Function App with the Python 3.12 runtime and a storage account on the approved student subscription. The Function App serves the dashboard and the review API.
2. The public demo provides synthetic sample data. For a private deployment that handles real work records, configure access for its intended users in the Function App’s **Authentication** settings.
3. To retain batch statistics, create a private Blob Storage container named `review-summaries`. Enable the Function App’s system-assigned managed identity and grant it **Storage Blob Data Contributor** on that container. Set `REPORT_BLOB_ACCOUNT_URL` to the account blob endpoint. Set `REPORT_BLOB_CONTAINER` only for a different container name.
4. For GitHub Actions, create a user-assigned managed identity with **Website Contributor** on this Function App. Add a GitHub federated credential for the repository’s `main` branch. This repository uses GitHub’s [immutable subject format](https://docs.github.com/en/actions/reference/security/oidc#immutable-subject-claims), which includes the account and repository IDs. Set the repository variables `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, and `AZURE_SUBSCRIPTION_ID` to the corresponding Azure IDs.

GitHub Actions runs tests on pull requests. When you push or merge to `main`, it runs the tests, signs in to Azure with OpenID Connect, deploys the app, and checks the live CSV API using synthetic data. Azure Functions continues to serve the site and run the Python backend.

The upload is processed in memory. Blob Storage retains the review timestamp, record count, and counts by status when enabled. It uses a batch fingerprint to make repeated uploads safe. The browser receives the detailed review and CSV exports. The app can still return a review if summary storage is unavailable.

For local Blob testing, provision the same container in Azurite and set `REPORT_BLOB_CONNECTION_STRING=UseDevelopmentStorage=true` before starting the app.

## Change notes

- Moved mobile validation rules into a button-opened panel to shorten the upload screen. Desktop keeps its existing layout.
- Replaced fixed field mapping with editable validation rules, added Excel worksheet import, and made result columns follow the file headers. IDs stay on one line on wider screens, and mobile results show each value beneath its header label.

- Added column mapping, original row numbers and reasons in the Needs review export, and automated Azure deployments from GitHub.
- Added the initial CSV review dashboard, a Python Azure Functions entry point, and optional aggregate summaries in Azure Blob Storage.
