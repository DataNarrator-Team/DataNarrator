# DataNarrator — Final Release Instructions

## Mission
Prepare a stable, accurate, submission-ready university graduation project. The deadline is tomorrow. Review, fix confirmed bugs, test, and deliver the final version rather than stopping at an investigation report. Prioritize correctness and stability over new features.

## Mandatory rule: minimal changes and student-level code
**If it works correctly, meets the requirements, and has acceptable performance, do not change it.**

This is an undergraduate graduation project, not an enterprise application. The student must be able to understand, explain, maintain and defend the code during the project discussion. Always choose the simplest correct solution.

- Preserve existing working code, architecture, technology stack and coding style. Make the smallest targeted change needed for a confirmed problem.
- Do not rewrite working modules, perform cosmetic refactoring, rename or reorganize files unnecessarily, or optimize acceptable code merely because another approach looks better.
- Use straightforward function-based code for new and modified logic, preserving existing React components and framework conventions. Each function must have one clear responsibility. Use meaningful function and variable names, simple control flow and short English comments where needed.
- Avoid advanced programming techniques, clever one-liners, unnecessary classes, design patterns, layers, abstractions, dependencies and complex optimizations. Do not force a rewrite of existing working code to satisfy this style rule.
- Do not over-engineer reuse or split simple logic into unnecessary helpers. Keep code easy for an undergraduate to follow without sacrificing correctness, security or data integrity.
- A substantial change or advanced technique is allowed only when genuinely necessary and no simpler safe solution is sufficient. Explain the reason, alternatives considered, affected functionality and how the code works in both final reports. Obtain approval for major architectural or business-rule changes.
- Classify findings: Critical (incorrect results, security or data loss), Major (broken essential functionality), Minor (small usability or visual issue), Necessary Improvement (material usability or performance problem), Optional Improvement (working code could be improved), Future Enhancement (new capability).
- Fix confirmed Critical and Major issues and necessary improvements with targeted changes. Fix Minor issues only when simple, safe and time permits. Document Optional Improvements and Future Enhancements without implementing them.
- Prioritize correctness and security, stability, simplicity, then acceptable performance. Do not sacrifice correctness for speed. Do not treat every observation as authorization to edit.

## Before editing
- Read `AGENTS.md`, existing documentation, source code, tests, and available Git history. This file supplements those instructions; report conflicts rather than silently inventing requirements.
- Inspect the actual repository and working behavior. Create a `final-release` branch from the supplied version. Preserve the original branch.
- Do not rebuild the application, change its architecture, reset the database, or perform a full rollback.
- Stack: React/Next.js/TypeScript, Python Flask, Pandas/NumPy, PostgreSQL, JWT, and Gemini for explanations. Verify actual configuration in the repository.
- Keep code simple, readable, function-based where appropriate, and suitable for a student to explain. Avoid unnecessary abstractions, dependencies and broad refactoring.
- Never commit secrets, API keys, `.env` files or real user data. Use test accounts and isolated test data.

## 1. Critical: Data Cleaning Studio
The approved workflow detects missing values, wrong formats and duplicate rows, offers relevant corrections per column, and applies user-selected actions. Do not introduce new strategies or business rules without approval.

### Known regressions and required fixes
- Remove the unexpected Median button from the Missing Values UI; preserve existing backend/API compatibility. Retain other approved presets, including Mean, NaN, null and None where applicable.
- `total_spend` was flagged as containing currency/units, but no correction was offered and Apply Cleaning rejected Mean. Fix the frontend/backend inconsistency.
- Do not silently strip mixed currencies or incompatible units. Preserve the existing safety guard. Offer explicit conversion where the backend determines it is safe. Where conversion is unsafe, explain why and provide a valid existing non-imputation choice. Do not invent currency conversion or unit normalization rules.
- Do not default to Mean when numeric imputation is invalid. Validate incompatible selections before submission and keep the user's choice under their control. Error messages must refer to visible options. NaN currently maps to internal `leave_missing`; verify that behavior.
- Review the existing 20% missing-value threshold against documented rules and tests; do not guess its intended semantics if evidence is insufficient.

