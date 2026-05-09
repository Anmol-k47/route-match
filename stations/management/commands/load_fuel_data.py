"""
Management command: load_fuel_data

Usage:
    python manage.py load_fuel_data --csv path/to/fuel-prices.csv
    python manage.py load_fuel_data --csv path/to/fuel-prices.csv --geocode
    python manage.py load_fuel_data --geocode --limit 200   # geocode 200 cities (demo)
    python manage.py load_fuel_data --geocode               # geocode all (~70 min, one-time)

The command is idempotent: safe to re-run. It uses update_or_create on OPIS ID.

Geocoding strategy
------------------
Rather than geocoding 6,626 stations individually, we geocode the ~3,800 unique
(city, state) combinations and apply the coordinates to all matching stations.
This is a city-centroid approximation — accurate enough for route-proximity matching
at a 5-mile buffer.

Nominatim rate limit: 1 req/s per their fair-use policy. At ~3,800 cities this
takes roughly 65–70 minutes. Use --limit N for a quick smoke-test (e.g. --limit 100).
"""

import csv
import time
import logging
from collections import defaultdict
from pathlib import Path
import uuid

from django.core.management.base import BaseCommand, CommandError
from django.conf import settings
from geopy.geocoders import Nominatim
from geopy.extra.rate_limiter import RateLimiter

from stations.models import FuelStation, US_STATES

logger = logging.getLogger(__name__)

CHUNK_SIZE = 500  # bulk_update chunk size


class Command(BaseCommand):
    help = "Load fuel station data from CSV and optionally geocode them."

    def add_arguments(self, parser):
        parser.add_argument(
            "--csv",
            type=str,
            default=None,
            help="Path to fuel prices CSV file.",
        )
        parser.add_argument(
            "--geocode",
            action="store_true",
            default=False,
            help="Geocode stations that don't yet have coordinates.",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Limit number of unique cities to geocode (useful for demos).",
        )

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------

    def handle(self, *args, **options):
        csv_path = options["csv"]
        do_geocode = options["geocode"]
        limit = options["limit"]

        if csv_path:
            self._load_csv(Path(csv_path))

        if do_geocode:
            self._geocode_stations(limit=limit)

        if not csv_path and not do_geocode:
            raise CommandError("Specify --csv and/or --geocode.")

    # ------------------------------------------------------------------
    # CSV loading
    # ------------------------------------------------------------------

    def _load_csv(self, csv_path: Path) -> None:
        if not csv_path.exists():
            raise CommandError(f"File not found: {csv_path}")

        self.stdout.write(f"Loading stations from {csv_path} …")

        # Group rows by OPIS ID; keep only US stations; take min price.
        by_opis: dict[str, list[dict]] = defaultdict(list)
        skipped_foreign = 0

        with csv_path.open(newline="", encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                state = row["State"].strip()
                if state not in US_STATES:
                    skipped_foreign += 1
                    continue
                by_opis[row["OPIS Truckstop ID"].strip()].append(row)

        self.stdout.write(
            f"  {len(by_opis):,} unique US stations "
            f"({skipped_foreign:,} foreign entries skipped)"
        )

        created = updated = 0
        objs_to_create: list[FuelStation] = []
        objs_to_update: list[FuelStation] = []

        existing_ids = set(
            FuelStation.objects.values_list("opis_id", flat=True)
        )

        for opis_id_str, rows in by_opis.items():
            try:
                opis_id = int(opis_id_str)
            except ValueError:
                continue

            # Deduplicate: keep the row with the lowest retail price.
            best = min(rows, key=lambda r: float(r["Retail Price"]))

            rack_id = None
            if best["Rack ID"].strip().isdigit():
                rack_id = int(best["Rack ID"])

            defaults = dict(
                name=best["Truckstop Name"].strip()[:255],
                address=best["Address"].strip()[:400],
                city=best["City"].strip()[:120],
                state=best["State"].strip(),
                rack_id=rack_id,
                retail_price=round(float(best["Retail Price"]), 5),
            )

            if opis_id in existing_ids:
                # Update in bulk later
                station = FuelStation(opis_id=opis_id, **defaults)
                objs_to_update.append(station)
                updated += 1
            else:
                objs_to_create.append(FuelStation(opis_id=opis_id, **defaults))
                created += 1

        # Bulk create
        if objs_to_create:
            FuelStation.objects.bulk_create(objs_to_create, batch_size=CHUNK_SIZE)

        # Bulk update (price/name can change between runs)
        update_fields = ["name", "address", "city", "state", "rack_id", "retail_price"]
        if objs_to_update:
            FuelStation.objects.bulk_update(
                objs_to_update, update_fields, batch_size=CHUNK_SIZE
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"  ✓ Created {created:,}, updated {updated:,} stations."
            )
        )

    # ------------------------------------------------------------------
    # Geocoding
    # ------------------------------------------------------------------

    def _geocode_stations(self, limit: int | None = None) -> None:
        """Geocode unresolved stations using Nominatim (city-centroid level)."""
        ungeooded_qs = FuelStation.objects.filter(geocoded=False)
        total_ungeocoded = ungeooded_qs.count()

        if total_ungeocoded == 0:
            self.stdout.write("All stations already geocoded. Nothing to do.")
            return

        self.stdout.write(
            f"Geocoding {total_ungeocoded:,} ungeocoded stations …"
        )

        # Collect unique (city, state) pairs to minimise API calls.
        unique_locations: dict[tuple[str, str], dict | None] = {}
        for city, state in (
            ungeooded_qs.values_list("city", "state").distinct()
        ):
            unique_locations[(city.strip(), state.strip())] = None

        if limit:
            # Slice dict for quick demos
            unique_locations = dict(list(unique_locations.items())[:limit])

        self.stdout.write(
            f"  Geocoding {len(unique_locations):,} unique city+state combos "
            f"(≈{len(unique_locations) * 1.1 / 60:.0f} min at 1 req/s) …"
        )

        user_agent = f"{settings.NOMINATIM_USER_AGENT}-{uuid.uuid4().hex[:8]}"
        geocoder = Nominatim(user_agent=user_agent, timeout=10)
        geocode = RateLimiter(geocoder.geocode, min_delay_seconds=1.1, error_wait_seconds=5)

        geocoded_count = 0
        for (city, state), _ in unique_locations.items():
            query = f"{city}, {state}, USA"
            try:
                location = geocode(query, country_codes="us", exactly_one=True, timeout=10)
                if location:
                    unique_locations[(city, state)] = {
                        "lat": location.latitude,
                        "lon": location.longitude,
                    }
                    geocoded_count += 1
                else:
                    logger.warning("Geocode miss: %s", query)
            except Exception as exc:
                logger.error("Geocode error for %s: %s", query, exc)

        self.stdout.write(
            f"  Resolved {geocoded_count:,}/{len(unique_locations):,} locations."
        )

        # Apply coordinates to matching stations in bulk.
        stations_to_update: list[FuelStation] = []
        qs_to_update = ungeooded_qs.filter(
            city__in=[k[0] for k in unique_locations],
            state__in=[k[1] for k in unique_locations],
        )

        for station in qs_to_update.iterator(chunk_size=500):
            coords = unique_locations.get(
                (station.city.strip(), station.state.strip())
            )
            if coords:
                station.latitude = coords["lat"]
                station.longitude = coords["lon"]
                station.geocoded = True
                stations_to_update.append(station)

        FuelStation.objects.bulk_update(
            stations_to_update,
            ["latitude", "longitude", "geocoded"],
            batch_size=CHUNK_SIZE,
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"  ✓ Updated coordinates for {len(stations_to_update):,} stations."
            )
        )
