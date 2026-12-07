# DataNarrator — Final Release Report (English)

- **Release branch:** `final-release` (created from `release-2026-12-02` at commit `cc5ca8b`)
- **Original branch:** `release-2026-12-02` is unchanged.
- **Date:** 2026-12-02
- **Arabic version:** `FINAL_REPORT_AR.md` (same content and detail)
- **Demo:** `demo/` contains a demonstration dataset and a step-by-step guide (`DEMO_GUIDE_EN.md`, `DEMO_GUIDE_AR.md`).

> Note about the branch name: the task asked for `team/release-2026-12-02`. That branch does not exist on GitHub. The branch `release-2026-12-02` points exactly to the requested commit `cc5ca8b`, so it was used as the source.

---

## 1. Executive summary and final system status

DataNarrator was reviewed, fixed and tested end-to-end. **All 21 confirmed issues were fixed**, using small, targeted changes. No feature was redesigned, no approved business rule was changed, and no database data was deleted.

**Most important fixes:**
1. **Data Cleaning Studio, `total_spend` problem.** Columns with currency labels (`SAR 120.50`) defaulted to Mean, which the server always rejected. The studio now:
   - picks a safe default;
   - hides Mean when the values cannot be converted safely, and explains why;
   - blocks Apply with a clear message until the user's choice is valid.
2. **"Convert Words to Numbers" never appeared** in the studio, so values like `twelve` could not be fixed. It now appears whenever such values exist anywhere in the file.
3. **Unapproved Median button removed.**
4. **The backend could not be installed or started from a fresh setup** (empty `requirements.txt`, SQLAlchemy driver change, crash without a Gemini key). All three are fixed.
5. **Production safety:**
   - the debugger is off by default;
   - the login lifetime is explicit (8 hours, configurable);
   - missing settings give a clear startup error;
   - the production build now type-checks the code.
6. **Usability and accessibility:**
   - the studio keeps your choices after a server error;
   - cards work with the keyboard;
   - the settings avatar shows the user's real initials, and a hard-coded personal name was removed;
   - password rules are consistent;
   - local Quick Examples are always meaningful.

**Final status:**
- **Automated checks:** 183 backend tests and 18 frontend tests pass, TypeScript has 0 errors, and the type-checked production build succeeds.
- **Main browser journey**, tested on real PostgreSQL in light and dark mode: Sign up → Upload → Inspect → Clean → Analysis → Storyboard → PDF/PNG → Save → Reopen → Rename → Delete → Logout.
- **Other screens tested in the browser:**
  - all analysis types;
  - Excel upload;
  - Settings (profile, photo, password, palette, currency, account deletion);
  - the Admin portal;
  - phone-size screens.

**Not verifiable in this environment:**
- **Live Gemini output:** no API key was available.
- **The student's real database:** not accessible.

Both are stated clearly in sections 8 and 9, with a 10-minute manual check list.

---

## 2. Identified issues

Severity scale (from `FINAL_RELEASE.md`): Critical, Major, Minor, Necessary Improvement, Optional Improvement, Future Enhancement. **Every issue below is fixed** (section 3).

| # | Issue | Severity | Evidence | Root cause | Affected feature |
|---|---|---|---|---|---|
| 1 | `total_spend` flagged as containing currency, but Apply rejected the default **Mean**. For mixed currencies no correction was offered. | **Major** | API reproduction: `SAR 120.50, SAR 80.25, , SAR 45.10` + Mean → HTTP 400. The same happened for mixed currencies and for labelled + plain values. | The frontend always defaulted numeric columns to Mean and did not read the backend's `analysis_blocked_columns` / `safe_currency_columns`. | Cleaning Studio |
| 2 | The server error said *"Choose Leave Missing"*, but no such button exists for numeric columns. | Minor | Same reproduction. | Old message text. | Cleaning messages |
| 3 | Unexpected **median** button. | Minor | First appears in commit `f4c6e20`; absent from the earlier approved UI. | Added without approval. | Missing Values tab |
| 4 | `requirements.txt` contained only `xlrd`. | **Major** | Emptied in commit `6b0fed2`. | Accidentally cleared. | Installation |
| 5 | A fresh install pulled SQLAlchemy 2.1 → `No module named 'psycopg'` at startup. | **Major** | Seen when starting against PostgreSQL. | SQLAlchemy 2.1 made psycopg 3 the default driver; the project uses psycopg2. | Startup / database |
| 6 | The backend and 9 test files crashed when `GEMINI_API_KEY` was missing. | **Major** | `ValueError: No API key was provided`. | The Gemini client was created at import time. | Whole backend |
| 7 | `/ai-recommend-columns` returned an unhandled 500 when Gemini failed. | Minor | Code review; `AGENTS.md` §8.5. | No error handling. | Background AI suggestion |
| 8 | **"Convert Words to Numbers" never appeared.** Number words such as `four` stayed as format errors after cleaning. | **Major** | Found with the demo dataset: the `quantity` column only offered Integer/Decimal. | Format options were built from preview rows, which are not loaded when the report is first built and were never rebuilt afterwards. | Cleaning Studio |
| 9 | When the server rejected Apply, the studio closed and the user's choices were lost. | Necessary Improvement | Code review (`handleApplyCleaningAndRecheck`), then a browser test. | The error handler closed the studio; the error message was also layered *below* the studio (both `z-50`). | Cleaning Studio |
| 10 | The login lifetime was the hidden library default of **15 minutes**, so users were signed out in the middle of an analysis. | Necessary Improvement | No `JWT_ACCESS_TOKEN_EXPIRES` was set. | Not configured. | Authentication, Remember Me |
| 11 | Flask always ran with `debug=True`. | **Major** (security, if deployed) | `app.run(debug=True)`. | Development setting left on. | Backend security |
| 12 | A missing `JWT_SECRET_KEY` / `DATABASE_URL` caused confusing crashes later. | Minor | Code review. | No startup check. | Setup |
| 13 | Local Quick Examples could suggest meaningless goals, e.g. *"Branch's Share of Delivery Days"*. | **Major** (`FINAL_RELEASE.md`: only valid Quick Examples) | Found with the demo dataset. | The fallback used the *last* numeric column and offered "share" charts for any number. | Step 2 |
| 14 | Column, analysis, chart and palette cards could not be used with the keyboard. | Minor (accessibility) | Clickable `<div>` elements without a role or keyboard handling. | Markup. | Steps 2–3, Settings |
| 15 | The Settings avatar always showed **"SM"**, and a hard-coded personal name (and email) was used as the default profile while loading. Saving too early could store it. | Minor (correctness and privacy) | Browser screenshot showed "SM" for user "E2E Tester". | Placeholder values left in the code. | Settings, sidebar |
| 16 | Settings required 8-character passwords, while sign-up and the backend allow 6. | Minor | Code comparison. | Inconsistent rule. | Settings → Security |
| 17 | The production build skipped type checking (`ignoreBuildErrors: true`). | Necessary Improvement | `next.config.mjs`. | Configuration. | Build |
| 18 | Dead code (`handleApplyAllFills`) and an unused import (`from click import prompt`). | Optional Improvement | Code review. | Leftovers. | Code quality |
| 19 | Documentation conflict: `AGENTS.md` listed `?` and `missing` as missing values, but the code and `FINAL_RELEASE.md` do not. | Minor (documentation) | Comparison. | Outdated documentation. | Documentation |
| 20 | `README.md` named an old cleaning endpoint (`/clean-missing`) and the wrong Step 2 endpoint. | Minor (documentation) | Compared with browser network logs. | Outdated documentation. | Documentation |
| 21 | Frontend tests needed a non-obvious command (`node --test tests/` fails). | Minor | Tried in Node 22. | No `test` script. | Testing |

