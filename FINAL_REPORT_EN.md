# DataNarrator — Final Release Report (English)

- **Release branch:** `final-release` (created from `release-2026-12-02` at commit `cc5ca8b`)
- **Original branch:** `release-2026-12-02` is unchanged.
- **Date:** 2026-12-02
- **Arabic version:** `FINAL_REPORT_AR.md` (same content and detail)

> Note about the branch name: the task asked for `team/release-2026-12-02`. That branch does not exist on GitHub. The branch `release-2026-12-02` points exactly to the requested commit `cc5ca8b`, so it was used as the source.

---

## 1. Executive summary and final system status

DataNarrator was reviewed, fixed and tested end-to-end. Six confirmed problems were fixed with small, targeted changes. No feature was redesigned, no business rule was changed, and no database data was deleted.

The most important fixes:

1. **Data Cleaning Studio (`total_spend` problem).** Columns whose values still contain a currency (for example `SAR 120.50`) were defaulting to **Mean**, which the server always rejected. The studio now never defaults to Mean for these columns, hides Mean when the values cannot be converted safely, explains why, and blocks the Apply button with a clear message until the user's choice is valid.
2. **Unapproved Median button removed** from the Missing Values options.
3. **The backend could not be installed or started from a fresh setup.** `requirements.txt` had been emptied, and a newer SQLAlchemy version broke PostgreSQL connections. Both are fixed.
4. **The backend crashed on start-up when `GEMINI_API_KEY` was missing.** It now starts normally and uses the existing local fallback results.

**Final status:**
- All 179 backend tests pass, plus the 18 frontend tests.
- TypeScript has 0 errors, and the production build succeeds.
- The full browser journey was tested on real PostgreSQL in light and dark mode: Sign up → Upload → Inspect → Clean → Analysis → Storyboard → PDF/PNG → Save → Reopen → Rename → Delete → Logout.

**Main limitation:** live Gemini output was **not** tested because no API key was available in the test environment. Every AI path was tested with the local fallback only. See sections 8 and 9.

---

## 2. Identified issues (severity, evidence, root cause, affected features)

Severity scale (from `FINAL_RELEASE.md`): Critical, Major, Minor, Necessary Improvement, Optional Improvement, Future Enhancement.

| # | Issue | Severity | Evidence | Root cause | Affected feature |
|---|---|---|---|---|---|
| 1 | `total_spend` was flagged as containing currency, but Apply Cleaning rejected the default **Mean**. For mixed currencies no correction was offered at all. | **Major** (essential cleaning flow fails) | Reproduced through the real API: uploading `SAR 120.50, SAR 80.25, , SAR 45.10` and sending Mean returned HTTP 400 *"still contains currency or units. Choose Leave Missing…"*. The same happened for mixed currencies (`$120.50, SAR 80.25, €45.10`) and for labelled + plain numbers. | The frontend always used Mean as the default for numeric columns (`getDefaultFillForType`). It did not know which columns the backend blocks (`analysis_blocked_columns`) or can convert safely (`safe_currency_columns`). For safe columns the conversion was offered but not selected, so Mean was sent alone. | Data Cleaning Studio, Missing Values tab |
| 2 | The server error said *"Choose Leave Missing"*, but there is no "Leave Missing" button for numeric columns (the visible options are `NaN`, `null`, `None`). | Minor | Same reproduction as #1. | The old message text. | Cleaning error messages |
| 3 | An unexpected **median** button appeared in the numeric Missing Values options. | Minor (unapproved UI regression) | `git log`: the median preset first appears in commit `f4c6e20`. Earlier commits (`f120415`, `325f146`) did not have it. | Added without approval. | Missing Values tab |
| 4 | `backend/requirements.txt` contained only `xlrd`, so `pip install -r requirements.txt` installed almost nothing. | **Major** | `git log -- backend/requirements.txt`: emptied in commit `6b0fed2`; only `xlrd` was added later in `325f146`. | The file was accidentally cleared. | Backend installation |
| 5 | A fresh install pulled **SQLAlchemy 2.1**, which crashed start-up with `ModuleNotFoundError: No module named 'psycopg'`. | **Major** | Seen when starting `app.py` against PostgreSQL with a normal `postgresql://` URL. | SQLAlchemy 2.1 changed the default PostgreSQL driver to psycopg 3. The project uses `psycopg2-binary`. | Backend start-up / database |
| 6 | The backend (and 9 test files) crashed at import time when `GEMINI_API_KEY` was not set. | **Major** | `pytest` stopped with `ValueError: No API key was provided`; `app.py` could not start. | `ai_service.py` created `genai.Client(...)` at import time, and the current google-genai library raises an error without a key. | Whole backend; every AI feature with a fallback |
| 7 | `GET /dataset/<id>/ai-recommend-columns` returned an unhandled 500 when Gemini failed. | Minor | Code review; `AGENTS.md` §8.5 forbids unhandled 500s. The frontend calls it in the background and ignores failures. | No `try/except` around the Gemini call. | Background AI column suggestion |