### Investigation evidence from Codex (verify against repository)
- Commit `325f146` (2026-11-30) introduced labelled numeric safety checks and the imputation guard. Earlier commit `f120415` used frontend-derived format choices.
- Median UI was reportedly introduced in uncommitted work before Phase 8; the last committed UI had no Median button. The dedicated Leave Missing button was also removed in earlier uncommitted work.
- Relevant files: `frontend/components/data-validation-modal.tsx`, `frontend/lib/backend-mappers.ts`, `backend/services/dataset_service.py`, `backend/routes/dataset_routes.py`.
- Uniform SAR values reportedly support explicit conversion followed by Mean; mixed currencies, mixed labelled/bare values and unit-labelled values were rejected by the guard. The exact contents of the user's failing `total_spend` column were not inspected.
- Phase 10/11 reportedly changed dataset file retention, not cleaning strategies. Do not revert those phases to fix cleaning. Git history may not contain every earlier change.

### Regression coverage
- Missing tokens (case-insensitive): empty string, null, none, na, n/a, nan, -, --, unknown, error.
- Numeric, categorical, Boolean, date and identifier classification. Preserve leading zeros and long identifiers such as phone numbers; do not treat identifiers as quantities.
- Boolean values: true/false, yes/no, 0/1, case-insensitive, with existing column classification rules.
- Detect inconsistent date formats and invalid numeric strings; preserve approved date ambiguity handling.
- Validate custom values and column-specific options. Preserve approved integer/decimal conversion choices.
- Test datasets with only one error type, all three error types, and clean datasets.
- Verify cleaning order: current implementation removes selected duplicates before imputation so removed rows do not influence statistics, and applies format corrections before dependent imputation. Preserve revision checks and reinspection unless a confirmed defect requires a targeted fix.
- Verify actual cleaned values and counts, not just successful HTTP responses. Ensure preview, inspector and report agree.

## 2. Analysis selection and statistical accuracy
- Verify Descriptive, Comparative/Trend, Relationship, Distribution and Outlier (IQR) analysis against independently known expected results.
- All numerical calculations must remain in Python; Gemini explains computed results only.
- Cover missing/non-finite values, constant variables, insufficient valid pairs, negative values, zero baselines and invalid totals. Undefined correlations and percentage changes must not be fabricated.
- Preserve real histogram bins/counts, box plot statistics and whiskers, density behavior, scatter pairs and fit lines, bubble sizing, comparative zero baselines, trend grouping and proportional percentages.
- AI recommendations are optional. Manual selection must remain available. Only valid Quick Examples should appear. Available analysis types should appear before unavailable ones.
- Support one, two or three valid goals; never duplicate goals merely to fill three cards.

## 3. Storyboard and Gemini
- Verify KPIs, charts, labels, categories and explanations against backend results.
- Chart switching must preserve the correct per-chart context and restore original data when switching back.
- Explanations must use simple beginner-friendly language and must not invent facts or numbers.
- Preserve existing AI architecture and avoid duplicate requests or unnecessary token usage. Handle quota errors and unavailable AI clearly; do not silently present fallback text as Gemini output. Verify the currently approved fallback policy before changing it.
- Verify loading states and layouts for one, two and three results.

## 4. Exports
- Test PDF and PNG from both new and saved Storyboards.
- Preserve statistics, chart values, categories, explanations and active settings palette.
- Check for clipping, overlapping legends and missing categories. Keep exports visually close to the website; exact pixel matching is not required.

## 5. Authentication and My Projects (Phases 10–11)
- Verify registration, duplicate email handling, login, Remember Me, expiration, logout and protected routes. Remember Me uses persistent storage within token lifetime; unchecked sessions use tab-session storage. Logout clears both.
- Verify existing accounts where safe test credentials are available. Never request or expose production passwords.
- Projects appear only after explicit Save Project. Repeat saves update the same project ID. Verify save progress, success and retryable errors.
- Verify opening, renaming and confirmed deletion, including backend ownership checks for projects and datasets.
- Reopening restores saved statistics, KPIs, charts, colors, grouping and explanations from the snapshot without rerunning analysis or calling Gemini.
- Preserve datasets referenced by other projects. Do not delete existing records or reset PostgreSQL. Document any required non-destructive migration.