**Reviewed and confirmed as correct behaviour (no change needed):**
- **20% missing-value threshold:** the backend and frontend both flag only values **above** 20%. Exactly 20% is not flagged (tested).
- **NaN → `leave_missing`:** the cells stay missing (tested).
- **Fallback labelling:** fallback text is always labelled ("Statistical Fallback", "Rule-based recommendation"). The "Use AI Recommendation" button name is accurate when a key is configured, and the result card states when the rule-based fallback was used.
- **Trend grouping:** the trend compares the first and last period of the chosen grouping, and the card says so. With weekly grouping a partial first or last week can exaggerate the change. This is the approved rule; the demo guide uses **Monthly**. Changing the rule would need the team's approval.
- **Phone-size screens:** Step 2 scrolls inside its card, which `AGENTS.md` allows. No page overflows horizontally (tested).

---

## 3. Implemented fixes

### Fix 1 — Currency/units columns in the Cleaning Studio (issues 1, 2)

**Files and functions**
- `frontend/lib/backend-mappers.ts` → `buildValidationReportFromBackend` adds two flags to each missing-value item, `hasCurrencyOrUnits` and `canConvertCurrency`, read directly from the backend report.
- `frontend/components/data-validation-modal.tsx` gets three small functions, each with one job:
  - `getDefaultFillForColumn`: the default is `NaN` while currency or units remain.
  - `getPresetsForColumn`: hides `mean` when the backend cannot convert the values safely.
  - `findCleaningSelectionProblems`: lists choices the server would reject. The studio shows them above the buttons and keeps **Apply** disabled until they are fixed.
- `backend/services/dataset_service.py` → the message in `apply_missing_value_strategies` now names visible options (`NaN`, `Clean Currency & Separators`).

**How it works:** the backend's existing safety guard decides which columns are safe; it is unchanged. The frontend now reads that decision instead of guessing. No new cleaning strategy or currency rule was added.

**Before:** default Mean → server error 400.

**After:** the user sees a safe default and a clear explanation. Uniform currency + conversion + Mean gives the correct values: the mean of 120.5, 80.25, 45.1 and 60 is **76.46**.

### Fix 2 — Remove the Median button (issue 3)
- The `median` preset was removed from `PRESETS_BY_TYPE.numeric`.
- The backend still accepts median, so the API stays compatible.

### Fix 3 — `requirements.txt` (issues 4, 5)
- Restored from the last complete version.
- Added `pillow` (imported directly by `export_service.py`).
- Added `sqlalchemy>=2.0,<2.1`, so the existing `postgresql://` URL and the psycopg2 driver keep working.
- A fresh virtual environment installs successfully.

### Fix 4 — Start without a Gemini key (issue 6)
- `ai_service.py` creates the client only when a key exists (`client = None` otherwise).
- `get_gemini_client()` raises a clear error when there is no key. All callers already fall back to local results.

### Fix 5 — Graceful AI column recommendation error (issue 7)
- `recommend_dataset_columns` returns HTTP 503 with a clear message instead of a 500.

### Fix 6 — "Convert Words to Numbers" (issue 8)
- **Backend:** the new function `find_word_number_samples` in `dataset_service.py` checks each numeric column for values written as words. It returns one example, e.g. `{"quantity": {"original": "four", "number": 4}}`, as the new report field `word_number_columns`. It uses the existing `word_to_number` function.
- **Frontend:** `buildValidationReportFromBackend` adds the option when the backend reports such values.
- **Why not use the preview rows?** They are loaded later and contain at most 100 rows, so words in row 500 would never be seen. Checking on the server covers every row.
- **Before:** words stayed as errors. **After:** `four` → `4`, `six` → `6`, with 0 format issues remaining (tested in the browser and by a regression test).