**Observations that were reviewed but are not defects (no code change):**

- **20% missing-value threshold.** The backend (`calculate_missing_percentage`) flags a column only when its missing share is **greater than** 20%. The frontend (`getMissingStats`) uses the same rule. Exactly 20% is **not** flagged; this was checked in tests and in the browser. No document defines a different meaning, so the rule was kept.
- **NaN → `leave_missing`.** Verified: choosing `NaN`, `null` or `None` sends `leave_missing`, and the cells stay missing (API test and browser test).
- **Fallback labelling.** Fallback text is clearly labelled, never presented as Gemini output: *"Statistical Fallback"* on the Storyboard and *"Rule-based recommendation"* in Step 3.
- **Documentation conflict.** `AGENTS.md` §3.1 lists `?` and `missing` as missing-value tokens. The code and the newer `FINAL_RELEASE.md` list do **not** include them. The code was kept as is, and the conflict is reported here for the team to decide.

---

## 3. Implemented fixes

### Fix 1 — Currency/units columns in the Cleaning Studio (issues 1 and 2)

**Files and functions**
- `frontend/lib/backend-mappers.ts` → `buildValidationReportFromBackend`: each missing-value item now carries two flags taken directly from the backend report:
  - `hasCurrencyOrUnits`: the column is in `analysis_blocked_columns`.
  - `canConvertCurrency`: the column is in `safe_currency_columns`.
- `frontend/components/data-validation-modal.tsx`: three new small functions, each with one job:
  - `getDefaultFillForColumn(item)` returns `NaN` as the default for a numeric column that still has currency/units. Otherwise it returns the old default.
  - `getPresetsForColumn(item)` hides the `mean` button when the backend says the values cannot be converted safely.
  - `findCleaningSelectionProblems(...)` lists choices the server would reject:
    - Mean chosen without the "Clean Currency & Separators" conversion.
    - A custom value for a numeric column that is not a plain number.
  - The component shows a short explanation under the column, and the list of problems above the buttons. **Apply Cleaning & Continue** stays disabled until the problems are fixed.
- `backend/services/dataset_service.py` → `apply_missing_value_strategies`: the error message now names visible options: *"…so mean cannot be calculated. Select Clean Currency & Separators in Wrong Format Errors if it is offered, or choose NaN to keep these cells missing."*

**How it works (simple terms)**
The backend already decided which columns are unsafe to average: it is the existing safety guard, and it was kept unchanged. The frontend now simply reads that decision. Then:
- If the currency can be removed safely (one currency, every value labelled), Mean stays available. The user must also tick the offered conversion.
- If it cannot be removed safely (mixed currencies, units, or labelled and plain numbers mixed), Mean is hidden and the user sees why.

The user's choice is never changed silently: the app only explains and blocks invalid combinations. No new cleaning strategy or currency-conversion rule was added.

**Before / after**

| Case | Before | After |
|---|---|---|
| `SAR 120.50, SAR 80.25, (empty)…` | Default Mean → server error 400 | Default NaN. If the user chooses mean, Apply is blocked with a clear message until "Clean Currency & Separators" is selected. Then the result is correct: the mean of 120.5, 80.25, 45.1 and 60 is **76.46**. |
| `$120.50, SAR 80.25, €45.10…` | Default Mean → 400, no option offered | Mean hidden, an explanation is shown, NaN is the default, and Apply works |
| Error text | "Choose Leave Missing" (invisible option) | Names `NaN` and `Clean Currency & Separators` |

