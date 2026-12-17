# Namma Kural

**See a Problem. Report It. Track the Solution.**

An AI-powered public problem reporting & resolution **prototype** for citizens and
local authorities. Pilot area: **Sholinganallur, Chennai, Tamil Nadu, India**
(Greater Chennai Corporation — Zone XV, Sholinganallur).

> ⚠️ **Prototype disclaimer.** This is a working demo, not a live government service.
> Routing is **Demo Routing** to a **Suggested Authority** — complaints are *not*
> delivered to any government department. Seeded records are labelled **Demo Record**.
> Namma Kural is not affiliated with or endorsed by the Government of Tamil Nadu or
> the Greater Chennai Corporation. No fake government logos, ward numbers, phone
> numbers or statistics are asserted as official.

---

## Demo flow

Citizen → capture/upload image → browser GPS permission → latitude/longitude →
live map marker → AI analysis (category + severity) → editable complaint form →
complaint ID `NS-2026-0001` → stored in DB → appears on authority dashboard &
live map → authority updates status → citizen tracks the resolution timeline.

### Volunteer complaint workflow

An administrator can assign a complaint to an active, identity-verified volunteer
from the authority dashboard. Volunteers sign in with their existing account and
land on their assigned-complaints dashboard; they cannot browse or update other
complaints. For an assigned case, the volunteer opens the repair page, describes
the work, and uploads an after-repair photo to mark it resolved.

The volunteer dashboard calculates a task-count level from non-demo assigned
complaints that the volunteer resolved and recorded with repair evidence.
Levels 1–4 progress in five-complaint steps; level 5 requires 20 qualifying
complaints. This count does not judge repair quality. Its government-posting
badge means eligibility for consideration only; it is not an official rating
or a promise of a posting. Any actual appointment or posting is decided by the
relevant government authority.

### Community priority voting and unresolved repairs

The **Priorities** page lists open, non-demo complaints by locality. Signed-in
residents can cast one vote per locality; voting for another complaint in that
locality moves their vote. Complaint totals determine the list order, with
severity and submission time used to break ties.

After repair evidence is submitted, the complaint owner can report whether the
problem remains. A “not solved” response immediately reopens the complaint as
**In Progress**, stores the resident’s note, and flags it at the top of the
authority dashboard for follow-up. The flag clears when new repair evidence is
submitted.

Signed-in reporters can use **My Dashboard** to see how many complaints are
linked to their account, which repairs they confirmed as complete, which need
their feedback, and any issue they reported as still unresolved. A newly filed
anonymous report can be linked later by creating an account with the same
mobile number or email used on the report.

---

## Tech stack

| Layer    | Technology |
|----------|------------|
| Frontend | HTML5, CSS3, vanilla JavaScript; React + Leaflet for Chennai Traffic Pulse |
| Maps     | Leaflet.js + OpenStreetMap (Nominatim for reverse geocoding) |
| Charts   | Chart.js |
| Backend  | Python, FastAPI (REST API) |
| Database | **MySQL** (target). SQLAlchemy falls back to **SQLite** so the demo runs with no DB server. |
| AI       | Modular service. Default = clearly-labelled **Prototype AI Analysis**. A real **YOLO/OpenCV** model can be connected (`AI_MODE=yolo`). |

---

## Project structure

```
nammaseolution/
├── frontend/
│   ├── index.html  report.html  track.html  map.html
│   ├── dashboard.html  analytics.html  admin.html  data-sources.html
│   ├── assets/logo.svg
│   ├── css/style.css
│   ├── vendor/                  # Leaflet + Chart.js, vendored so pages load offline
│   ├── uploads/                 # stored complaint images
│   └── js/  api.js  i18n.js  app.js  gps.js  map.js
│            report.js  tracking.js  dashboard.js  analytics.js  admin.js
├── backend/
│   ├── main.py  database.py  models.py  schemas.py  config.py
│   ├── reference_data.py  seed.py
│   ├── routes/  complaints.py  ai.py  analytics.py  location.py  admin.py  tiles.py
│   └── services/  ai_service.py  location_service.py  routing_service.py
├── tools/                       # offline setup helpers (vendor assets, tile cache)
├── tile_cache/                  # cached map tiles for offline use (created at runtime)
├── ai/model/                    # drop a trained best.pt here for YOLO mode
├── database/schema.sql          # MySQL schema
├── requirements.txt
└── README.md
```

