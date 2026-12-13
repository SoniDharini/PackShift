# PackShift

PackShift is a packaging design and optimisation workspace. You size an FEFCO-style corrugated carton from product dimensions, compare it with an existing pack, estimate illustrative costs, explore material options, and—inside **Ahmedabad Municipal Corporation**—find local packaging vendors using browser geolocation. The UI is **English and Hindi**.

The **frontend** is a React + Vite app (2D dieline, 3D preview, studio flows). The **backend** is FastAPI: carton math, optimisation datasets, optional Groq-assisted research, and vendor search. There is no user database; catalogue and policy data ship as JSON/CSV under `backend/data/`.

---

## What you can do

| Area | Route | Where it runs |
| --- | --- | --- |
| Overview | `/` | Frontend |
| Create / redesign carton | `/studio` | Mostly **browser** calculators; same formulas as the API contract |
| Cost optimisation | `/cost` | **Backend** `/api/optimization/*` (optional Groq live research) |
| Material optimisation | `/optimise` | **Backend** `/api/optimization/*` |
| Find vendors (Ahmedabad) | `/vendors` | **Backend** `/api/vendors/search` — no Google Places API |
| Redesign API (full geometry) | — | **Backend** `POST /api/redesign` |
| Board comparison study | — | **Backend** `POST /api/optimise` |

Vendor search uses `vendors_ahmedabad.json`, a GeoJSON boundary, Haversine distance, and material filters. Groq is **optional**: without a key, or with browser search disabled, the app falls back to rules and static datasets.

---

## Repository structure

```text
PackShift/
├── README.md                 # This file — project overview and run instructions
├── render.yaml               # Render Blueprint (API + static frontend deploy)
├── docs/
│   └── DEPLOYMENT.md         # CI/CD, Render, Groq-safe production setup
├── .github/workflows/
│   └── ci.yml                # Backend pytest + frontend lint/test/build
├── backend/
│   ├── main.py               # FastAPI app entrypoint
│   ├── requirements.txt      # Runtime Python deps (incl. shapely for vendors)
│   ├── requirements-data.txt # Extra deps to rebuild optimisation datasets
│   ├── .env.example          # Copy to .env for local secrets (Groq)
│   ├── run.ps1               # Windows helper: start API or detect port 8000 in use
│   ├── routes/               # HTTP routers (redesign, optimise, optimization, vendors, materials)
│   ├── services/             # Carton math, Groq, web research, vendors, location geofence
│   ├── schemas/              # Request/response models
│   ├── data/                 # Materials, rules, optimisation CSVs, vendor JSON + GeoJSON
│   ├── scripts/              # Dataset preparation utilities
│   └── tests/                # Pytest suite
└── frontend/
    ├── package.json
    ├── vite.config.ts        # Dev proxy: /api → http://127.0.0.1:8000
    ├── src/
    │   ├── pages/            # Dashboard, Studio, Cost, Optimise, Vendors
    │   ├── components/       # Studio, compare, vendor, layout, UI
    │   ├── services/         # API clients (optimization, vendors, optimise)
    │   ├── state/            # DesignContext, VendorContext
    │   ├── lib/              # Local carton calculations (studio)
    │   ├── locales/          # en/ hi JSON strings
    │   └── i18n/             # i18next setup
    └── tests/                # Node test runner (compiled via tsconfig.test.json)
```

Deeper API and formula documentation: [`backend/README.md`](backend/README.md). Material dataset sources: [`backend/data/README.md`](backend/data/README.md). Frontend-only notes: [`frontend/README.md`](frontend/README.md).

---

## Prerequisites

- **Python 3.11+** (3.12 used in CI; 3.14 works locally)
- **Node.js 22** (matches CI and Render)
- **Git**

Optional:

- **Groq API key** — only for AI planning / live material research on the optimisation endpoints. See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for safe setup.

---

## Run locally

Use **two terminals**: backend on port **8000**, frontend on **5173**. Only one process may listen on 8000.

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copy secrets (optional Groq):

```powershell
copy .env.example .env
# Edit .env — set GROQ_API_KEY only if you want Groq features locally.
```

Start the API **from the `backend` folder** (not the repo root):

```powershell
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Or on Windows:

```powershell
.\run.ps1          # Skips start if /health is already ok
.\run.ps1 -Restart # Stops whatever holds port 8000, then starts uvicorn
```

Check:

- Health: `http://127.0.0.1:8000/health`
- OpenAPI: `http://127.0.0.1:8000/docs`

If uvicorn exits immediately with **WinError 10048**, port 8000 is already in use—use the running server or `run.ps1 -Restart`.

### 2. Frontend (Vite)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. API calls go to `/api/...` and Vite proxies them to `127.0.0.1:8000`.

Production builds set `VITE_API_BASE` to the hosted API URL (see `render.yaml`). Locally leave it unset.

---

## Environment variables (summary)

| Variable | Where | Purpose |
| --- | --- | --- |
| `GROQ_API_KEY` | `backend/.env` or Render secret | Groq Cloud (never commit) |
| `GROQ_ENABLED`, `GROQ_BROWSER_SEARCH_ENABLED` | Backend | Toggle AI / live web research |
| `GROQ_MAX_REQUESTS_PER_HOUR` | Backend | Per-server Groq rate cap |
| `PACKSHIFT_CORS_ORIGINS` | Backend | Allowed frontend origins in production |
| `VITE_API_BASE` | Frontend build | API origin when not using the Vite proxy |

Full Groq rollout and deployment: [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md). Template: [`backend/.env.example`](backend/.env.example).

---

## Tests and quality checks

**Backend** (from `backend/`):

```powershell
.\.venv\Scripts\python -m pytest -q
```

**Frontend** (from `frontend/`):

```powershell
npm run lint
npm test
npm run build
```

**CI** runs the same on every pull request and on pushes to `main` (see [`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

---

## Deploy

Render Blueprint [`render.yaml`](render.yaml) defines:

- **`packshift-api`** — Python web service (`backend/`)
- **`packshift-web`** — static site (`frontend/dist`)

Deploys run after GitHub **CI checks pass** on `main`. Step-by-step: [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

---

## High-level architecture

```mermaid
flowchart LR
  subgraph browser [Browser]
    UI[React app]
  end
  subgraph dev [Local dev]
    Vite[Vite :5173]
    API[FastAPI :8000]
    Data[(backend/data)]
    Groq[Groq optional]
  end
  UI --> Vite
  Vite -->|/api proxy| API
  API --> Data
  API -.->|if configured| Groq
```

- **Studio sizing** uses shared logic in `frontend/src/lib/calculations.ts` for instant feedback; the backend implements the authoritative redesign and geometry for API consumers.
- **Optimisation** rebuilds the carton server-side and never trusts browser-reported dimensions.
- **Vendors** resolve location with Shapely point-in-polygon against AMC boundary data—no external maps API key.

---

## Licence and data

Vendor boundary data is documented in [`backend/data/vendors/SOURCES.md`](backend/data/vendors/SOURCES.md). Optimisation and material files are described in [`backend/data/README.md`](backend/data/README.md). Illustrative costs and catalogue values are planning assumptions, not supplier quotes.