# Fuel Route Planner API

A Django REST API that plans cost-optimal fuel stops for a road trip between
any two US locations, using real truck-stop price data and free routing services.

## Architecture

```
POST /api/v1/route/   →  Geocode (Nominatim) → Route (OSRM, 1 call) →
                         Match stations → Optimise stops → Cache → Response
GET  /api/v1/route/{id}/map/  →  Interactive Folium HTML map
```

**Tech choices**
| Concern | Choice | Reason |
|---|---|---|
| Routing | OSRM public demo | Free, no key, GeoJSON output, 1 call |
| Geocoding (bulk) | Nominatim + RateLimiter | Free, respects 1 req/s policy |
| Geocoding (request) | Nominatim | Same, 2 calls per uncached route |
| Map | Folium | Pure Python, no JS build step |
| DB | SQLite (dev) / Postgres (prod) | Configurable via `DATABASE_URL` |
| Cache | `RouteResult` model | Exact string key; O(1) DB lookup |

---

## Quick Start (Windows)

> **All commands must be run from the project root** (`fuel_route/`) **with the virtual environment active.**
> You will know it is active when you see `(.venv)` at the start of your prompt.

### Step 1 — Create & activate virtual environment

```powershell
cd D:\native\fuel_route_final\fuel_route
python -m venv .venv
.\.venv\Scripts\activate
```

> ⚠️ **Every time you open a new terminal**, run `.\.venv\Scripts\activate` before any `python` command.

### Step 2 — Install dependencies

```powershell
pip install -r requirements.txt
```

### Step 3 — Configure environment

```powershell
copy .env.example .env
```

Open `.env` and set a `SECRET_KEY`. You can generate one with:
```powershell
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Also update `NOMINATIM_USER_AGENT` in `fuel_route/settings.py` with your real email:
```python
NOMINATIM_USER_AGENT = "fuel-route-spotter-assignment/1.0 (your@email.com)"
```

### Step 4 — Migrate database

```powershell
python manage.py migrate
```

### Step 5 — Load fuel station data

```powershell
# Load all 6,626 US truck-stop stations from the CSV (fast, ~5 seconds):
python manage.py load_fuel_data --csv "fuel-prices-for-be-assessment.csv"

# Geocode stations so they have coordinates (quick demo — 200 cities, ~4 min):
python manage.py load_fuel_data --geocode --limit 200

# To geocode ALL cities for full coverage (one-time, ~70 min):
python manage.py load_fuel_data --geocode
```

### Step 6 — Start the server

```powershell
python manage.py runserver
```

The API is now live at `http://127.0.0.1:8000/`.

---

## Using the API

### Create a Route

**PowerShell:**
```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/route/" `
  -ContentType "application/json" `
  -Body '{"start": "Dallas, TX", "end": "Oklahoma City, OK"}'
```

**curl / Postman:**
```bash
curl -X POST http://127.0.0.1:8000/api/v1/route/ \
  -H "Content-Type: application/json" \
  -d '{"start": "Dallas, TX", "end": "Oklahoma City, OK"}'
```

**Response:**
```json
{
  "route_id": "fd4fd429-98bf-4abe-9b16-7ce1bf34cd1d",
  "start": "dallas, tx",
  "end": "oklahoma city, ok",
  "total_distance_miles": 205.6,
  "total_duration_hours": 3.7,
  "total_fuel_cost_usd": 62.40,
  "total_gallons_purchased": 18.5,
  "fuel_stops_count": 1,
  "fuel_stops": [
    {
      "stop_number": 1,
      "name": "PILOT TRAVEL CENTER #347",
      "city": "Ardmore",
      "state": "OK",
      "price_per_gallon": 3.374,
      "gallons_purchased": 18.5,
      "cost_at_stop": 62.40
    }
  ],
  "map_url": "http://127.0.0.1:8000/api/v1/route/fd4fd429-98bf-4abe-9b16-7ce1bf34cd1d/map/",
  "cached": false
}
```

### View the Interactive Map

Copy the `route_id` from the response and open this URL in your browser:

```
http://127.0.0.1:8000/api/v1/route/fd4fd429-98bf-4abe-9b16-7ce1bf34cd1d/map/
```

The map shows:
- 🔵 Blue polyline = full driving route
- 🟠 Orange pins = fuel stops (click for price/purchase details)
- 🟢 / 🔴 Green/red markers = start / end
- Info panel = total cost + stop count

---

## API Reference

### `POST /api/v1/route/`

**Body**
```json
{ "start": "New York, NY", "end": "Los Angeles, CA" }
```

**Error responses**

| Status | `error` field | Cause |
|---|---|---|
| 400 | (DRF validation) | Missing/invalid fields, same start/end |
| 422 | `location_not_found` | Nominatim can't resolve a location |
| 422 | `no_stations_found` | No geocoded stations along route (run `--geocode`) |
| 422 | `invalid_route` | Gap > 500 miles with no stations |
| 502 | `routing_service_unavailable` | OSRM unreachable |

---

### `GET /api/v1/route/{route_id}/map/`

Returns a self-contained HTML page with an interactive Leaflet/Folium map.

---

## Testing

```powershell
python manage.py test tests                     # all 39 tests
python manage.py test tests.test_optimizer      # 8 pure-logic unit tests
python manage.py test tests.test_route_matcher  # 10 geometry tests
python manage.py test tests.test_api            # 21 API integration tests
```

---

## Configuration (`.env`)

| Variable | Default | Description |
|---|---|---|
| `SECRET_KEY` | *(required)* | Django secret key |
| `DEBUG` | `True` | Set `False` in production |
| `DATABASE_URL` | SQLite | e.g. `postgres://user:pass@host/db` |
| `ROUTE_BUFFER_MILES` | `5.0` | How close a station must be to the route |
| `TANK_RANGE_MILES` | `500.0` | Vehicle max range on full tank |
| `MPG` | `10.0` | Vehicle fuel efficiency |

---

## Production notes

- Replace `OSRM_BASE_URL` with a self-hosted OSRM instance to avoid rate limits on the public demo server.
- Run `load_fuel_data --geocode` as a one-time setup job; re-run whenever the CSV is refreshed.
- Add `ALLOWED_HOSTS`, a real `SECRET_KEY`, and `DEBUG=False` before deploying.
- The `RouteResult.map_html` field can be large (~500KB) — consider storing it in S3 / object storage and serving via a CDN for high traffic.