### Fix 7 — Keep the studio open after a server error (issue 9)
- `upload-workspace.tsx`: the error handler no longer closes the studio, and the studio ignores close requests while the error message is open (so Escape only closes the message).
- `error-modal.tsx`: the layer is `z-[60]`, so the message appears above the studio.
- **Tested:** a wrong custom date → the message appears on top → Escape → the studio is still open with the typed value → correct the value → Apply succeeds.

### Fix 8 — Safe configuration (issues 10, 11, 12)
- `backend/app.py`:
  - `JWT_ACCESS_TOKEN_EXPIRES` = `JWT_ACCESS_TOKEN_HOURS` hours (default **8**);
  - `app.run(debug=os.getenv("FLASK_DEBUG") == "1")`;
  - a clear `RuntimeError` at startup when `JWT_SECRET_KEY` or `DATABASE_URL` is missing.
- `.env.example` and `README.md` document the two optional settings.
- **Why 8 hours:** it covers a working session. Remember Me still means "stay signed in within the token lifetime", as specified, and the value can be changed without code changes.

### Fix 9 — Meaningful local Quick Examples (issue 13)
- In `ai_service.py`, two small functions:
  - `choose_main_measure`: prefers money or amount columns; this is the rule the trend example already used, now shared.
  - `is_summable_measure`: a "share of total" is only offered for values that can be added up (sales, quantity, cost…), never for ratings or days.
- **Before:** "Branch's Share of Delivery Days". **After:** "Branch's Share of Total Spend".

### Fix 10 — Keyboard accessibility (issue 14)
- The column, analysis-type, chart and palette cards got `role="button"`, `tabIndex`, `aria-pressed` and Enter/Space handling (in `column-recommendation-step.tsx`, `analysis-type.tsx`, `chart-selection-step.tsx` and `settings-workspace.tsx`).
- The browser tests selected columns and analysis types **by keyboard**.

### Fix 11 — Real initials and no hard-coded personal data (issue 15)
- `settings-workspace.tsx`:
  - `getInitials(displayName)` computes the avatar letters ("Sara Ahmed" → "SA");
  - default form values are now empty;
  - placeholders use a neutral example name.
- `app-sidebar.tsx` and `upload-workspace.tsx` fall back to the username, or "User", instead of a real person's name.

### Fix 12 — Consistent password rule (issue 16)
- Settings now asks for at least 6 characters, like sign-up and the backend.

### Fix 13 — Build, cleanup and documentation (issues 17–21)
- `ignoreBuildErrors: false`: the build now fails on type errors. It passes.
- Removed the dead function and the unused import.
- `AGENTS.md` §3.1 now lists the real tokens: `"", null, none, na, n/a, nan, -, --, unknown, error`.
- `README.md` shows the correct endpoints, the optional settings, and the test commands.
- `frontend/package.json` gained the `"test": "node --test tests/*.cjs"` script, so `npm test` works.

### Regression tests added
`backend/tests/test_final_release_regressions.py` — **13 tests**, isolated: in-memory SQLite, a temporary folder, and separate processes where needed.
- **Currency:**
  - uniform currency with exact saved values;
  - Mean without conversion is rejected and the file is unchanged;
  - mixed currencies keep NaN;
  - forced conversion of mixed values is rejected.
- **Number words:** detected beyond the preview range, and converted to integers.
- **Reports:** a clean dataset, a dataset with one error type, and one with all three.
- **Missing values:** all 10 missing-value tokens, case-insensitive; the 20% boundary.
- **Local Quick Examples:** no "days" measure and no meaningless share.
- **Start-up:** works without a Gemini key; a clear error when settings are missing; an 8-hour default lifetime that can be configured.
- **Packages:** `requirements.txt` lists every third-party package.

---

## 4. Necessary improvements implemented and their benefits

| Improvement | Verified benefit |
|---|---|
| Apply blocked with a message for invalid Mean + currency | The user never reaches a server error for this case (browser test) |
| Studio keeps the user's choices after a server error | Only the wrong value needs fixing (browser test) |
| 8-hour configurable login | No sign-outs in the middle of an analysis; Remember Me is useful (unit test) |
| Debugger off by default | Prevents remote code execution through the debugger if the app is deployed |
| Type-checked production build | Type errors can no longer reach a release |
| Backend starts without a Gemini key | Offline demonstration and testing possible (183 tests run with no key) |

Performance needed no changes (section 7).

---

## 5. Optional improvements and future enhancements (not implemented)

All confirmed issues and the optional improvement found (issue 18) were fixed. The items below are **new capabilities or rule changes**, outside a final release. Following your first note, they are documented only.

| Item | Type | Priority | Expected benefit | Reason not done |
|---|---|---|---|---|
| Ignore partial first/last periods in weekly trends | Business-rule change | Low | Avoids exaggerated changes for partial weeks | Changes an approved statistical rule; needs the team's approval. The demo uses Monthly grouping. |
| Frontend unit tests for the studio helper functions | Future enhancement | Low | Faster regression checks | The helpers live in a React `.tsx` file that Node cannot load directly; they were verified in the browser. |
| Show real data samples (not format illustrations) on the format-option cards | Future enhancement | Low | Even clearer previews | The current samples correctly illustrate each target format; real samples would need a new API field. |

---

## 6. Testing results

### 6.1 Automated tests

