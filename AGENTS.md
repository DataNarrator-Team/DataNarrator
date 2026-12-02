# 🤖 AGENTS.md — DataNarrator Project Knowledge & Engineering Context

> **Primary Purpose**: This document is the comprehensive single-source-of-truth handover specification for AI coding agents (such as Codex, Claude, and Gemini) and engineers continuing development on **DataNarrator**. It encapsulates the architecture, domain logic, data cleaning rules, AI workflows, UI/UX design standards, performance optimizations, and exact current project status without loss of context.

---

## 1. Project Overview

### 1.1 Purpose and Target Audience
**DataNarrator** is an automated, AI-augmented data analytics and narrative storytelling web platform developed as a **University Graduation Project**. 

The platform bridges the gap between raw, messy tabular data and actionable insights for **non-technical users, business analysts, students, researchers, and beginners**. Users do not need knowledge of Python, SQL, Pandas, or BI software; they simply upload a file, review and clean data quality issues interactively, and receive an AI-generated, beginner-friendly visual storyboard with statistical takeaways.

### 1.2 Core Objectives & Main Features
1. **Automated Schema & Quality Ingestion**: Instant inspection of uploaded files (`.csv`, `.xlsx`, `.xls`) with automated delimiter detection, encoding handling (`utf-8-sig`), and quality auditing.
2. **Three-Pillar Data Quality Audit**: Comprehensive detection of:
   - **Missing Values**: Case-insensitive missing tokens detection and column-level categorization.
   - **Wrong Format Errors**: Date corruptions, numeric formatting inconsistencies, and identifier text issues.
   - **Duplicate Rows**: Exact and high-confidence row duplication tracking.
3. **Interactive Data Cleaning Studio**: Tabbed interface offering combined cleaning operations (Mode, Mean, Median, Custom Value, Drop Rows, Date Standardization, Numeric Standardization, Duplicate Purging).
4. **AI-Driven Goal & Column Recommendation**: Contextual Quick Examples/Goals with automatic column bundles and manual column override.
5. **Deterministic Statistical Analytics**: 5 supported statistical analysis types executing pure Pandas/NumPy routines.
6. **Adaptive Visualization Selection**: 15 distinct chart types matched automatically to analysis objectives and data dimensions.
7. **Narrative Storytelling with Gemini AI**: Plain-English executive summaries and key findings generated with strict JSON schema constraints and deterministic fallback logic.
8. **Export & Management**: Full PDF story export, chart image generation, user profile management, currency preferences, and administrator user control.

### 1.3 Complete 4-Step User Workflow

```mermaid
flowchart LR
    A["Step 1: Upload & Quality Verification"] --> B["Step 2: Column Selection & Goals"]
    B --> C["Step 3: Analytical Approach"]
    C --> D["Step 4: Storyboard & Insights"]
    
    subgraph Step1Details ["Step 1 Details"]
        A1["File Dropzone"] --> A2["Schema Inspection & Audit"]
        A2 --> A3{"Issues Found?"}
        A3 -- "Yes" --> A4["Data Quality Report Modal"]
        A4 --> A5["Data Cleaning Studio Modal"]
        A5 --> A6["Apply Cleaning & Revalidate"]
        A6 --> A7["Cleaned State / Proceed"]
        A3 -- "No" --> A7
        A4 -- "Skip" --> A7
    end
```

- **Step 1: Upload & Quality Verification (`UploadWorkspace` - Step 1)**:
  - User uploads a file via drag-and-drop or file picker.
  - Backend inspects metadata and generates a quality report.
  - If issues exist, a summary card shows three categories (Missing Values, Wrong Format, Duplicate Rows).
  - User can open the **Data Quality Report Modal**, open the **Data Cleaning Studio Modal** to configure cleaning strategies, or **Proceed with Warnings (Skip Cleaning)**.
  - When cleaning is applied, backend executes atomic cleaning and returns a revalidated dataset.