## 6. Performance and interface
- Preserve previous optimizations: pagination, reused type inference, avoiding redundant scans and nonblocking previews.
- Measure upload/report, inspection, Apply Changes, step transitions, Storyboard, chart switching and project reopening on small and large datasets (approximately 10,000–13,000 rows where available).
- Compare like-for-like timings; previous measurements varied by dataset and environment. Do not promise a fixed speed without measurement.
- Fix confirmed freezes, broken loading indicators, overlapping elements, sidebar toggle problems and layout inconsistencies in light/dark modes.
- Preserve the approved visual identity. No redesign or unrelated features. Minor cosmetic work is lower priority than correctness.

## 7. Testing and release gates
Run existing backend/frontend tests, statistical and regression tests, API tests, TypeScript checks, Python syntax checks and production build. Add focused regression tests for confirmed defects. Never weaken tests merely to obtain a pass.

Where browser access is available, run the actual end-to-end journey:
Register/Login → Upload → Inspect → Clean → Select Analysis → Storyboard → PDF/PNG Export → Save → Reopen → Rename/Delete → Logout.

Test Remember Me across browser reopening, session expiry, both themes, and failure paths. Verify saved-project opening makes no analysis/Gemini requests. Use isolated data and accounts.

Previous Codex report claimed 161 backend tests and 18 frontend tests passed, but browser reopening, signed-in UI flows in both themes and existing production account login were unverified. Treat these as historical claims, not current verification.

## 8. Execution and authority
You may directly fix confirmed bugs and regressions without waiting for individual approval. Work in small stages and run relevant tests after each stage. Do not add new features, alter business rules, redesign the interface, or make destructive database changes without approval. If an ambiguous requirement blocks a fix, preserve the established behavior, document the uncertainty, and continue with independent tasks.

Priority order: critical workflow and stability; cleaning correctness; statistical/chart accuracy; authentication and projects; exports; performance; minor visual issues. If time is limited, report remaining work instead of claiming completion.

## 9. Final deliverables
- Commit the tested final version to `final-release` and push it if repository permissions allow; otherwise provide the commit and instructions to push. Do not merge into the original branch without approval.
- Create `FINAL_REPORT_EN.md` in simple, clear English and `FINAL_REPORT_AR.md` in clear Arabic. Both reports must contain equivalent information and detail; the Arabic report must not be an abridged translation. Keep technical identifiers, filenames and function names in English and explain them in Arabic. These reports are for the student's understanding and project defense, not just a developer changelog.
- Include the following sections in both reports:
  1. Executive summary and final system status.
  2. All identified issues, severity, evidence, root causes and affected features.
  3. Implemented fixes: what changed, why it was necessary, affected files and functions, how the solution works in simple terms, and before/after behavior.
  4. Necessary improvements implemented and their measured or verified benefits.
  5. Optional improvements and future enhancements not implemented: priority, expected benefit, whether worthwhile, and reason for deferral. Do not implement these merely to complete the report.
  6. Testing results: test commands or steps, expected and actual results, passed/failed/blocked/unverified status, and whether the test was isolated, API-based or browser-based. Include regression coverage and actual test counts.
  7. Performance measurements before and after where comparable; explicitly label unavailable measurements.
  8. Remaining issues, limitations, unresolved requirements and risks.
  9. Release readiness, submission blockers and any manual verification still required.
  10. Explanation of any unavoidable substantial or advanced code change, why simpler alternatives were insufficient, and how the student can understand it.
- Keep detailed test evidence in the two reports; a separate test report is optional if needed for lengthy logs. Do not invent findings, measurements or test results.
- Provide clear frontend/backend startup instructions, required environment variable names (not secrets), and any non-destructive database migration instructions.
- Identify any submission-blocking issue explicitly. Do not claim the project is submission-ready if critical flows remain broken or unverified without stating that limitation.

The goal is a reliable, accurate, understandable final project — not a more advanced application.
