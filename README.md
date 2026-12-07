# DataNarrator
DataNarrator Graduation Project

## Running locally (frontend + backend)

The Next.js frontend talks to the Flask backend through `/api/*`.
`frontend/next.config.mjs` proxies those requests to the backend, so no CORS
setup is needed.

### 1. Backend (Flask, port 5000)

Create a `.env` file in the project root (see `.env.example`):

```
JWT_SECRET_KEY=change-me
DATABASE_URL=postgresql://user:password@host:5432/database
GEMINI_API_KEY=your-gemini-key      # optional: without it, local fallback results are used
JWT_ACCESS_TOKEN_HOURS=8           # optional: login lifetime (default 8 hours)
FLASK_DEBUG=0                      # optional: 1 enables the debugger (development only)
```

```bash
cd backend
pip install -r requirements.txt
python app.py            # http://127.0.0.1:5000
python create_admin.py   # optional on a fresh database: create the first Super Admin
```

On startup, the backend adds the account status and session fields and creates the
deletion request table. It promotes the sole existing Admin to Super Admin in
place. If an existing database has multiple Admins and no Super Admin, set
`DATANARRATOR_SUPER_ADMIN_ID` in `.env` to the original administrator's user ID
before starting the backend. This keeps existing account details and data.

### 2. Frontend (Next.js, port 3000)

```bash
cd frontend
npm install
npm run dev              # http://localhost:3000
npm test                 # frontend unit tests
```

Backend tests: `cd backend && python -m pytest tests -q`

A demo dataset and a step-by-step demonstration guide are in `demo/`: an illustrated guide with real screenshots (open `demo/guide/index.html` in a browser), plus text versions in [English](demo/DEMO_GUIDE_EN.md) and [Arabic](demo/DEMO_GUIDE_AR.md).

If the backend runs somewhere else, start the frontend with
`BACKEND_URL=http://host:port npm run dev`.

### Temporary user testing on Windows

Open three PowerShell terminals in the repository root. Keep backend secrets in
the ignored root `.env` or the backend terminal's environment. Use test accounts,
an isolated test database, and sample uploads. Stop any existing local servers on
ports 3000 and 5000 before using these commands.

**Terminal 1 · Flask**

```powershell
cd backend
$env:DATANARRATOR_UAT = '1'
$env:FLASK_DEBUG = '0'
$env:DATABASE_URL = 'sqlite:///datanarrator-uat.sqlite'
& .\venv\Scripts\python.exe app.py
```

**Terminal 2 · Next.js**

```powershell
cd frontend
$env:BACKEND_URL = 'http://127.0.0.1:5000'
$env:NEXT_PUBLIC_API_BASE = '/api'
npm.cmd run build
npm.cmd run start -- --hostname 127.0.0.1 --port 3000
```

**Terminal 3 · ngrok**

Install ngrok once from the [official Windows instructions](https://ngrok.com/download/windows).
In a private terminal, add the authtoken from your free ngrok account once.

```powershell
ngrok config add-authtoken "<YOUR_NGROK_AUTHTOKEN>"
ngrok http http://127.0.0.1:3000 --inspect=false
```

Share the HTTPS forwarding URL with testers. They may need to select **Visit
Site** on ngrok's free-plan warning. Next.js forwards same-origin `/api` calls
to local Flask, so only port 3000 is tunneled. Flask's debugger is disabled in
UAT mode. The backend limits bodies to 8 MiB and applies shared per-minute
request limits. Keep the session small, verify the link from a separate
network, and stop ngrok when testing ends. For password-reset email tests,
point `RESET_SITE_URL` to the ngrok HTTPS URL before starting Flask.

If you use `npm.cmd run dev` for a temporary session, set
`$env:DATANARRATOR_UAT_HOST = 'your-host.ngrok-free.dev'` in the frontend terminal
before starting Next.js. Use the exact hostname from ngrok, without `https://`
or a trailing slash. The development server can otherwise block browser
JavaScript from that origin while still serving the page HTML. The production
commands above do not need this setting.

### How the screens map to the API

| Screen | Endpoints |
| --- | --- |
| Log in / Sign up | `POST /login`, `POST /register`, `GET /settings/profile` |
| Upload & quality report | `POST /dataset/test-upload`, `POST /dataset/upload`, `GET /dataset/<id>/preview`, `GET /dataset/<id>/ai-recommend-columns` |
| Data cleaning | `POST /dataset/<id>/apply-cleaning` |
| Column selection | `POST /dataset/<id>/select-columns`, `POST /analysis/ai-recommend` |
| Dashboard | `POST /analysis/execute`, `POST /analysis/visualization` |
| Export PDF / PNG | `POST /analysis/export/pdf`, `POST /analysis/export/png` |
| Settings | `/settings/profile`, `/settings/profile/photo`, `/settings/password`, `/settings/preferences/*`, `/settings/logout`, `/settings/account` |
| Admin users | `GET/POST /admin/users`, `GET/PATCH/DELETE /admin/users/<id>` |
| Account deletion review | `GET /admin/deletion-requests`, `POST /admin/deletion-requests/<id>/<approve-or-reject>` |

The built-in sample datasets on the upload page are still offline demos and
do not call the backend.

### Further documentation

- [`docs/INTEGRATION_GUIDE.md`](docs/INTEGRATION_GUIDE.md): how the frontend is linked to the backend and the visualizations (a learning guide for junior developers)
- [`docs/ISSUES_AND_ENHANCEMENTS.md`](docs/ISSUES_AND_ENHANCEMENTS.md): known issues and ideas to implement later