- **Step 2: Column Recommendation & Selection (`ColumnRecommendationStep` - Step 2)**:
  - Displays Quick Examples with plain-language titles and hints. Emoji are stripped from the card text at render time.
  - Keeps Quick Examples above the scrollable Available Columns grid. The grid has two columns on wider screens and a maximum height of 300px.
  - As user selects columns, background prefetching warms up AI recommendations for Step 3.
- **Step 3: Analytical Approach Selection (`AnalysisType` - Step 3)**:
  - Evaluates mathematical compatibility and displays compatible analysis types out of 5 options.
  - Lists compatible approaches first and unavailable approaches below, preserving the order within each group. Highlights Gemini's recommendation with a plain-English reason.
  - Automatically pairs compatible visualization types from the 15 supported chart types.
- **Step 4: Storyboard Dashboard (`StoryDashboard` - Step 4)**:
  - Renders the primary interactive visual chart.
  - Renders AI narrative storytelling cards: Executive Summary, Key Findings with visual badges, and plain-English takeaways.
  - Provides a Statistical Evidence table and options to export as PDF, save charts, or start a new project.

---

## 2. Technical Architecture

### 2.1 Technology Stack
- **Frontend**:
  - **Framework**: Next.js 14+ (App Router, React 18/19, TypeScript).
  - **Styling**: Tailwind CSS with comprehensive Light and Dark theme (`dark:` classes).
  - **Icons**: Lucide React (`lucide-react`).
  - **State Management**: React state hooks (`useState`, `useRef`, `useCallback`, `useEffect`) and custom decoupled event bus (`window.dispatchEvent(new CustomEvent("datanarrator:new-project"))`).
- **Backend**:
  - **Framework**: Python 3.11+ / Flask application (`app.py`).
  - **Database & ORM**: PostgreSQL (or SQLite local) managed via `Flask-SQLAlchemy`.
  - **Data Processing**: Pandas, NumPy, Python standard `csv`, `re`.
  - **AI Engine**: Google GenAI SDK (`google-genai` / `google.genai.Client`) with model `gemini-3.6-flash`.
  - **Authentication**: JWT via `Flask-JWT-Extended` with hashed passwords via `werkzeug.security`.
  - **Exporting**: ReportLab for PDF generation, Matplotlib / Seaborn for server-side chart rendering.

### 2.2 Project Directory Structure

