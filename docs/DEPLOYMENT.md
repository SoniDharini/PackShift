# Deploying PackShift (frontend, backend, Groq)

## CI (continuous integration)

GitHub Actions workflow: [`.github/workflows/ci.yml`](../.github/workflows/ci.yml)

| Job | When | What it runs |
| --- | --- | --- |
| **Backend tests** | Every push to `main` and every pull request | `pip install -r backend/requirements.txt` → `pytest` |
| **Frontend lint, test, and build** | Same | `npm ci` → `npm run lint` → `npm test` → `npm run build` |

No Groq API key is used in CI. Backend tests mock Groq and live research.

**Local check (same as CI):**

```powershell
cd backend
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pytest -q

cd ..\frontend
npm ci
npm run lint
npm test
npm run build
```

## CD (continuous deployment)

Deployment is defined in [`render.yaml`](../render.yaml) (Render Blueprint).

| Service | Type | Deploy trigger |
| --- | --- | --- |
| `packshift-api` | Python web (`backend/`) | After CI **checks pass** on `main`; only when `backend/**` or `render.yaml` changes |
| `packshift-web` | Static site (`frontend/dist`) | Same; only when `frontend/**` or `render.yaml` changes |

**One-time Render setup:**

1. Push the repo to GitHub (or connect Origin/Git host Render supports).
2. In [Render](https://render.com) → **Blueprints** → connect the repo and apply `render.yaml`.
3. When prompted, set **`GROQ_API_KEY`** as a **secret** on `packshift-api` (never commit it).
4. Set **`PACKSHIFT_CORS_ORIGINS`** if your static URL differs from `https://packshift-web.onrender.com`.
5. Frontend build picks up **`VITE_API_BASE`** from the API service URL automatically via the blueprint.

After CI is green on `main`, Render deploys both services when their path filters match.

---

## Groq API: safe setup after an account issue

PackShift uses Groq in two ways:

1. **Planning suggestions** (`GROQ_BROWSER_SEARCH_ENABLED=false`) — structured JSON, no browser tool. Lower risk and lower cost.
2. **Live material research** (`GROQ_BROWSER_SEARCH_ENABLED=true`) — uses Groq **`browser_search`** on supported models (e.g. `openai/gpt-oss-20b`). This is powerful and easier to misuse; treat it as optional until you are confident in limits and billing.

Official references (read before turning research on in production):

- [Groq Services Agreement](https://console.groq.com/docs/legal/services-agreement/)
- [Acceptable Use & Responsible AI Policy](https://console.groq.com/docs/legal/ai-policy)
- [Browser Search docs](https://console.groq.com/docs/browser-search)

### What often leads to suspension (avoid these)

| Risk | What to do instead |
| --- | --- |
| API key in git, screenshots, or client-side code | Key **only** in `backend/.env` (gitignored) and Render **secret** env vars |
| Multiple free accounts to bypass limits | **One org, one Groq account**; use billing/limits Groq publishes |
| High-volume or scripted hammering of the API | Use `GROQ_MAX_REQUESTS_PER_HOUR` (Render default **30**); cache is built in (15 min) |
| Automated browsing that ignores site rules or overloads third-party sites | Enable browser search only when needed; PackShift caps searches in prompts and verifies public URLs |
| Running load tests against Groq from CI or bots | CI **never** calls Groq; load-test your API with Groq **disabled** |
| Sharing keys across public demos | Rotate keys; use separate keys per environment if Groq allows |

If Groq suspended your account before, **create a new key only after** you have read the AUP, lowered limits, and (recommended) started with browser search **off**.

### Recommended rollout (production)

**Phase 1 — Ship without live web research (safest)**

On `packshift-api` (Render env or `backend/.env`):

```env
GROQ_ENABLED=true
GROQ_API_KEY=<your-secret-key>
GROQ_MODEL=openai/gpt-oss-20b
GROQ_BROWSER_SEARCH_ENABLED=false
GROQ_MAX_REQUESTS_PER_HOUR=30
GROQ_TIMEOUT_SECONDS=15
GROQ_MAX_COMPLETION_TOKENS=1500
GROQ_REASONING_EFFORT=low
```

- Carton math, optimisation datasets, vendor search (Ahmedabad), and rule-based fallbacks **keep working**.
- Cost/Material “live research” pages show unavailable messages until Phase 2.

**Phase 2 — Enable live research carefully**

1. Confirm you are on a Groq plan that allows your expected volume and **browser_search**.
2. Set `GROQ_BROWSER_SEARCH_ENABLED=true`.
3. Keep `GROQ_MAX_REQUESTS_PER_HOUR` low (e.g. **20–30** per server instance).
4. Watch [Groq Console](https://console.groq.com) usage and logs after deploy.
5. If you see **429** or auth errors, do not retry in a loop; PackShift already backs off once and then falls back.

**Phase 3 — Local development**

Copy `backend/.env.example` → `backend/.env`. Prefer `GROQ_BROWSER_SEARCH_ENABLED=false` locally unless you are testing research. Never enable GitHub Actions secrets for Groq unless you add a dedicated, rate-limited staging workflow (not included today).

### How PackShift limits Groq load

- **Hourly cap** per API instance: `GROQ_MAX_REQUESTS_PER_HOUR` (file: `backend/services/groq_service.py`).
- **Response cache** (~15 minutes) for identical planning payloads.
- **Duplicate in-flight** research deduplicated in `web_research_service.py`.
- **`max_retries=0`** on the Groq client; at most one short retry on rate limit.
- **Fallback** to rule-based copy when Groq fails — the app does not crash.

### Key rotation

If a key was ever pasted into chat, email, or a public repo:

1. Revoke it in Groq Console.
2. Create a new key.
3. Update Render `GROQ_API_KEY` only (and local `backend/.env`).

---

## Frontend ↔ backend URLs

| Environment | Frontend | API |
| --- | --- | --- |
| Local | `npm run dev` → `http://localhost:5173` | `uvicorn` on `http://127.0.0.1:8000`; Vite proxies `/api` |
| Render | `packshift-web` static URL | `packshift-api` URL via `VITE_API_BASE` at build time |

If the UI shows network errors, check `/health` on the API and CORS (`PACKSHIFT_CORS_ORIGINS`).