| Check | Command | Expected | Actual | Status | Type |
|---|---|---|---|---|---|
| Backend tests (baseline) | `cd backend && python -m pytest tests -q` | All pass | 170 passed, **only with a dummy key** (without a key the collection crashed) | Baseline | Isolated unit + API |
| Backend tests (final, **no** Gemini key) | same | All pass | **183 passed**, 112 subtests, 0 failed | **Pass** | Isolated unit + API |
| New regression tests | `python -m pytest tests/test_final_release_regressions.py` | 13 pass | 13 passed | **Pass** | Isolated API / process |
| Frontend unit tests | `cd frontend && npm test` | All pass | **18 passed**, 0 failed | **Pass** | Isolated |
| TypeScript | `npx tsc --noEmit --incremental false` | 0 errors | 0 errors | **Pass** | Static |
| Python syntax | `python -m compileall …` | No errors | No errors | **Pass** | Static |
| Production build (now type-checked) | `npm run build` | Success | Success, "Finished TypeScript", 10 routes | **Pass** | Build |
| Fresh install | new virtualenv + `pip install -r requirements.txt` | Installs | Installs | **Pass** | Install |

The historical claim of "161 backend tests and 18 frontend tests" was not reused. All numbers above were counted in this session.

### 6.2 Browser end-to-end tests

**Setup:** Playwright + Chromium, the Next.js production build, and Flask on a local isolated **PostgreSQL 16** database. There was no Gemini key, new test accounts only, and synthetic data. Every result was checked against an independent pandas calculation.

| Area | Steps | Result | Status |
|---|---|---|---|
| Sign up / log in | sign up, duplicate email, wrong password, Remember Me (survives browser restart), no Remember Me (session only) | All as specified | Pass |
| Upload | CSV (62 and 604 rows) and **Excel (.xlsx)** | Counts exact; Excel report identical to CSV | Pass |
| Cleaning Studio | no median; currency guard; mixed currencies (Mean hidden); **all options together on the demo file** (date format, words → numbers, currency, mode, NaN, duplicates) | 600 rows, 0 format issues, 0 duplicates. Values: mean 272.96 (exact), mode "Riyadh", `four`→4, `26/12/2025`→`2025-12-26` | Pass |
| Studio server error | invalid custom date | Message on top; studio and value kept; corrected value applied | Pass |
| Step 2 / Step 3 | Quick Examples (fallback), manual column selection **by keyboard**, analysis type **by keyboard** | Meaningful goals; compatible types first; fallback labelled | Pass |
| Comparison | branch + total_spend | Riyadh 315.27 … Makkah 189.67, gap 125.6 (66.2%), share 32.92% — match pandas | Pass |
| Trend | order_date + total_spend, Weekly → Monthly | Monthly +40.5%, peak Dec 23,392.44, low Jul 6,409.36 — match; regrouping re-runs correctly | Pass |
| Relationship | discount_pct + quantity | r = 0.546 — matches | Pass |
| Distribution / outliers | delivery_days; quantity; total_spend | Mean, median, std, IQR and outlier counts match (22 / 4 / 40) | Pass |
| Share | product_category | Brewing Equipment 28.67% — matches | Pass |
| Three results at once | 3 Quick Examples | All figures match; 3-page PDF without clipping | Pass |
| Chart switching | Vertical → Horizontal → Lollipop → Vertical | Values preserved | Pass |
| Export | PDF and PNG from a new and from a saved Storyboard | Correct content; uses the chosen palette | Pass |
| Projects | save twice (same ID), reopen (**only** `GET /projects/<id>`, no analysis/Gemini), rename, delete (cancel/confirm) | As specified | Pass |
| Settings | profile name, photo upload, correct initials, password change (old password rejected, new accepted), palette and currency persist after reload, account deletion (cannot log in afterwards) | As specified | Pass |
| Admin | `create_admin.py`, admin login, user management list | Works | Pass |
| Logout / protection | logout clears storage; protected pages redirect | As specified | Pass |
| Themes and screens | dark mode screenshots; iPhone 13 size on Upload, Steps 2–4, Projects, Settings | Readable; 0 px horizontal overflow | Pass |

### 6.3 Regression coverage (from `FINAL_RELEASE.md`)

| Area | Covered by | Status |
|---|---|---|
| Missing tokens (10, case-insensitive) | New test | Pass |
| Classification, leading zeros, phone numbers, booleans | Existing tests | Pass |
| Inconsistent dates, invalid numbers, date ambiguity | Existing tests + demo (browser) | Pass |
| Custom values, integer/decimal choices, number words | Existing + new tests + browser | Pass |
| One error type / all three / clean dataset | New test + browser | Pass |
| Cleaning order (duplicates removed before imputation) | Existing test + browser | Pass |
| All analysis types against known answers | Existing statistical tests + browser on the demo data | Pass |
| Auth expiry and ownership checks | Existing test (expired → 401, other user → 404) + new lifetime test | Pass |

---

## 7. Performance measurements

Measured in the browser on the final code, from the user's click until the next screen is ready (no Gemini key).

| Step | Small (62 rows) | Large (12,040 rows) |
|---|---|---|
| Upload → quality report | 0.13 s | 0.84 s |
| Apply Changes | 0.22 s | 1.39 s |
| Step 1 → Step 2 | 0.12 s | 0.06 s |
| Step 2 → Step 3 | 0.06 s | 0.22 s |
| Generate Storyboard | 0.09 s | 1.34 s |
| Chart switch | 0.14 s | 0.07 s |
| Reopen saved project | 0.13 s | 0.12 s |

- **Before / after:** the same measurement before the second round of fixes gave 0.82 s for upload → report on the large file. The new number-word check adds about 0.02 s. The earlier figures in `AGENTS.md` were measured on other datasets and machines, so they are not comparable.
- **With live Gemini:** not measured (no key). It will be slower; `AGENTS.md` reports about 5–6 s for Quick Examples.

---

## 8. Remaining limitations

These cannot be verified in this environment and need your manual check:

1. **Live Gemini.** No key was available, so these were not tested:
   - AI-written explanations;
   - quota (429) handling with real responses;
   - the model name `gemini-3.6-flash`.

   All fallback paths were tested.
