# Ops Review

Ops Review checks an operations CSV for invalid dates, missing values, and duplicate record IDs. Select All, Ready, Needs review, or Duplicates to view and export that group. The built-in sample uses synthetic work logs.

## Run locally

Use Python 3.12 or newer.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt uvicorn httpx2
.venv/bin/python -m uvicorn function_app:web --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Download the sample CSV or review it directly on the page. Uploads accept UTF‑8 files up to 512 KB and 2,000 data rows. Match four fields to your file's columns in the upload panel. Exact matches for `record_id`, `occurred_on`, `team`, and `duration_minutes` are filled in automatically.

Each export includes every row matching the selected filter and keeps the original columns in order. **Needs review** also adds the original row number and the reasons it was flagged. The row number counts the header as row 1 and includes any blank rows. When fixing the export for re-upload, you can remove the added review columns. Cells that could be interpreted as spreadsheet formulas are prefixed with an apostrophe.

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

- Added column mapping, original row numbers and reasons in the Needs review export, and automated Azure deployments from GitHub.
- Added the initial CSV review dashboard, a Python Azure Functions entry point, and optional aggregate summaries in Azure Blob Storage.