```
DataNarrator-Merged/
├── AGENTS.md                               # This single-source-of-truth document
├── README.md                               # Project quick-start guide
├── .env                                    # Root environment configuration
├── backend/
│   ├── app.py                              # Flask application factory, CORS, JWT, route registration
│   ├── requirements.txt                    # Python dependencies
│   ├── database/
│   │   └── database.py                     # SQLAlchemy db instance
│   ├── models/
│   │   ├── user.py                         # User model (id, username, email, password, role, etc.)
│   │   ├── dataset.py                      # Dataset model (id, user_id, file_name, file_path, created_at)
│   │   └── analysis_session.py             # AnalysisSession model with JSONB metadata
│   ├── routes/
│   │   ├── auth_routes.py                  # /login, /register
│   │   ├── dataset_routes.py               # /dataset/upload, /dataset/<id>/preview, /apply-cleaning, etc.
│   │   ├── analysis_routes.py              # /analysis/recommend, /analysis/execute, /analysis/visualization, /export/pdf
│   │   ├── settings_routes.py              # /settings/profile, /settings/preferences/*, /settings/password
│   │   └── admin_routes.py                 # /admin/users CRUD
│   ├── services/
│   │   ├── dataset_service.py              # Schema inspection, validation, cleaning, revalidation
│   │   ├── ai_service.py                   # Gemini prompt builders, JSON parsers, deterministic fallbacks
│   │   ├── analysis_service.py             # 5 statistical analysis engines
│   │   ├── visualization_service.py        # 15 chart data builders & Matplotlib generators
│   │   ├── auth_service.py                 # Authentication helpers
│   │   ├── pdf_service.py                  # ReportLab PDF report generation
│   │   └── settings_service.py             # User preferences & profile settings
│   └── uploads/                            # Server-side storage for raw and cleaned datasets
└── frontend/
    ├── app/                                # Next.js App Router (layout, page, /upload, /settings, /admin)
    ├── components/
    │   ├── upload-workspace.tsx            # Central 4-step orchestration & Step 1 overview card
    │   ├── data-validation-modal.tsx       # Data Quality Report Modal & Data Cleaning Studio Modal
    │   ├── column-recommendation-step.tsx  # Step 2: Goal selection & 2-column grid
    │   ├── analysis-type.tsx               # Step 3: Analysis recommendation & selection
    │   ├── story-dashboard.tsx             # Step 4: Final visual storyboard & AI narrative
    │   ├── dataset-error-inspector-modal.tsx # Raw / Cleaned dataset table viewer modal
    │   ├── app-sidebar.tsx                 # Navigation sidebar with "New project" event dispatcher
    │   ├── top-user-nav.tsx                # Unified top-right user menu & currency indicator
    │   └── decorative-background.tsx       # Reusable dark/light background gradients
    ├── lib/
    │   ├── api.ts                          # Type-safe API client calling /api/*
    │   ├── backend-mappers.ts              # Adapters mapping Flask JSON payloads to frontend types
    │   ├── dataset-models.ts               # Shared TypeScript interfaces & types
    │   └── auth.ts                         # User auth context & token management
    ├── next.config.mjs                     # Reverse proxy rewriting /api/* -> http://127.0.0.1:5000
    └── tailwind.config.ts                  # Tailwind configuration
```

### 2.3 Frontend-to-Backend Communication & Endpoints
All frontend network requests go through `/api/*`. `frontend/next.config.mjs` proxies `/api/:path*` directly to the Flask backend running on `http://127.0.0.1:5000` (configurable via `BACKEND_URL`). This completely eliminates CORS configuration issues in development and production.

| HTTP Method | Route Path | Purpose / Calling Component |
| :--- | :--- | :--- |
| `POST` | `/api/login` | Authenticate user & issue JWT |
| `POST` | `/api/register` | Create standard user account |
| `POST` | `/api/dataset/upload` | Upload dataset file, create DB record, run inspection |
| `POST` | `/api/dataset/test-upload` | Offline/testing inspection without database record |
| `GET` | `/api/dataset/<id>/preview` | Fetch paginated table rows & duplicate row details |
| `POST` | `/api/dataset/<id>/apply-cleaning` | **Atomic cleaning**: applies format standardization, missing value strategies, and duplicate purge in one request; returns revalidated report |
| `POST` | `/api/dataset/<id>/purge-duplicates` | Standalone duplicate rows purge |
| `GET` | `/api/dataset/<id>/ai-recommend-columns` | Gemini AI column selection recommendation |
| `GET` | `/api/dataset/<id>/quick-examples` | Gemini AI Quick Goals/Examples generation with fallback |
| `POST` | `/api/dataset/<id>/select-columns` | Save user-confirmed columns on backend |
| `POST` | `/api/analysis/recommend` | Recommend compatible analysis type with reason |
| `POST` | `/api/analysis/execute` | Compute statistics for selected analysis type |
| `POST` | `/api/analysis/visualization` | Get chart config & AI visual recommendation |
| `POST` | `/api/analysis/export/pdf` | Generate and download ReportLab narrative PDF |
| `GET/PUT`| `/api/settings/profile` | Read and update user profile & currency |
| `GET/POST`| `/api/admin/users` | Admin panel user management |

### 2.4 Database Schema Details
- **`users` Table**:
  - `id` (PK, Integer), `username` (String 100), `email` (String 150, Unique), `password` (String 255, Hashed), `role` (String 20: `"user"` or `"admin"`), `display_name` (String 150), `profile_image` (String 255), `preferred_currency` (String 10, default `"SAR"`), `created_at` (DateTime).