2. **Your real database and existing accounts.** The tests used a fresh local PostgreSQL. No migration is needed (section 9).
3. **Your original `total_spend` file was not available.** All common forms were tested. Note that a value like `$1,250` (comma, no decimals) is ambiguous: it could mean 1250 or 1.250, so it is treated as unsafe by design and Mean is hidden.

No known defects remain.

---

## 9. Release readiness

- **Submission blockers:** none.
- **Ready for submission:** yes. Every flow in section 6 passes.

**10-minute manual check before the defence:**
1. Put the real `GEMINI_API_KEY` in `.env`, generate one Storyboard, and confirm the **"AI Generated"** badge and a sensible explanation.
2. Log in once with an existing account on the real database.
3. Upload your original file containing `total_spend` and check the Cleaning Studio.
4. Rehearse the demo with `demo/DEMO_GUIDE_EN.md` or `demo/DEMO_GUIDE_AR.md`.

### Startup instructions

**Environment variables** (in a `.env` file in the project root; see `.env.example`; never commit it):

| Name | Required | Meaning |
|---|---|---|
| `DATABASE_URL` | Yes | PostgreSQL URL, e.g. `postgresql://user:password@host:5432/dbname` |
| `JWT_SECRET_KEY` | Yes | Long random text |
| `GEMINI_API_KEY` | No | Without it, local fallback results are used (and labelled) |
| `JWT_ACCESS_TOKEN_HOURS` | No | Login lifetime in hours (default 8) |
| `FLASK_DEBUG` | No | `1` only during development |
| `BACKEND_URL` | No (frontend only) | Default `http://127.0.0.1:5000` |

**Backend (Python 3.11+; tested with 3.13):**
```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py                    # http://127.0.0.1:5000
python create_admin.py           # optional: create an admin account
python -m pytest tests -q        # backend tests
```

**Frontend (Node 20+; tested with Node 22):**
```bash
cd frontend
npm install
npm run dev                      # http://localhost:3000
npm test                         # frontend tests
# production: npm run build && npm start
```

**Database migration:** none needed. The `projects` table is created automatically by `db.create_all()` at startup. It only creates missing tables and never changes or deletes existing tables or rows. The `analysis_sessions` model change only adds SQLite test variants.

---

## 10. Substantial or advanced changes

No substantial or advanced change was needed. Every fix uses small, plain functions with one job each:

| Change | How to explain it in the defence |
|---|---|
| `getDefaultFillForColumn`, `getPresetsForColumn`, `findCleaningSelectionProblems` | "The backend already knows which columns still contain currencies. The frontend reads that, picks a safe default, hides Mean when it would fail, and tells the user what to do." |
| `find_word_number_samples` | "The server checks every row for numbers written as words and sends one example, so the studio can offer the conversion." |
| `choose_main_measure`, `is_summable_measure` | "Suggestions prefer money columns, and 'share of total' is only suggested for things that can be added up." |
| `get_gemini_client` | "Without a key there is no client, and the function raises a clear error that the existing fallback catches." |
| `getInitials` | "Takes the first letters of the first two words of the name." |
| Keyboard support | "Each card behaves like a button: it can be focused with Tab and activated with Enter or Space." |

**Files changed:**
- **Backend:** `requirements.txt`, `app.py`, `services/ai_service.py`, `services/dataset_service.py`, `routes/dataset_routes.py`, the new `tests/test_final_release_regressions.py`.
- **Frontend:** `components/data-validation-modal.tsx`, `upload-workspace.tsx`, `error-modal.tsx`, `column-recommendation-step.tsx`, `analysis-type.tsx`, `chart-selection-step.tsx`, `settings-workspace.tsx`, `app-sidebar.tsx`, `lib/backend-mappers.ts`, `next.config.mjs`, `package.json`.
- **Documentation and demo:** `.env.example`, `README.md`, `AGENTS.md` (§3.1), the new `demo/` folder, and these two reports.

## 11. Storyboard explanation quality

**Necessary improvement.** The Storyboard supplied verified statistics to Gemini, but its prompt explicitly asked for generic “meaning” text. The response validator also assigned “Key Finding” and “Verified finding” to every AI card, even though Python already had specific labels and values. Putting the first result first also gave potentially incomplete weekly endpoints too much weight.

- In `backend/services/ai_service.py`, `prepare_explanation_evidence` attaches existing Python indicators to the specific facts they describe. `_explanation_facts` includes the backend trend magnitude and the smallest and largest flagged outlier values when available. `build_ai_explanation_prompt` asks for the most useful insight first, a result-specific interpretation, a connected conclusion, and a compatible follow-up using existing columns. It calls out incomplete edge periods, per-record averages, and the difference between a distribution’s middle half and its outlier bounds.
- In `backend/services/explanation_validation.py`, `validate_explanation` maps the selected indicator to its Python label and value. A proposed label must belong to the cited fact. `_interpretation_supported` rejects common overstatements of small changes. `_numbers_supported` recognizes a verified decrease written as a positive magnitude after “fell by.” The calculation stays in Python.
- Example from the screenshot. Before, “Comparing averages per record helps highlight differences between groups.” A result-specific interpretation is “Salad averaged 14.87 per record and Cookie averaged 3.28, a gap of 11.59. Juice still contributed the largest share of total spending, at 21.37%.” These are different measures and can have different leaders.
- The existing Storyboard layout, chart data, Gemini model and settings, request count, and Statistical Fallback are preserved. PDF reports and saved project snapshots use the displayed narrative. PNG exports continue to contain charts and their labels.
- Tests in `backend/tests/test_ai_explanation_accuracy.py` cover the five analysis types, backend-owned indicators, invented labels, small trend changes and weekly decrease magnitudes. The isolated backend suite passed all 177 tests, including 22 explanation tests. The backend suite requires `PYTHON_DOTENV_DISABLED=1` for the missing-settings test when a populated root `.env` is present. Python syntax, all 18 frontend tests, TypeScript and the production build passed. Existing API tests covered PDF and PNG export, chart scope, and project restoration.
- Live Gemini checks on synthetic data returned accepted explanations for all five types and an extra weekly case in one run, taking 8.50–18.94 seconds per request in a concurrent diagnostic. One suggested next step used an incompatible analysis type and was replaced by the local suggestion. Review of the prose identified examples of assumed currency, overstated regularity, and imprecise wording around period coverage and distribution range. The prompt was clarified. Comparable before-and-after latency and signed-in light/dark browser export and reopen checks are unverified.
- With the final wording and validation, a repeat live run accepted five of six cases. The relationship response overstated how regularly the variables moved together, so validation displayed the Statistical Fallback. The accepted weekly narrative identified the peak and warned that edge periods may be incomplete.
- Gemini wording varies, and validation detects common errors rather than proving every prose claim. The supplied project folder has no Git metadata, so a branch and commit were unavailable.