### Fix 2 — Remove the Median button (issue 3)
- `frontend/components/data-validation-modal.tsx` → `PRESETS_BY_TYPE.numeric`: the `median` entry was removed. This matches the last approved committed UI (`325f146`).
- The backend still accepts `median` (`apply_missing_value_strategies`), so the API stays compatible and the existing median tests still pass.

### Fix 3 — Restore `requirements.txt` (issue 4)
- `backend/requirements.txt` was restored from the last complete version (commit `fc40401`), keeping the `xlrd` line added later.
- `pillow` was added because `services/export_service.py` imports it directly. Before, it only arrived as a hidden dependency of matplotlib.
- Verified: a brand-new virtual environment installs successfully from this file.

### Fix 4 — Pin SQLAlchemy to 2.0 (issue 5)
- `backend/requirements.txt`: added `sqlalchemy>=2.0,<2.1`, with a comment explaining why.
- **Why this option:** it is the smallest change. It keeps the existing `psycopg2-binary` driver and the existing `DATABASE_URL` format (no change to the student's Supabase URL).
- **Alternatives not chosen:** switching to psycopg 3 adds a new dependency; requiring a `postgresql+psycopg2://` URL changes the deployment settings.

### Fix 5 — Start without a Gemini key (issue 6)
- `backend/services/ai_service.py`:
  - The Gemini client is created only when `GEMINI_API_KEY` exists; otherwise `client = None`.
  - A new small function, `get_gemini_client()`, returns the client or raises a clear `RuntimeError("Gemini is not configured (GEMINI_API_KEY is missing).")`.
  - The 4 places that called `client.models.generate_content` now call `get_gemini_client().models.generate_content`.
- Every one of those callers already catches errors and uses its local fallback, so no other code changed.
- **Before:** the server and the tests could not start without a key. **After:** the server starts, prints one clear message, and uses the fallback results (labelled as fallback in the UI).

### Fix 6 — Graceful error for AI column recommendation (issue 7)
- `backend/routes/dataset_routes.py` → `recommend_dataset_columns`: a `try/except` now returns HTTP 503 with *"AI column recommendation is unavailable right now. Please select columns manually."* instead of an unhandled 500.

### New regression tests
`backend/tests/test_final_release_regressions.py` — 9 tests, isolated: in-memory SQLite and a temporary folder.
- **Currency handling:**
  - Uniform currency: conversion + Mean, checking the exact saved values `[120.5, 80.25, 76.46, 45.1, 60.0]`.
  - Mean without conversion: rejected, the message names visible options, and the file is unchanged.
  - Mixed currencies: no conversion offered, NaN keeps the cells missing, and the original text is preserved.
  - Forced conversion of mixed values: rejected.
- **Inspection reports:** a clean dataset, a dataset with one error type, and a dataset with all three error types.
- **Missing values:** all 10 tokens from `FINAL_RELEASE.md`, case-insensitive; the 20% boundary (exactly 20% is not flagged).
- **Start-up:** `ai_service` imports and falls back without a key (checked in a separate process).
- **Packages:** `requirements.txt` lists every third-party package that the code imports.

---

## 4. Necessary improvements implemented and their benefits

| Improvement | Verified benefit |
|---|---|
| Apply button blocked, with a message, for invalid Mean + currency choices | The user can no longer reach a server error for this case. Before, a failed Apply closed the studio and lost the user's missing-value choices. Verified in the browser. |
| Backend starts without a Gemini key | The project can be demonstrated and tested offline. All 179 tests run with no key. |
| Restored and pinned requirements | A fresh `pip install -r requirements.txt` followed by `python app.py` now works on PostgreSQL (verified). |

No performance changes were needed (see section 7).

---

## 5. Optional improvements and future enhancements (NOT implemented)

| Item | Type | Priority | Expected benefit | Worth doing? | Reason for deferral |
|---|---|---|---|---|---|
| Keep the Cleaning Studio open, with the user's choices kept, when the server returns any error | Optional | Medium | Fewer lost selections on rare server errors | Yes, after submission | The main case (currency + Mean) is now prevented before submission. Changing the modal's state flow is a larger UI change. |
| Set an explicit JWT lifetime (`JWT_ACCESS_TOKEN_EXPIRES`) | Optional (business decision) | Medium | The current default is **15 minutes**, so "Remember Me" keeps the user signed in only within those 15 minutes | Needs the team's decision | It changes a security/business rule and needs approval. The current behaviour matches "persistent storage within token lifetime". |
| Turn off `ignoreBuildErrors` in `next.config.mjs` | Optional | Low | The build itself would fail on type errors | Yes | `npx tsc --noEmit` already reports 0 errors and is the documented check. Changing the build could break deployment on the deadline. |
| Run Flask without `debug=True` for any public deployment | Optional (security) | Medium for deployment, low for local demo | Hides the debugger | Yes, if deployed publicly | The project is run locally for the defence; changing it is not needed for submission. |
| Remove dead code (`handleApplyAllFills` in `data-validation-modal.tsx`) and the unused `from click import prompt` in `ai_service.py` | Optional | Low | Cleaner code | Small benefit | Cosmetic; the rules say not to refactor working code. |
| Treat `?` and `missing` as missing values (as `AGENTS.md` §3.1 says) | Business-rule question | Low | Matches the documentation | Team decision | `FINAL_RELEASE.md` and the code do not include them. Changing detection rules needs approval. |
| Rename "Use AI Recommendation" / "Reset to AI" when the fallback is active | Minor wording | Low | Clearer wording without a key | Small | The recommendation card already says "Rule-based recommendation". |
| Frontend unit tests for the new studio helper functions | Future | Low | Faster regression checks | Yes | The helpers live in a React `.tsx` file that Node's test runner cannot load directly. They were verified in a real browser instead. |

---

## 6. Testing results

### 6.1 Automated tests

| Check | Command | Expected | Actual | Status | Type |
|---|---|---|---|---|---|
| Backend tests (original suite) | `cd backend && python -m pytest tests -q` | All pass | 170 passed at baseline, with a dummy key only, because without a key collection crashed | Pass (baseline) | Isolated unit + API |
| Backend tests (final, **no** Gemini key) | same | All pass | **179 passed**, 112 subtests passed, 0 failed | **Pass** | Isolated unit + API (SQLite in memory) |
| New regression tests | `python -m pytest tests/test_final_release_regressions.py` | 9 pass | 9 passed | **Pass** | Isolated API |
| Frontend unit tests | `cd frontend && node --test tests/*.cjs` | All pass | **18 passed**, 0 failed | **Pass** | Isolated |
| TypeScript | `npx tsc --noEmit --incremental false` | 0 errors | 0 errors | **Pass** | Static |
| Python syntax | `python -m compileall -q app.py database models routes services tests …` | No errors | No errors | **Pass** | Static |
| Production build | `npx next build` | Success | Success (all 10 routes built) | **Pass** | Build |
| Fresh install | new virtualenv + `pip install -r requirements.txt` | Installs | Installs | **Pass** | Install |

Note: `node --test tests/` (with a folder name) fails in Node 22; use `node --test tests/*.cjs`.

The historical claim of "161 backend tests and 18 frontend tests" was not reused. The numbers above were counted in this session.

### 6.2 Browser end-to-end tests

**Setup:** Playwright + Chromium, the Next.js production build (`next start`), and Flask on a local isolated **PostgreSQL 16** database. There was no Gemini key, new test accounts (`e2e…@example.test`) and synthetic data only.

| Step | Expected | Actual | Status |
|---|---|---|---|
| Sign up | Account created, signed in | 201, redirected to home | Pass |
| Duplicate email | Clear message | "already registered" shown | Pass |
| Wrong password | Clear message | "Invalid login or password" shown | Pass |
| Log in **with** Remember Me | Token in `localStorage` | Yes; still signed in after closing and reopening the browser | Pass |
| Log in **without** Remember Me | Token only in `sessionStorage` | Yes; a new browser is sent to sign-in | Pass |
| Upload 62-row CSV | Report: 2 missing columns (5 cells), 2 format columns (60 rows), 2 duplicates | Exactly these counts | Pass |
| Cleaning Studio — Missing Values | No median; `total_spend` default NaN plus explanation | As expected | Pass |
| Mean without conversion | Apply disabled with a clear message | Disabled; message names the visible options | Pass |
| Select "Clean Currency & Separators" then Apply | Success; values correct | 62→60 rows (duplicates removed first). Missing `total_spend` = **381.99** = the mean of the 57 observed values (checked independently with pandas). Missing `region` = "East" (the mode). | Pass |
| Mixed-currency file | Mean hidden, explanation shown, Apply works with NaN | As expected | Pass |
| Post-clean summary agrees with the saved file | 0 missing, 1 format issue (`abc`), 0 duplicates | Same | Pass |
| Step 2 Quick Examples | 1–3 valid, distinct goals | 3 distinct goals (local fallback) | Pass |
| Step 3 | Compatible first, fallback labelled | "Comparison" recommended, labelled "Rule-based recommendation"; incompatible types below | Pass |
| Storyboard (1 result) | Values equal pandas results | East 430.28, West 418.15, North 340.52, South 301.27; gap 129.01 (42.8%) — all match | Pass |
| Storyboard (3 results) | Trend, comparison and share figures correct | Weekly change −477.31 (−43.4%), peak 1,697.11 (2026-02-02), lowest 231.82 (2026-07-13), shares East 37.55 / West 29.19 / South 18.4 / North 14.86 % — all match pandas | Pass |
| Chart switching | Same values after switching | Lollipop and back to Vertical show the same values | Pass |
| PDF / PNG export (new Storyboard) | Files download with correct content | PDF (1 page; 3 pages for 3 results) and PNG; values, categories and colours match; no clipping seen | Pass |
| Save Project twice | Same project ID updated | Two `PUT` requests to the same ID, one project listed | Pass |
| Reopen saved project | No analysis/Gemini requests | Only `GET /api/projects/<id>`; all values restored | Pass |
| PDF / PNG export (saved Storyboard) | Works | Works (same file sizes as the new Storyboard) | Pass |
| Rename | Name updated | `PATCH` 200, new name shown | Pass |
| Delete (cancel, then confirm) | Cancel keeps it, confirm removes it | As expected (`DELETE` 204) | Pass |
| Logout | Both storages cleared; protected page redirects | Token removed; `/projects` → `/signin?redirect=/projects` | Pass |
| Dark mode | Readable | Cleaning Studio and Storyboard checked with screenshots | Pass |

### 6.3 Regression coverage (from `FINAL_RELEASE.md`)

| Area | Covered by | Status |
|---|---|---|
| Missing tokens (10 listed, case-insensitive) | New test | Pass |
| Numeric / categorical / Boolean / date / identifier classification, leading zeros, phone numbers | Existing `test_numeric_cleaning.py`, `test_identifier_format.py` | Pass |
| Boolean true/false, yes/no, 0/1 | Existing tests | Pass |
| Inconsistent dates, invalid numbers, date ambiguity | Existing tests | Pass |
| Custom values and integer/decimal choices | Existing tests + new frontend check (browser) | Pass |
| One error type / all three / clean dataset | New test + browser | Pass |
| Cleaning order (duplicates removed before imputation) | Existing test + browser (381.99 check) | Pass |
| Statistics for the 5 analysis types against known answers | Existing `test_statistical_accuracy.py`, `test_distribution_charts.py`, `test_relationship_charts.py` | Pass (unit level); only comparative, trend and share were also checked in the browser |
| Auth expiry and ownership checks | Existing `test_auth_and_projects.py` (expired token → 401; another user → 404) | Pass |

---

## 7. Performance measurements

Measured in the browser, from the user's click until the next screen is ready. Local machine, no Gemini key (fallback text).

| Step | Small (62 rows) | Large (12,040 rows) |
|---|---|---|
| Upload → quality report shown | 0.12 s | 0.82 s |
| Apply Changes (cleaning + revalidation) | 0.10 s | 1.37 s |
| Step 1 → Step 2 | 0.08 s | 0.04 s |
| Step 2 → Step 3 | 0.06 s | 0.22 s |
| Generate Storyboard (with insights) | 0.09 s | 1.34 s |
| Chart switch | 0.11 s | 0.05 s |
| Reopen saved project | 0.13 s | 0.13 s |

- **Before/after comparison:** not available. No code affecting performance was changed, and the earlier numbers in `AGENTS.md` were measured on different datasets and machines, so they are not comparable.
- **With live Gemini:** not measured (no key). The Storyboard and Quick Examples will take longer with real Gemini requests. `AGENTS.md` mentions about 5–6 seconds for Quick Examples.

---

## 8. Remaining issues, limitations and risks

1. **Live Gemini not verified.** No API key was available. Not tested:
   - AI-generated narratives and recommendations;
   - quota (429) handling with real responses;
   - the configured model name `gemini-3.6-flash`.

   Only the fallback paths were tested.
2. **Production database and existing accounts not verified.** Tests used a new local PostgreSQL database and new test accounts. The student's Supabase database was not accessed.
3. **Session expiry in the browser:** the 15-minute token expiry was verified by an automated test (expired token → 401), not by waiting 15 minutes in a browser.
4. **Not tested in the browser:**
   - Excel uploads (`.xlsx` / `.xls`; covered by backend tests);
   - the admin pages;
   - the settings page (photo upload, password change, currency);
   - mobile or narrow screens;
   - descriptive, relationship, distribution and outlier analyses (covered by backend tests only).
5. **The student's real `total_spend` file was not available.** Common forms were tested: uniform prefix, uniform suffix, thousands separators, mixed currencies, and labelled + plain values. A value such as `$1,250` (a comma with no decimals) is ambiguous; it is deliberately treated as unsafe by the existing guard, so Mean is hidden.
6. **Documentation conflict** about the `?` / `missing` tokens (section 2) is still open.
7. After cleaning, a value that cannot be converted (for example `abc` in `quantity`) correctly remains as a reported format issue. The user can proceed with warnings.

---

## 9. Release readiness

- **Submission blockers:** none found in the tested flows.
- **Ready for submission:** yes for every flow listed in section 6, with the limitations in section 8.

**Manual checks still recommended before the defence (about 10 minutes):**
1. Put the real `GEMINI_API_KEY` in `.env`, run one Storyboard, and confirm the "AI Generated" badge and a sensible narrative.
2. Log in once with an existing account on the real database.
3. Upload the original file that contained `total_spend` and check the Cleaning Studio message.

### Startup instructions

**Required environment variables** (in a `.env` file in the project root; see `.env.example`; never commit it):
- `DATABASE_URL`: PostgreSQL URL, e.g. `postgresql://user:password@host:5432/dbname`
- `JWT_SECRET_KEY`: any long random text
- `GEMINI_API_KEY`: optional; without it the app uses the local fallback results
- `BACKEND_URL`: optional, for the frontend only; default `http://127.0.0.1:5000`

**Backend (Python 3.11+; tested with 3.13):**
```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py                    # http://127.0.0.1:5000
```

**Frontend (Node 20+; tested with Node 22):**
```bash
cd frontend
npm install
npm run dev                      # http://localhost:3000
# production: npm run build && npm start
```

**Database migration:** none needed. The new `projects` table (added in commit `f4c6e20`) is created automatically by `db.create_all()` when the backend starts. This only **creates missing tables**; it never changes or deletes existing tables or rows. The `analysis_sessions` model change in that commit only adds SQLite test variants and does not change the PostgreSQL schema.

---

## 10. Substantial or advanced changes

No substantial or advanced change was needed. All fixes are small and use plain functions:

- **Studio fix:** three short helper functions (`getDefaultFillForColumn`, `getPresetsForColumn`, `findCleaningSelectionProblems`), each with one job, plus two new fields filled by the mapper.
  - **How to explain it:** "The backend already knows which columns still contain currencies. The frontend now reads that information, chooses a safe default, hides Mean when it would fail, and tells the user what to do."
- **Gemini start-up fix:** `client = None` when there is no key, plus `get_gemini_client()`, which raises a clear error. A small class-based placeholder was considered and rejected because it was harder to explain.
- **Dependency fixes:** text changes in `requirements.txt` only.

**Files changed in total:**
- `backend/requirements.txt`
- `backend/services/ai_service.py`
- `backend/services/dataset_service.py` (one message)
- `backend/routes/dataset_routes.py`
- `frontend/components/data-validation-modal.tsx`
- `frontend/lib/backend-mappers.ts`
- new `backend/tests/test_final_release_regressions.py`
- these two reports