---

## Quick start

### 1. Install dependencies
```bash
cd nammaseolution
pip install -r requirements.txt
```

### 2. Configure (optional)
```bash
cp backend/.env.example backend/.env
```
By default `USE_SQLITE_FALLBACK=1`, so the app runs immediately on a local SQLite
file — no MySQL required for the demo.

### 3. Run the backend
```bash
cd backend
uvicorn main:app --reload --port 8000
```
The backend API runs on port `8000`. The Vite frontend below runs on port
`5173` and proxies `/api` requests to this backend.

### Chennai Traffic Pulse

The **Chennai Traffic Pulse** link in the shared site navigation opens the
traffic dashboard inside Namma Kural's existing header, navigation, and footer.
Start the traffic model API on port `8001`, then build and serve all Namma Kural
frontend pages from the included traffic project's Vite server:

```bash
cd "../traffic congestion/traffic congestion/web"
npm install
npm run build
npm run dev
```

The build writes the integrated Traffic Pulse page and assets into
`namkura/frontend/`. Vite serves the entire frontend at **http://127.0.0.1:5173**.
Start the traffic model API from the traffic project root in another terminal:

```bash
cd "../traffic congestion/traffic congestion"
python -m pip install -r requirements.txt
python -m uvicorn api.main:app --host 127.0.0.1 --port 8001
```

Namma Kural proxies dashboard requests at `/api/traffic`. Set
`TRAFFIC_API_BASE_URL` if the traffic API runs at a different address. The
default traffic data and forecasts are simulated, as identified on the page.

> GPS and camera require a **secure context**. `http://localhost` qualifies, so the
> report flow works locally. On a LAN/phone, serve over HTTPS.

### Email and SMS receipts (optional)

Real messages require provider accounts and credentials; the app never pretends a
message was sent. Configure these values in `backend/.env`, then restart the
backend. Do not commit credentials.

- **Gmail:** set `EMAIL_ENABLED=true`, `SMTP_HOST=smtp.gmail.com`,
  `SMTP_PORT=587`, `SMTP_USE_TLS=true`, `SMTP_USERNAME` and `MAIL_FROM` to your
  Gmail address, and `SMTP_PASSWORD` to a Google App Password (not your normal
  account password).