## 12. Café workflow follow-up

- **Running backend.** Two Flask processes from different checkouts listened on port 5000. The older checkout still asked for general explanations and assigned “Verified finding.” Next.js was running from the release checkout. The older Flask process and its parent were stopped, and the release server was restarted. Port 5000 then had one listener, and the Next.js proxy returned the expected 401 for an unsigned request. The original screenshot request could not be replayed. React forwards the backend’s label and value and reuses an explanation within the same analysis session. Existing saved snapshots retain their original narrative.
- **Step 3.** The old “Frequency & Share Analysis” label conflated category counts with a category’s share of a numeric total. The latter uses the existing comparison path. Step 3 now calls the first option “Category Frequency Analysis” and explains the scope of Quick Examples. The existing compatibility rules and optional recommendation remain in place.
- **Café API.** The raw CSV initially reproduced a 500 caused by assigning an empty object-typed number-word result into numeric data. `prepare_analysis_data` now skips that empty assignment and retains numeric types for converted values. With isolated session and dataset records, the real Flask routes returned 200 for column selection with no goal errors and for both Trend and Comparison. Both choices returned the same three selected goals with their own columns. The extra Quantity and Price Per Unit columns did not alter those scopes.
- **Explanations.** The prompt asks for a short conclusion that connects findings and for meanings that add context. Validation rejects common generic phrases and misleading grouped trend claims. Grouped fallback starts with the recorded peak when available, and the KPI label now says “first-to-last change.” In an isolated live Gemini run on the raw CSV, the API returned “Highest Average” at 15.15, “Share of Total” at 21.67%, and “Peak Value” at 1,786. These values are for the raw upload with analysis-time preparation, so they differ from the cleaned screenshot. This first run still repeated some details, so the prompt was tightened again.
- **Limits.** The browser tool could not verify Chrome’s current URL and stopped. This prevented a signed-in browser pass, visual confirmation of Step 3 and the Storyboard, and browser verification of exports or saved projects. The café API test used the real routes and Gemini with isolated records and started from the raw file rather than reproducing the screenshot’s cleaning choices. The application still makes one narrative request per analysis session flow.
- **Final checks.** A subsequent AI response kept the three verified indicators and described the weekly peak without a first-to-last growth claim. Some meanings still repeated a result or implied that group averages predict individual records. The final code supplies verified context for grouped peaks, wide gaps in averages and a leading share below half. The final live response triggered the Statistical Fallback because Gemini's meaning failed the interpretation check. It still returned the three correct indicators and the grouped peak. The isolated backend suite passed 179 tests, the frontend suite passed 18, and Python syntax and TypeScript passed.

## 13. Currency cleaning and partial progress

**Checks passed** — 181 backend tests with `PYTHON_DOTENV_DISABLED=1`, 18 frontend tests, Python syntax, TypeScript, and the production build.

- **Root causes.** The workbook inspection correctly detected `1,800 SAR` as a Sales format issue. The old guard required a currency label on every nonmissing amount, so it excluded a column containing plain numbers and one consistent currency. The parser also left the single thousands comma after removing the currency label. The previous uniform-currency example used amounts such as “SAR 120.50” and did not cover either condition together. For columns with missing amounts, the Studio could offer Mean before the required format correction had been chosen. Quick Examples could also consider a blocked column before the interface filtered it out.
- **Implemented.** In `backend/services/dataset_service.py`, `clean_numeric_str`, `can_remove_currency`, and `standardize_numeric_formats` now recognize the labelled thousands format, allow compatible plain values with one currency, and preserve the check against mixed currencies, units, and unrecognizable amounts. The existing correction requires an explicit selection. The text in `frontend/lib/backend-mappers.ts` explains that selecting it confirms the unlabelled values use the same currency. In `frontend/components/data-validation-modal.tsx`, Mean is disabled until the offered currency correction is selected. The pre-submit check and backend safety check still reject conflicts. The existing missing-value alternatives remain available. In `backend/services/ai_service.py`, `generate_ai_quick_examples` removes blocked measures before generating suggestions and returns an empty list when there are no remaining columns.
- **Cleaning order and partial progress.** The existing flow removes selected duplicates, applies selected format changes, then computes missing-value replacements from the remaining compatible numbers. Leaving a currency option unselected preserves the original amounts and excludes the unresolved measure from numerical selection. Other columns can still be cleaned and analyzed. Unlabelled ambiguous separators, mixed currencies, incompatible units, and ambiguous dates remain conservative. No exchange rates or new imputation strategies were added.
- **Actual workbook.** Both isolated API runs began with the 12-row, 8-column Excel file. Both removed the selected duplicate, converted `Twelve` to 12, filled the missing Quantity and Unit_Price with Mean and Region with Mode, and kept `05/01/2026` and `not-a-date` unchanged and flagged. With the confirmed currency correction, the saved Sales value was numeric 1800 and a Sales comparison chart was returned. With the correction omitted, `1,800 SAR` remained unchanged, selecting Sales returned 400, and a Quantity comparison chart was returned. Both paths generated Storyboard data with the Statistical Fallback, saved and reopened identical project snapshots, and returned successful PDF and PNG files. Quick Examples omitted blocked Sales on the uncorrected path. The workbook and production records were not changed.
- **Regression coverage and release status.** `backend/tests/test_final_release_regressions.py` and `backend/tests/test_numeric_cleaning.py` verify uniform and mixed labelled/plain amounts, decimals and thousands separators, post-conversion Mean, rejection of mixed currencies and units, and the only-blocked-column case. Existing regressions exercise clean numbers, numeric words, dates, duplicates, and other cleaning behavior. The release frontend was confirmed and the backend was restarted from the release folder. One API listener remained and the upload route responded over the frontend. The computer-use tool could not verify Chrome’s URL, so signed-in visual checks in both themes, browser button states, and browser download/reopen remain unverified. The workbook workflow passed at the API level. Full submission readiness still requires the browser pass. Locale and explicit unit conversions remain future work.