- **`datasets` Table**:
  - `id` (PK, Integer), `user_id` (FK -> `users.id`), `file_name` (String 255), `file_path` (String 500), `created_at` (DateTime).
- **`analysis_sessions` Table**:
  - `id` (PK, BigInteger), `user_id` (FK -> `users.id`, Cascade), `dataset_id` (FK -> `datasets.id`, Cascade), `analysis_type` (String 50), `selected_columns` (JSONB), `visualization_recommendation` (JSONB), `ai_explanation` (Text), `created_at` (DateTime).

### 2.5 Local Run Instructions
```bash
# 1. Start Backend (Port 5000)
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate | Unix: source .venv/bin/activate
pip install -r requirements.txt
python app.py

# Optional Admin User Creation
python create_admin.py

# 2. Start Frontend (Port 3000)
cd frontend
npm install
npm run dev
# Open http://localhost:3000
```

---

## 3. Data Cleaning Rules & Logic

Data cleaning is governed by `backend/services/dataset_service.py` with corresponding UI mapping in `frontend/components/data-validation-modal.tsx` and `frontend/lib/backend-mappers.ts`.

### 3.1 Missing Value Detection
- **Case-Insensitive Tokens**:
  Values matching any of the following tokens (trimmed, case-insensitive) are recognized as missing:
  `["", "null", "none", "na", "n/a", "nan", "-", "--", "unknown", "error"]` along with `pd.isna()`, `np.nan`, and empty whitespace (`MISSING_VALUES` in `dataset_service.py`; the same list as `FINAL_RELEASE.md`). `?` and `missing` are not treated as missing values.
- **Normalization**:
  `normalize_missing_values(dataframe)` replaces all corrupt tokens with uniform `np.nan` using vectorized Pandas operations before inspection or calculations.

### 3.2 Column Type Classification & Inferences
The system infers column data types using `infer_column_data_type(column_data, column_name)` with the following hierarchy:
1. **Identifier (`identifier`)**:
   - Column names matching pattern: `id`, `_id`, `id_`, `code`, `_code`, `sku`, `barcode`, `serial`, `number`, `uuid`.
   - String values having leading zeros (e.g. `"0123"`, `"00941"`) or strict alpha-numeric codes.
   - **Crucial Rule**: Identifier columns must always be stored and read as strings to preserve leading zeros.
2. **Boolean (`category` / boolean)**:
   - Evaluated using `calculate_boolean_confidence(column_data)`. If >= 90% of non-missing values are boolean representations (`true/false`, `yes/no`, `1/0`, `y/n`, `t/f`), the column is classified as Boolean.
3. **Date / Chronological (`date` / datetime)**:
   - Column names containing `date`, `time`, `year`, `month`, `day`, `created`, `updated`, `timestamp`.
   - Matches standard date patterns (`YYYY-MM-DD`, `DD/MM/YYYY`, `MM/DD/YYYY`, ISO 8601 timestamps).
4. **Numeric (`numeric`)**:
   - Continuous numerical measurements, prices, quantities, rates, percentages.
   - Strips currency symbols (`$`, `€`, `£`, `SAR`, etc.) and commas (`1,000.50 -> 1000.50`).
5. **Categorical Dimension (`category`)**:
   - Grouping dimensions, text labels, statuses, departments.

### 3.3 Wrong Format Detection
- **Date Errors**: Values in an inferred date column that cannot be parsed by strict regexes or standard date parsers.
- **Numeric Errors**: Values in a numeric column containing mixed alphabetic characters or unparseable text.
- **Identifier Errors**: Invalid patterns or malformed code strings.

### 3.4 Duplicate Row Detection
- Detected using vectorized Pandas check:
  ```python
  duplicates_mask = dataframe.duplicated(keep=False)
  ```
