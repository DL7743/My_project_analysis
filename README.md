# Vercel deployment

The Vercel app uses the single FastAPI entrypoint `server:app`, configured in `pyproject.toml`. It serves the dashboard assets and includes the API routers from `api/`. Shared calculations live in `finance_core.py`; `app.py` re-exports their public helpers and is excluded from deployment.

## Deploy

1. Import this repository into Vercel and use the repository root as the project root.
2. Set the Python version to 3.12 if Vercel does not read `.python-version` automatically.
3. Add the environment variables below in Vercel Project Settings. Add them to every environment where the app should run.
4. Deploy. Vercel loads `server:app` and installs dependencies declared in `pyproject.toml`. `requirements.txt` mirrors the same dependencies for local pip installs.

| Variable | Required | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | For Neon load/save | Neon PostgreSQL connection string |
| `ADMIN_PASSWORD` | For database writes | Password required by the save endpoint |
| `GEMINI_API_KEY` | For AI analysis | Google Gemini API key |
| `GEMINI_MODEL` | No | Model name; defaults to `gemini-3.5-flash-lite` |

Do not commit real credentials. `.env`, `.neon`, virtual environments, and Excel workbooks are excluded from the Vercel deployment. Upload an `.xlsx`, `.xlsm`, or `.xls` workbook in the dashboard; the request limit is 4 MB.

The reader detects header rows and retains every non-empty worksheet, including sheets that are not financial statements. Period columns are recognized as annual values (`2024`), quarters (`Q1 2024`, `2024-Q1`, `1 квартал 2024`), or months (`January 2024`, `Январь 2024`, `2024-01`). Comparisons use the previous available period of the same frequency. Financial metrics are calculated when statement sheets and recognizable financial line labels are present; other sheets remain available as raw tables. Run parser and model tests with `venv/bin/python -m unittest discover -s tests -v`.

Without `DATABASE_URL`, reports can still be uploaded and analyzed, but they will not persist between page loads. AI analysis and Neon writes remain unavailable until their respective environment variables are configured. Database replacement is an explicit administrator action.