## 14. Date options, cleaning validation and atomic saving

**Checks passed** — 184 isolated backend tests, 18 frontend tests, Python syntax, TypeScript, and the production build. Flask was restarted from the release folder and the frontend proxy reached its protected cleaning endpoint.

- **Root cause.** The Studio offered every date output format even when Flask rejected slash formats for ambiguous source dates or dates that would be ambiguous after saving. The error was reproducible on the original workbook. The output selection controls how known dates are written. The source data determines whether a date can be read.
- **Date and analysis changes.** In `services/dataset_service.py`, `format_date_values` and `allowed_date_output_formats` share the same source and saved-date checks with `standardize_date_formats`. `inspect_dataset_dataframe` returns the allowed choices. The mapper and Studio display those choices, preserve unresolved dates and let the user leave all formats unselected. `execute_comparative_analysis` uses the strict date parser for temporal grouping so an unresolved value cannot become a chart point.
- **Cleaning review.** The Studio checks stale or unavailable format choices and invalid custom values before Apply. Mean stays disabled while a required numeric or currency conversion is unselected. Currency and unit checks, identifier format handling, missing placeholders and duplicate revision checks remain in place. Custom dates must be unambiguous. Date and Boolean Mode use valid observations, and accepted Boolean aliases retain their meaning. Coverage includes the existing strategies and targeted edge cases, with no claim that every possible browser sequence was exercised.
- **Saving.** `clean_dataset_request` prepares the report before committing. Validation and save failures preserve the old file and record. Cache and old-file housekeeping run after commit, and their errors are logged separately. `handleApplyCleaningAndRecheck` distinguishes a received save success followed by a display error. The reproduced date rejection left the file bytes and path unchanged. An injected post-commit cache failure returned success and the committed file was readable. A lost connection can still require checking the current report to determine whether a commit succeeded.
- **Workbook tests.** In isolated API runs, the original workbook advertised ISO only. Both ISO and leaving dates unchanged preserved the ambiguous and invalid originals, cleaned Sales to 1800, and passed column selection, trend, comparison, and duplicate removal. The trend used nine valid points. Two test copies replaced the ambiguous cell with a new, explicitly known ISO date and successfully saved European and US output with ten valid points. The original-workbook ISO and unchanged paths also passed Statistical Fallback narration, project save and reopen, and PDF/PNG export. No date interpretation was chosen for the original ambiguous cell.
- **Browser limit.** The computer-use tool could not verify Chrome’s URL. The signed-in button states and light and dark themes remain unverified in a browser.

## 15. Source date order, Excel output and missing dates

**Checks passed** — 187 backend tests, 18 frontend tests, Python syntax, TypeScript, and the production build.

- **What was reproduced.** On a fresh copy of `DataNarrator_Test_Dataset.xlsx`, the previous backend accepted ISO in isolation, so the exact reported browser rejection of the first choice could not be identified. A separate save defect was reproducible. Slash-format text loses its day/month order when all dates have both numbers at or below 12. During the fix, repeated cleaning also exposed Pandas coercing mixed Excel date and text cells to strings, which stripped the chosen display format on the next save.
- **Date format and missing data.** In `backend/services/dataset_service.py`, `format_date_values`, `standardize_date_formats`, `allowed_date_output_formats`, `read_excel_dataset`, and `save_cleaned_dataset` keep the date value separate from its Excel display format. The Studio allows an explicit day-first or month-first choice for ambiguous source values. The default leaves unresolved values alone. ISO, European and US display formats apply to all valid dates in the selected Excel column. CSV still offers the formats that can be read back safely from text. `column_missing_mask` counts invalid dates as Missing Data and preserves ambiguous dates as Wrong Format. Existing missing-value strategies apply only to missing cells. An invalid date remains unchanged when the user leaves it missing.
- **Cleaning scope.** `backend/routes/dataset_routes.py` passes source order separately, supplies date issue metadata and shows the saved Excel format in previews. The frontend mapper, Cleaning Studio, Dataset Inspector, and upload workspace use these fields. Boolean standardization now reaches the backend and changes valid Boolean values only. Word and currency corrections leave unrelated values alone. Standard Decimal preserves numeric value, and the Studio explicitly labels Standard Integer as rounding fractions throughout the column. The existing currency safeguards, selected duplicate handling and missing-value options remain in place.
- **Workbook verification.** Isolated API runs passed on the original workbook with date correction skipped, ISO selected, European output with explicit day-first, and US output with explicit month-first. A second cleaning pass preserved each saved format. The ambiguous text stayed unchanged without a source choice. Day-first produced 5 January 2026 and month-first produced 1 May 2026. Invalid text remained unchanged when skipped and was filled only in the runs with an explicit custom missing-value strategy. Each run passed trend generation, project save and reopen, and PDF and PNG export. The API runs used the Statistical Fallback.
- **Remaining limits.** The automated browser host was unavailable. The signed-in click sequence and appearance in both themes remain unverified. An ambiguous CSV still needs a format that preserves its meaning on reopening. The workspace Git repository has no baseline commit or configured remote.