- Fast duplicate row indexing identifies the exact duplicate row index (`rowIndex`) and the first matching original index (`duplicateOfIndex`).
- Measured backend execution: < 0.5s for 20,000 rows.

### 3.5 Available Cleaning Strategies
1. **Missing Values**:
   - **`mode`**: Replace missing cells with the most frequent value (ideal for categorical/boolean columns).
   - **`mean`**: Replace missing cells with the mathematical average (numeric columns).
   - **`median`**: Replace missing cells with the 50th percentile (numeric columns with outliers).
   - **`custom`**: Fill missing cells with a user-specified string or number.
   - **`drop_rows`**: Remove any row containing a missing value in that column.
   - **`drop_column`**: Discard the entire column from the dataset.
2. **Format Errors**:
   - **`standardize_date`**: Reformat mixed dates into uniform `YYYY-MM-DD`.
   - **`standardize_numeric`**: Clean currency signs, spaces, and commas into pure float/integer numbers.
   - **`standardize_identifier`**: Clean and normalize text strings.
3. **Duplicate Rows**:
   - **`purge_duplicates`**: Removes subsequent duplicate rows while keeping the first occurrence (`keep='first'`).

### 3.6 Atomic Cleaning & Server Revalidation (`/apply-cleaning`)
- Rather than executing multiple separate HTTP requests that cause inconsistent state, `POST /api/dataset/<id>/apply-cleaning` executes atomically:
  1. Standardizes formats for affected date, numeric, and identifier columns.
  2. Applies missing value strategies.
  3. Purges duplicate rows if requested.
  4. Revalidates the dataset. When the previous quality report can be reused, it recalculates the metrics for changed columns and checks duplicate rows again.
  5. Saves a new file in the upload directory, commits the updated dataset path, and deletes the previous stored file.
  6. Returns the updated schema, row and column counts, and the remaining quality issues.

---

## 4. Data Analysis & AI Capabilities

### 4.1 5 Supported Statistical Analysis Types

| Analysis Type | Primary Purpose | Required Column Combination | Execution Service Function |
| :--- | :--- | :--- | :--- |
| **`descriptive`** | Statistical summaries (mean, median, std, min, max, quartiles) | 1+ Numeric columns | `execute_descriptive_analysis()` |
| **`comparative`** | Grouping and comparing measures across categories | 1 Categorical + 1 Numeric | `execute_comparative_analysis()` |
| **`relationship`** | Correlation and bivariate association | 2 Numeric columns | `execute_relationship_analysis()` |
| **`distribution`** | Spread, frequency distribution, skewness, histogram | 1 Numeric column | `execute_distribution_analysis()` |
| **`outlier`** | IQR / Z-score detection of anomalous data points | 1 Numeric (+ optional Category) | `execute_outlier_analysis()` |

### 4.2 15 Supported Visualizations
Defined in `SUPPORTED_VISUALIZATIONS` (`visualization_service.py`):
1. `line_chart` (Time series, continuous trends)
2. `area_chart` (Cumulative volume over time)
3. `step_line_chart` (Discrete shifts in time series)
4. `vertical_bar_chart` (Comparative rankings)
5. `horizontal_bar_chart` (Comparative categories with long labels)
6. `lollipop_chart` (Clean visual comparison for discrete values)
7. `pie_chart` (Part-to-whole proportions, <= 5 slices)
8. `donut_chart` (Part-to-whole proportions with central total)
9. `frequency_bar_chart` (Discrete categorical counts)
10. `stacked_proportional_bar` (Subgroup composition)
11. `frequency_histogram` (Continuous value frequency bins)
12. `box_plot` (Median, quartiles, and IQR outlier points)
13. `density_area_curve` (Smooth distribution curves)
14. `scatter_plot_with_trendline` (Bivariate numeric correlation)
15. `bubble_chart` (Multivariate relationships with sizing)

