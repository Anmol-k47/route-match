#!/usr/bin/env bash
# =============================================================================
# Fuel Route Planner — One-shot setup script
# Run:  bash setup.sh /path/to/fuel-prices-for-be-assessment.csv
# =============================================================================
set -e

CSV_PATH="${1:-}"

echo ""
echo "╔══════════════════════════════════════════╗"
echo "║    Fuel Route Planner — Setup Script     ║"
echo "╚══════════════════════════════════════════╝"
echo ""

# ── 1. Python version check ─────────────────────────────────────────────────
PYTHON=$(command -v python3 || command -v python)
PY_VERSION=$($PYTHON --version 2>&1 | awk '{print $2}')
echo "✓ Using Python $PY_VERSION  ($PYTHON)"

# ── 2. Virtual environment ───────────────────────────────────────────────────
if [ ! -d ".venv" ]; then
    echo "→ Creating virtual environment…"
    $PYTHON -m venv .venv
fi
source .venv/bin/activate
echo "✓ Virtual environment active"

# ── 3. Dependencies ──────────────────────────────────────────────────────────
echo "→ Installing dependencies…"
pip install -q --upgrade pip
pip install -q -r requirements.txt
echo "✓ Dependencies installed"

# ── 4. Environment file ──────────────────────────────────────────────────────
if [ ! -f ".env" ]; then
    cp .env.example .env
    # Generate a random secret key
    SECRET=$(python -c "import secrets; print(secrets.token_urlsafe(50))")
    if [[ "$OSTYPE" == "darwin"* ]]; then
        sed -i '' "s/your-secret-key-here-change-in-production/$SECRET/" .env
    else
        sed -i "s/your-secret-key-here-change-in-production/$SECRET/" .env
    fi
    echo "✓ .env created with generated SECRET_KEY"
else
    echo "✓ .env already exists, skipping"
fi

# ── 5. Database migrations ───────────────────────────────────────────────────
echo "→ Running migrations…"
python manage.py migrate --run-syncdb -v 0
echo "✓ Database ready"

# ── 6. Load fuel station data ────────────────────────────────────────────────
if [ -n "$CSV_PATH" ]; then
    if [ -f "$CSV_PATH" ]; then
        echo "→ Loading fuel station data from: $CSV_PATH"
        python manage.py load_fuel_data --csv "$CSV_PATH"
        echo ""
        echo "→ Geocoding stations (200 cities for quick demo — takes ~4 min)…"
        echo "   To geocode ALL cities later: python manage.py load_fuel_data --geocode"
        python manage.py load_fuel_data --geocode --limit 200
    else
        echo "⚠  CSV not found at: $CSV_PATH — skipping data load"
        echo "   Run manually: python manage.py load_fuel_data --csv <path>"
    fi
else
    echo "⚠  No CSV path provided — skipping data load"
    echo "   Run: python manage.py load_fuel_data --csv <path/to/fuel-prices.csv>"
fi

# ── 7. Run tests ─────────────────────────────────────────────────────────────
echo ""
echo "→ Running test suite…"
python manage.py test tests --verbosity=1
echo ""

# ── 8. Done ──────────────────────────────────────────────────────────────────
echo "╔══════════════════════════════════════════════════════════════╗"
echo "║  Setup complete. Start the server with:                      ║"
echo "║                                                              ║"
echo "║    source .venv/bin/activate                                 ║"
echo "║    python manage.py runserver                                ║"
echo "║                                                              ║"
echo "║  API:  POST http://127.0.0.1:8000/api/v1/route/             ║"
echo "║  Map:  GET  http://127.0.0.1:8000/api/v1/route/<id>/map/    ║"
echo "╚══════════════════════════════════════════════════════════════╝"