## 16. Deterministic Mode and the saved dataset viewer

**Checks passed** — 188 backend tests, 18 frontend tests, Python syntax, TypeScript, and the production build. The restarted release backend returned the expected 401 for an unsigned request to the new download route through Next.js.

- **Mode.** The Studio already offered date Mode, but Pandas compared written representations and returned a sorted result on ties. `first_mode_value` in `backend/services/dataset_service.py` groups equivalent dates, numbers and Boolean values, counts only valid observations and uses the first original occurrence on a tie. It also handles a column with all unique values. Recommendations and the Cleaning Studio disable Mode when no valid value is available after the selected corrections. A selected preset can be deselected to skip replacement. Median remains absent from the UI.
- **Separate table modes.** The saved-data entry point in `upload-workspace.tsx` requests an explicit Cleaned Dataset view. `dataset-error-inspector-modal.tsx` displays saved rows, dimensions and a separate count of unresolved issues in that mode. It skips cell issue scanning, highlighting and filters. Inspection mode keeps the filters, highlighting and editing behavior. The old claim that every issue had been cleaned was removed.
- **Date display and export.** The API checks confirmed that native Excel date values, display formats and strict analysis dates agreed for ISO, day-first and month-first output. Filling by Mode used the selected output format. The Cleaned Dataset viewer uses the formatted saved-preview response. The new authenticated dataset download sends the saved file itself, preserving Excel cell formats. The browser display issue could not be reproduced directly in the automated environment.
- **Workbook verification.** Isolated tests on `DataNarrator_Test_Dataset.xlsx` passed for skip, ISO, European and US paths. The European and US paths filled the invalid date by Mode using the first valid date after duplicate removal. Skipping kept the invalid date classified as missing. The checks compared preview strings and Excel format codes, matched downloaded bytes to the saved file, and confirmed another account received 404. Each path passed repeat cleaning, trend generation, project save and reopen, and PDF/PNG export. Browser automation was unavailable, so visual checks in both themes and the browser download click remain unverified.

## 17. Simplified date cleaning for the current release

**Checks passed** — 188 backend tests, 18 frontend tests, Python syntax, TypeScript, and the production build.

- The Cleaning Studio now displays “Choose your preferred date format.” with the existing example cards. Selecting the active card again skips date formatting. The source-order selector, the long explanation and the orange message were removed from the date section. This replaces the manual source-order workflow described in the earlier sections.
- The backend uses a source order when the column has consistent evidence for it. It applies the chosen output format to interpretable dates throughout the column, preserves unresolved values as entered, and excludes them from temporal calculations. Invalid dates still count as Missing Data. Mode and Custom remain available under the existing rules. Excel keeps its saved display formats, and CSV offers the formats it can read back safely.
- Isolated API checks on the original workbook passed for ISO, European, US and skipped date formatting, each with Mode selected for the invalid date. `05/01/2026` stayed unchanged and each trend returned nine points. The four paths passed repeat cleaning, project save and reopen, and PDF/PNG export. The regression test for Excel now checks automatic recognition of a source order established by the data.
- Future work may add reviewed handling of ambiguous or mixed source formats. The current release leaves values unresolved when the source provides insufficient or conflicting evidence. The updated controls were checked in source and by compilation. Signed-in browser interaction and visual appearance in both themes were not verified in this pass.

## Storyboard explanations and number formatting

- The previous response processing could replace an accepted Gemini meaning with fixed wording. Rejecting a summary could also discard valid chart explanations. The API now records the sources of the summary, each explanation and meaning, and the suggested next step. A rejected summary or next step can use a statistical replacement while accepted chart explanations remain visible. A response with invalid chart evidence can still trigger full fallback.
- Verified text and display values use grouped digits, concise decimals, and readable dates. Percentages such as 85.91427749544539% and 0.4794323520951194% display as 85.91% and 0.48%. Values below 0.01 keep additional precision where needed. Backend calculations retain their existing precision. Tests accept supported rounding and reject nearby incorrect numbers and rounding a nonzero result to zero.
- The prompt asks for a broad comparison when the user selects a group comparison. The fallback names the highest and lowest groups where useful and can connect the highest average with the largest share when the analyses support that comparison. Time-series explanations distinguish the change from the first period to the last from sustained movement and can include the observed peak and low. Incomplete periods require evidence.
- A live Gemini request on the original test workbook used Sales trends, Average Sales by Product, and Product share of total Sales. The API reported Gemini as the source of the summary, all three explanations and meanings, and the next step. The verified figures included Laptop’s average of 22,400 and share of 85.91%, and the daily peak of 38,400 on Jan 11, 2026. The first and last daily totals were 7,000 and 1,800. The same workbook returned valid PDF and PNG files through the API with a simulated Gemini failure. Regression coverage also exercised frequency, numerical distribution, and correlation.
- All 190 backend tests passed with an isolated SQLite configuration, and all 18 frontend tests, the TypeScript check, and the frontend build passed.
- Gemini wording can vary between runs, and the live response still used a generic category reference in one meaning. Browser rendering, both themes, and the visual appearance of the exported files were unverified in this pass.