### 4.3 Gemini AI Responsibilities & Deterministic Fallbacks
- **Model**: All Gemini calls use the `GEMINI_MODEL` constant in `backend/services/ai_service.py`, currently set to `gemini-3.6-flash`.
- **Responsibilities**:
  1. **Quick Goals / Examples Generation** (`build_quick_examples_prompt`): generates 3 practical business goals based on column semantics.
  2. **Column Recommendations** (`build_column_recommendation_prompt`): highlights key metrics and dimensions.
  3. **Analysis Approach Recommendation** (`build_analysis_recommendation_prompt`): suggests whether descriptive, comparative, relationship, etc. best fits the user's goals.
  4. **Plain-English Story Narrative** (`build_ai_explanation_prompt`): translates raw numbers into beginner-friendly explanations with key findings and visual takeaway badges.
- **Fail-Safe Deterministic Fallback**:
  - The Quick Examples, analysis recommendation, and narrative paths have local fallbacks for AI request or response failures.
  - `generate_fallback_quick_examples()`, `generate_fallback_analysis_recommendation()`, and `generate_deterministic_insights()` provide the local results.
- **Quick Examples timing**: The browser starts the request in the background after upload. The service gives Gemini eight seconds to return a response. Three live tests on synthetic data returned valid goals in 5.13, 5.83, and 5.44 seconds under a longer measurement deadline. The share of requests ready before users continue remains unmeasured.
- **Current Step 2 behavior**: If the user enters Step 2 before server goals arrive, the component can display local goals and keep that list for the rest of the visit. The target is to make Gemini goals ready before the user continues in nearly all sessions while keeping the fallback available.

---

## 5. UI/UX Requirements & Design Standards

### 5.1 Design System & Theme Consistency
- **Color Palette**:
  - Primary Action / Accent: Royal Blue `#4a7ff7` (hover: `#3870ec`).
  - Warning / Attention: Amber `#e99842` / Amber-500.
  - Error / Deletion: Rose-500 / Rose-600.
  - Success / Clean: Emerald-500 / Emerald-600.
  - Dark Theme Backgrounds: `#181a20`, `#22252c`, `#252831`, `zinc-900`, `zinc-950`.
  - Light Theme Backgrounds: `white`, `slate-50`, `slate-100`.
- **Dual mode**: Use the existing Tailwind `dark:` variants and check readability in both themes.
- **Brand assets**: `frontend/public/logo.png` supplies the in-app logo and the browser favicon declared in `frontend/app/layout.tsx`. The root `.gitignore` allows this specific PNG to be tracked.
- **Scrollbars**: `frontend/app/globals.css` sets a thin scrollbar with a transparent track and theme-specific thumb colors.
- **Sidebar**: The main `AppSidebar` starts collapsed. The header button toggles expansion. Hover styles provide feedback on controls without changing expansion state.

### 5.2 Modal Layout Parity (Data Quality Report & Data Cleaning Studio)
Both modals (`DataValidationModal` and `DataCleaningModal` in `data-validation-modal.tsx`) follow identical structural rules:
1. **Modal Width**: Identical wide desktop layout (`max-w-4xl xl:max-w-5xl`) with smooth responsive adaptations.
2. **Three Navigation Tabs**:
   - `Missing Values` (with dynamic issue count badge)
   - `Wrong Format Errors` (with dynamic issue count badge)
   - `Duplicate Rows` (with dynamic issue count badge)
3. **Fixed Elements & Scrollable Body**:
   - Header (title, dataset name, close button): **Fixed**.
   - Tabs Bar: **Fixed** directly below header.
   - Section Content: **Scrollable** (`max-h-[55vh] overflow-y-auto`).
   - Footer: **Fixed** at bottom with compact issue summary and action buttons.
4. **State Persistence**: Switching between tabs must preserve all selected cleaning strategies, custom values, and decisions.