- **Twilio SMS:** set `SMS_ENABLED=true`, `SMS_PROVIDER=twilio`,
  `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and either `TWILIO_FROM_NUMBER`
  or `TWILIO_MESSAGING_SERVICE_SID`. Reporters must check the SMS consent box.
  Twilio trial accounts may only message verified recipient numbers.

The sender retries notifications previously marked `not_configured` after the
matching provider is configured. Check `/api/health` and the complaint tracking
page to confirm the provider accepted each message.

---

## Offline mode (no internet)

The whole app runs with no network: UI, prototype AI analysis, SQLite data, admin
login, English/தமிழ் and map pins/popups are all local. The map basemap degrades
gracefully instead of breaking:

- **UI libraries** — Leaflet and Chart.js are vendored in `frontend/vendor/`
  (no CDN needed). Re-download them with `python tools/vendor_offline_assets.py`.
- **Map tiles** — served through `/api/tiles/{z}/{x}/{y}.png`, which caches every
  tile on disk (`tile_cache/`) while online. Areas visited once keep showing real
  streets offline; never-visited areas show a neutral grid tile (pins, popups,
  pin picking and the accuracy circle keep working).
- **Pilot-area prefill** — while still online, run
  `python tools/warm_tile_cache.py` once to download the Sholinganallur area
  (zoom 13–16) into the cache for a real offline basemap.
- **Reverse geocoding** — Nominatim is skipped automatically offline; the nearest
  pilot locality from the local database is used instead (never fabricated).
- **Location capture** — on devices without GPS (e.g. offline desktops) the
  geolocation call fails fast and the manual map-pin fallback is offered.

---

## Using MySQL (production target)

1. Create the schema:
   ```bash
   mysql -u root -p < database/schema.sql
   ```
2. Point the app at MySQL and disable the fallback in `backend/.env`:
   ```
   DATABASE_URL=mysql+pymysql://user:password@localhost:3306/nammaseolution?charset=utf8mb4
   USE_SQLITE_FALLBACK=0
   ```
3. Restart the server. Tables are created automatically and reference data is seeded.

---

## REST API

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET  | `/api/health` | Service, DB backend, AI mode |
| POST | `/api/ai/analyze` | Analyze an uploaded image (multipart `file`, optional `hint`) |
| POST | `/api/upload/image` | Store an image, return its URL |
| GET  | `/api/location/reverse?lat=&lon=` | Reverse geocode (Nominatim + offline locality) |
| GET  | `/api/location/search?q=` | Search a place with Nominatim for the route planner |
| GET  | `/api/tiles/{z}/{x}/{y}.png` | Offline-cached OpenStreetMap tiles for the live map |
| GET  | `/api/route-planner/hazards` | Public-safe active road complaints and recent hazard reports |
| POST | `/api/route-planner/hazards` | Add a short-lived, unverified hazard pointer in the pilot area |
| GET/POST | `/api/traffic/{health,places,predict,route,forecast,metrics}` | Proxied Chennai Traffic Pulse API |
| POST | `/api/complaints` | Create a complaint |
| GET  | `/api/complaints` | List (filters: category, severity, status, locality, q) |
| GET  | `/api/complaints/map` | Public-safe map markers |
| GET  | `/api/complaints/road-quality?locality=` | Report-based road quality estimates by map cell |
| GET  | `/api/complaints/road-dna?locality=` | Privacy-safe report history, repair counts and prototype risk by map cell |
| GET  | `/api/complaints/priority-areas` | Localities with open, non-demo complaints |
| GET  | `/api/complaints/priorities?locality=` | Locality complaint list and vote totals |
| POST | `/api/complaints/{code}/priority-vote` | Sign-in required; cast or move a locality vote |
| GET  | `/api/complaints/{code}` | Track a complaint by ID |
| GET  | `/api/water/availability` | Water measurements, source state and active water-report count |
| GET  | `/api/water/predictions` | Forecast availability (empty until verified history is connected) |
| GET  | `/api/water/alerts` | Locality-grouped active water reports; not a scarcity classification |
| GET  | `/api/water/consumption` | Consumption trend availability |
| GET  | `/api/water/recommendations` | General preparedness guidance |
| GET  | `/api/water/reports?locality=` | Public-safe active water complaints for the map |
| GET  | `/api/jobs` | Public verified local job search with locality/type/mode filters |
| GET/PUT | `/api/jobs/profile` | Signed-in job-seeker private preferences; staff-only visibility |
| POST | `/api/admin/jobs` | Staff publishes a government-verified local opening |
| GET  | `/api/admin/jobs/profiles` | Staff-only private job-seeker profile directory |
| POST | `/api/admin/jobs/profiles/{id}/verify` | Staff verifies a job-seeker profile |
| PUT  | `/api/complaints/{code}/status` | Authority status update (reject requires a remark) |
| GET  | `/api/complaints/admin/{code}` | Authorized detail incl. citizen contact |
| POST | `/api/repair/{code}/evidence/{evidence_id}/ocr` | Authorized, on-demand English/Tamil OCR of before/after repair photos; review aid only |
| POST | `/api/repair/{code}/feedback` | Complaint owner confirms repair or reports the issue remains |
| GET  | `/api/analytics` | Computed analytics, hotspots, recurring problems |
| GET/POST/PUT/DELETE | `/api/admin/departments` | Configurable routing |
| GET/POST/PUT/DELETE | `/api/admin/locations` | Locality / zone / ward reference |
| GET  | `/api/admin/complaints` | Admin complaint list |

---

## Key behaviours

- **Real GPS** via `navigator.geolocation` — coordinates are never faked. On denial
  or unavailability a **manual location** fallback is offered.
- **Real map** via Leaflet + OpenStreetMap; the marker is draggable and reverse
  geocoded to a readable address.
- **Prototype AI** is deterministic and clearly labelled. It makes no accuracy claim.
  Switch to `AI_MODE=yolo` with a model at `ai/model/best.pt` to connect a real one.
- **Road analysis** — report a GPS location and photo, choose/confirm pothole,
  road crack, damaged road, or waterlogging, and view active reports on the map.
  The optional 0–100 road-quality overlay groups non-demo, unresolved road-damage
  complaints into roughly 100 m cells; each active high/medium/low report subtracts
  70/60/20 points (floor 0), so a high- or medium-severity damage report appears
  red. It is a transparent prioritization estimate, not a
  measured pavement rating or a claim that the prototype visually detected damage.
- **Road DNA Analyzer** — select a mapped area to review past reports, recorded
  repairs, active-report-based current condition, and a prototype future-risk
  indicator. Risk uses recurrence and active report counts only; no weather feed
  or validated forecasting model is connected.
- **Repair-photo OCR** — an authorized reviewer can request local Tesseract OCR
  for the current before/after repair photos in English and Tamil. Results are
  not persisted and are advisory only; they do not establish authenticity or
  change a complaint's status. Install Tesseract with `eng` and `tam` language
  data on the backend host. `TESSERACT_CMD` and `TESSDATA_DIR` can be set in
  the backend environment; the app never downloads or sends photos to a
  third-party OCR service.
- **Local Jobs** — visitors can search government-verified local openings
  without signing in or sharing personal details. Signed-in job seekers may
  optionally save private preferred areas, skills and experience; only
  government staff can view and verify those profiles. Staff publish openings
  through the authority-only Local Jobs page. No job or profile is shown as
  verified unless the backend records that verification.
- Five current Chennai vacancies are bundled as source-linked listings:
  California Software, Four Points by Sheraton, Weaver India, Park Hyatt
  Chennai and URC Construction. Run `python -m scripts.seed_real_jobs` from
  the backend directory after creating the administrator account; the script
  is idempotent and preserves existing listings.
- **Water Intelligence** — the responsive water module reuses the shared
  navigation, Leaflet map, Water complaint category, complaint database and
  public complaint tracking. It imports the CC0 Kaggle Chennai Water
  Management dataset (2004–2020) for reservoir storage and rainfall, and
  clearly labels those observations as historical. A simple 30-day linear
  trend projection is shown for 7 and 15 days without a confidence score or a
  claim of live prediction accuracy. Groundwater and consumption data remain
  unavailable. Citizen reports are displayed separately and do not set the
  reservoir alert level.
- **Safer Route Planner** — enter or GPS-select a starting point and destination.
  Place-name searches use OpenStreetMap Nominatim; route coordinates are sent to
  the public OSRM routing service after the user requests routes. OSRM-provided
  driving alternatives show distance and estimated time (not live-traffic
  estimates); the option with the fewest nearby reports is highlighted when one
  is available. Red markers show active non-demo road complaints, recent active
  road-obstruction reports, and unverified community pointers within 75 m of a
  returned route. Complaint age is shown; community pointers expire from public
  results after 12 hours. Community pointers are rate-limited and limited to
  the Sholinganallur pilot bounds. Report data can be stale or incomplete, and
  the suggested route is not a safety guarantee or verified traffic feed.
- **Severity** High / Medium / Low with a transparent "Why this priority?" reason.
- **Privacy** — public views and the map never expose citizen name/mobile/email.
  Only the authorized admin detail view shows contact info.
- **Analytics** figures are computed from real stored records (never invented).
- **Offline drafts** — an unfinished report is kept in `localStorage`; the UI shows
  "Ready to submit" when the connection returns.
- **Multilingual** — English and தமிழ், with all UI strings in `frontend/js/i18n.js`
  so more Indian languages can be added later.
- **Voice assistant** — available throughout the site in the selected language.
  Turn on **Voice guidance** in the assistant to hear navigation destinations,
  page headings, clicked controls, and tapped page content. The preference is
  remembered across pages and can be switched off in the assistant. Microphone
  access requires a supported browser and a secure origin (`localhost`
  or HTTPS); allow microphone permission. Spoken output uses the browser's
  speech engine and requires an installed voice for clear speech in that language.
  Browser speech recognition may process microphone audio through its online
  speech service; an unavailable service or internet connection prevents voice
  input, and the assistant displays a specific error. Recognized questions are
  sent to the site's assistant.

---

## Data sources

See the in-app **Data Sources** page (`frontend/data-sources.html`):

- Greater Chennai Corporation — https://www.chennaicorporation.gov.in/
- Chennai District Administration — https://chennai.nic.in/
- OpenStreetMap — https://www.openstreetmap.org/
- OpenStreetMap Nominatim — https://nominatim.openstreetmap.org/