### 5.3 Upload Overview Page (`UploadWorkspace` - Step 1)
- **Container Width**: Expands from `max-w-2xl` (when idle/uploading) to `max-w-4xl lg:max-w-5xl` when upload is complete (`transition-all duration-300`).
- **Issue Summary Cards**:
  - Missing Values, Wrong Format, and Duplicate Rows render in a 3-column grid.
  - Each column has a scrollable container with a capped height (`max-h-40 sm:max-h-44 overflow-y-auto`) to prevent infinite vertical page stretching.
  - Duplicate rows show compact readable badges (`Row #X Duplicates #Y`) capped to the first 50 rows with `+ X more (View Full Report)`.
- **Actions**: The main `Clean Data` button is in the sticky bottom bar with `Proceed with Warnings` and `Replace File`. `View Full Report` opens the tabbed report, which can lead to the Cleaning Studio.
- **After cleaning**: The bottom action bar has one `View Cleaned Dataset` button and a button to continue to column selection. The cleaned status card has a right-aligned `Review Rules` button that expands the summary and brings it into view. The summary shows counts, with separate sections for missing-value and format rules under `View column details`.
- **Dataset preview**: Table headers use a neutral color. Issue highlighting appears in the table data.

### 5.4 Workflow Layout
- Steps 1 through 3 fit within the workspace on desktop, with constrained content areas and visible navigation actions. Short or narrow screens can still scroll to reach all controls.
- In Step 2, Quick Examples stays outside the scrolling column grid. In Step 3, analysis options scroll inside the card.
- Step 4 keeps the Storyboard's normal page scrolling.

### 5.5 Loading States & Animations
- The upload progress bar uses GPU-accelerated CSS keyframe transforms (`animate-progress-bar`, `animate-shimmer`) rather than frequent React state re-renders to prevent stuttering.
- The "Apply Changes" action in the Data Cleaning Studio displays an immediate modal overlay:
  - Title: *"Applying changes..."*
  - Subtitle: *"Cleaning your data and checking for remaining issues."*
  - Action buttons are disabled to prevent duplicate network submissions.

---

## 6. Performance Optimizations & Benchmarks

### 6.1 Implemented Optimizations
1. **Format Correction Optimization**:
   - *Previous state*: 14.58 seconds for ~10,000 rows.
   - *Optimized state*: **0.40 seconds** (over **36x speedup**).
   - *Technique*: Processing strictly affected columns; replacing iterative nested cell loops with vectorized Pandas string operations and compiled regex patterns.
2. **Data Quality Revalidation**:
   - *Previous state*: 7.81s full rescanning.
   - *Optimized state*: Re-evaluates only modified columns from scratch while reusing pre-calculated quality report metrics for untouched columns.
3. **Decoupled Duplicate Detection**:
   - In 20,000-row test datasets, backend duplicate detection takes **0.484s**.
   - Decoupled duplicate row counting from preview table rendering, allowing the Data Quality Report to render all 3 issue categories immediately together without waiting 19+ seconds.
4. **Asynchronous Background Preview**:
   - Decoupled the 100-row table preview and AI recommendations into independent background requests, preventing View Dataset modals from stalling for 60 seconds.
5. **AI Recommendation In-Memory Cache & Debouncing**:
   - In-memory `recommendationCacheRef` in `upload-workspace.tsx` stores Gemini responses by compound key (`datasetId|sortedCols|sortedGoals`).
   - Rapid column checkbox clicks are debounced by 250ms, eliminating redundant Gemini API calls.

### 6.2 Critical Non-Regression Directives (DO NOT REVERT)
- ❌ **Do not re-introduce nested per-cell loops** in `dataset_service.py` (`standardize_date_formats`, `standardize_numeric_formats`).
- ❌ **Do not make the initial Data Quality Report wait** for the full dataset preview, AI column recommendations, or Gemini Quick Examples.
- ❌ **Do not remove the `max-h-*` capping** on the upload workspace issue columns (otherwise datasets with 500+ duplicate rows will stretch the page down thousands of pixels).
- ❌ **Do not revert the modal tabbed layout** back to a single un-tabbed vertical stack.

---

## 7. Current Project Status

### 7.1 What Is Complete and Working
- ✅ Complete user authentication (Login, Register, JWT, Protected routes, Role-based Admin).
- ✅ Dataset upload (CSV, XLSX, XLS) with schema inspection, leading zeros preservation, and auto-encoding.
- ✅ Automated 3-pillar data quality audit (Missing Values, Format Errors, Duplicate Rows).
- ✅ Consistent, tabbed Data Quality Report Modal and Data Cleaning Studio Modal with fixed headers/footers.
- ✅ High-performance atomic cleaning (`/apply-cleaning`) with server revalidation.
- ✅ Expanded responsive Step 1 layout (`max-w-5xl`) with a sticky action bar and a single primary cleaning button in the upload overview.
- ✅ Step 2: Quick Examples above the scrollable two-column grid on desktop.
- ✅ Step 3: Compatible analysis options first, with Gemini recommendations and rule-based fallback.
- ✅ Step 4: Visual Storyboard Dashboard rendering charts, statistical evidence, and AI narrative cards.
- ✅ ReportLab PDF and PNG export generation.
- ✅ User settings workspace (Profile, Photo upload, Password change, Currency selector).
- ✅ Zero TypeScript errors (`npx tsc --noEmit` verified).

### 7.2 Latest Changes and Verification
- The latest UI changes cover upload actions, the cleaned dataset summary, table header colors, fixed Quick Examples, analysis option ordering, branding, scrollbars, and click-only sidebar expansion.
- Frontend changes passed `npx tsc --noEmit --incremental false`. Ten backend recommendation tests passed after the Gemini configuration and timeout changes. A simulated Quick Examples response arriving after five seconds passed under the eight-second timeout, and the fallback still handled a simulated API failure.
- The latest UI changes still need interactive verification in light and dark mode. The Quick Examples readiness rate also needs measurement in the actual upload workflow.

---

## 8. Development Guidelines for Future Agents

> **Academic Project Context**: This is a graduation project. The code must be clean, readable, easily explainable in an oral defense or presentation, and well-structured without gratuitous complexity or excessive external dependencies.

1. **Investigate Root Causes First**:
   - Never apply quick surface hacks. Inspect the real execution flow across backend services and frontend components before changing code.
2. **Preserve Existing Working Features**:
   - Do not break the dual-mode light/dark theme.
   - Do not alter working performance optimizations or revalidation caching.
   - Do not replace custom card components with third-party table libraries or dropdowns unless explicitly requested.
3. **Keep Code Simple and Explainable**:
   - Prefer straightforward, function-based code. Give each function one clear responsibility and choose meaningful function and variable names.
   - Keep the code organized and easy for a university student to read, follow, and explain independently during a graduation project discussion.
   - Use standard Next.js/React and Python/Pandas techniques. Add short comments where important logic needs explanation.
   - Avoid overly compact code, advanced patterns, unnecessary abstractions, and unnecessary dependencies.
   - Preserve the existing backend structure, coding style, and correct implementations. Reuse existing functions where they fit and prefer small, targeted changes over refactoring.
   - Keep changes correct, efficient, and maintainable. If a complex implementation is necessary, explain why and get the student's approval before implementing it.
4. **No Code Re-Architecting Without Explicit User Consent**:
   - Do not refactor state management (e.g. do not introduce Redux/Zustand; the existing React hook architecture is intentional).
   - Do not replace Tailwind CSS classes with CSS modules.
5. **Mandatory Post-Change Verification**:
   - Frontend: always run `cd frontend && npx tsc --noEmit` to verify 0 type errors.
   - Backend: run Python syntax checks and verify endpoints handle error cases gracefully without unhandled 500 exceptions.
   - Test both light and dark mode appearance.
