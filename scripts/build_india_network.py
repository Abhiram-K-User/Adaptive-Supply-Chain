"""Build the national (all-India) automotive logistics network from public data sources.

Every number in the generated seeds is either fetched from a public source at build time or taken
from a cited publication. Values with no public measurement are explicit, named model parameters
(see MODEL_PARAMETERS) and are tagged as such in the output, never presented as observations.

Sources used at build time (network access required; results are cached so rebuilds are reproducible):
  * IMF PortWatch ports database and Daily_Ports_Data (port coordinates, container vessel counts,
    90-day mean daily vessel calls)                     https://portwatch.imf.org
  * OpenStreetMap Nominatim geocoding (plant / ICD coordinates)  https://nominatim.openstreetmap.org
  * OSRM public routing engine table service (road distances)   https://router.project-osrm.org
  * ECB reference rate via Frankfurter (USD/INR)                  https://api.frankfurter.app

Output (data/seeds/):
  india_registry.json   canonical entities (scale "v2_india")
  india_graph.json      directed multigraph (ports -> ICDs -> plants)
  india_sources.json    provenance: citations, fetch timestamps, parameters, geocode cache

Run: python scripts/build_india_network.py [--offline]   (--offline reuses india_sources.json caches)
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
SEEDS = ROOT / "data" / "seeds"
UA = {"User-Agent": "ASCI-research/2.0 (university thesis; national logistics network build)"}
PW = "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services"

# --------------------------------------------------------------------------------------------
# Citations
# --------------------------------------------------------------------------------------------
CIT = {
    "WIKI_PORTS_FY26": {"title": "List of ports in India: Top 10 ports by container traffic (FY 2025-26)",
                        "url": "https://en.wikipedia.org/wiki/List_of_ports_in_India"},
    "PIB_TEU_FY26": {"title": "PIB factsheet: container traffic across Indian ports reached 25.7 million TEU in FY 2025-26",
                     "url": "https://www.pib.gov.in/FactsheetDetails.aspx?Id=151228&lang=1&reg=48"},
    "PORTWATCH": {"title": "IMF PortWatch ports database and daily port activity (AIS)",
                  "url": "https://portwatch.imf.org"},
    "MSIL_2026": {"title": "Maruti Suzuki stock-exchange intimation, 18 May 2026: capacity Gurugram 0.5M, Manesar 0.9M, "
                               "Hansalpur 0.75M, Kharkhoda 0.5M units/year",
                  "url": "https://nse-bse-announcements.s3.ap-south-1.amazonaws.com/maruti/MARUTI_18052026102031_STxIntimation_Kharkhoda_18May2026.pdf"},
    "WIKI_HYUNDAI": {"title": "Hyundai Motor India: Irungattukottai plant capacity 850,000 vehicles/year",
                     "url": "https://en.wikipedia.org/wiki/Hyundai_Motor_India"},
    "WIKI_KIA": {"title": "Kia India: Penukonda plant capable of 300,000 vehicles/year",
                 "url": "https://en.wikipedia.org/wiki/Kia_India"},
    "WIKI_TOYOTA": {"title": "Toyota Kirloskar Motor: Bidadi plants, total capacity 320,000 vehicles/year",
                    "url": "https://en.wikipedia.org/wiki/Toyota_Kirloskar_Motor"},
    "WIKI_RNAIPL": {"title": "Renault Nissan Automotive India: Oragadam plant capacity 480,000 vehicles/year",
                    "url": "https://en.wikipedia.org/wiki/Renault_Nissan_Automotive_India"},
    "WIKI_SANAND": {"title": "Sanand: Tata Motors plant 250,000 cars/year (phase 1); former Ford plant 240,000 cars/year",
                    "url": "https://en.wikipedia.org/wiki/Sanand"},
    "WIKI_TATA": {"title": "Tata Motors: Dharwad plant capacity 90,000 units/year",
                  "url": "https://en.wikipedia.org/wiki/Tata_Motors"},
    "WIKI_SKODA": {"title": "Skoda Auto Volkswagen India: Chakan 255,000 vehicles/year; Aurangabad 60,000 vehicles/year",
                   "url": "https://en.wikipedia.org/wiki/%C5%A0koda_Auto_Volkswagen_India"},
    "WIKI_STELLANTIS": {"title": "Stellantis India: Ranjangaon installed capacity 160,000 vehicles/year (2026)",
                        "url": "https://en.wikipedia.org/wiki/Stellantis_India"},
    "WIKI_MG": {"title": "JSW MG Motor India: Halol plant capacity 80,000 units/year",
                "url": "https://en.wikipedia.org/wiki/JSW_MG_Motor_India"},
    "IRC64": {"title": "IRC:64-1990 Guidelines for Capacity of Roads in Rural Areas: four-lane divided carriageway with "
                       "paved shoulders 40,000 PCU/day (para 11.2); truck-trailer PCU factor 4.5 (Table 1)",
              "url": "http://law.resource.org.s3.amazonaws.com/pub/in/bis/irc/irc.gov.in.064.1990.pdf"},
    "TRUCK_SPEED": {"title": "Mint (2026), government study: trucks average 37-38 km/h on national highways",
                    "url": "https://www.livemint.com/industry/india-expressway-boom-freight-bottleneck-loading-unloading-delays-truck-speeds-logistics-costs-india-11780206512828.html"},
    "RAIL_SPEED": {"title": "Times of India: average freight train speed on dedicated freight corridors is over 50 km/h, "
                            "about double the conventional network",
                   "url": "https://timesofindia.indiatimes.com/india/last-leg-of-western-freight-corridor-likely-to-be-operational-by-month-end/articleshow/129280630.cms"},
    "DOUBLE_STACK": {"title": "APM Terminals Mumbai (2026): double-stack rake carries 180 TEU versus 90 TEU single-stack",
                     "url": "https://www.apmterminals.com/en/mumbai/practical-information/news/2026/260713-GTI-Opens-New-Gateway-to-Indias-Inland-Markets-with-First-Double-Stack-Rail-Operation"},
    "FREIGHT_COST": {"title": "ET Infra (FICCI-KPMG, citing DPIIT-NCAER): transport cost Rs 1.96/tonne-km by rail, "
                              "Rs 3.78/tonne-km by road",
                     "url": "https://infra.economictimes.indiatimes.com/news/railways/indian-railways-can-tap-100-mmt-annual-freight-opportunity-from-msmes-ficii-kpmg/132586787"},
    "ECB_FX": {"title": "European Central Bank USD/INR reference rate (via Frankfurter API)",
               "url": "https://api.frankfurter.app/latest?from=USD&to=INR"},
    "OSRM": {"title": "OSRM routing engine over OpenStreetMap road network (table service)",
             "url": "https://router.project-osrm.org"},
    "NOMINATIM": {"title": "OpenStreetMap Nominatim geocoder", "url": "https://nominatim.openstreetmap.org"},
}

# Parameters with no public per-entity measurement. They are model inputs, not observations.
MODEL_PARAMETERS = {
    "inbound_teu_per_vehicle": {
        "value": 0.10,
        "unit": "TEU of containerised inbound parts per vehicle produced",
        "basis": "MODEL ASSUMPTION: no public plant-level inbound container data exists. Applied uniformly to "
                 "cited installed capacity to obtain daily inbound demand."},
    "days_of_cover": {
        "value": 3.0,
        "unit": "days of inbound parts inventory at each plant",
        "basis": "MODEL ASSUMPTION: plant inventory buffers are not published; uniform value."},
    "tonnes_per_teu": {
        "value": 12.0,
        "unit": "average loaded tonnes per TEU",
        "basis": "MODEL ASSUMPTION used only to convert cited Rs/tonne-km freight costs into Rs/TEU-km."},
    "teu_per_trailer": {
        "value": 2.0,
        "unit": "TEU per container truck-trailer (one 40 ft or two 20 ft boxes)",
        "basis": "Standard container dimensions; used with IRC:64 PCU values for road capacity upper bound."},
    "rail_rakes_per_day": {
        "value": 4,
        "unit": "container rakes per day per port-ICD rail service",
        "basis": "MODEL ASSUMPTION: service frequencies per origin-destination pair are not published."},
}

# --------------------------------------------------------------------------------------------
# Curated node lists (facts with citations). Coordinates come from PortWatch or Nominatim.
# --------------------------------------------------------------------------------------------
# PortWatch portid -> (canonical id, aliases, published FY2025-26 TEU or None to derive)
PORTS: dict[str, tuple[str, list[str], float | None]] = {
    "port776": ("PORT_JNPA", ["JNPA", "JNPT", "Nhava Sheva", "Jawaharlal Nehru Port", "Mumbai port", "Navi Mumbai port"], 8.17e6),
    "port777": ("PORT_MUNDRA", ["Mundra", "Mundra Port", "Adani Mundra"], 8.5e6),
    "port540": ("PORT_DEENDAYAL", ["Deendayal Port", "Kandla", "Kandla Port", "Deendayal"], 0.62e6),
    "port1367": ("PORT_VISAKHAPATNAM", ["Visakhapatnam Port", "Vizag port", "Visakhapatnam", "Vizag"], None),
    "port235": ("PORT_CHENNAI", ["Chennai Port", "Madras Port", "Chennai Port Authority", "Chennai Harbour"], 1.91e6),
    "port442": ("PORT_HALDIA", ["Haldia", "Haldia Dock", "Haldia Port"], None),
    "port207": ("PORT_KOLKATA", ["Kolkata Port", "Syama Prasad Mookerjee Port", "Kolkata Dock", "SMP Kolkata"], None),
    "port1331": ("PORT_VOC", ["Tuticorin", "Thoothukudi", "V.O. Chidambaranar Port", "VOC Port", "Tuticorin Port"], 0.8e6),
    "port2039": ("PORT_HAZIRA", ["Hazira", "Hazira Port", "Adani Hazira"], None),
    "port811": ("PORT_NEW_MANGALORE", ["New Mangalore Port", "Mangaluru port", "Panambur", "NMPA"], None),
    "port583": ("PORT_COCHIN", ["Cochin Port", "Kochi port", "Vallarpadam", "ICTT Vallarpadam", "Cochin"], 0.76e6),
    "port599": ("PORT_KRISHNAPATNAM", ["Krishnapatnam", "Krishnapatnam Port"], None),
    "port907": ("PORT_PIPAVAV", ["Pipavav", "Pipavav Port", "APM Terminals Pipavav"], 0.66e6),
    "port534": ("PORT_KAMARAJAR", ["Kamarajar Port", "Ennore", "Ennore Port", "Kamarajar"], 0.7e6),
    "port2038": ("PORT_KATTUPALLI", ["Kattupalli", "Kattupalli Port", "Adani Kattupalli"], None),
    "port2150": ("PORT_VIZHINJAM", ["Vizhinjam", "Vizhinjam Port", "Trivandrum Port", "Vizhinjam International Seaport"], 1.3e6),
}
# Kolkata (SMP) publishes one figure for its Kolkata and Haldia docks; PortWatch reports them separately.
SMP_KOLKATA_TEU = 0.96e6

ICDS: list[tuple[str, str, str, list[str], str]] = [
    # id, name, nominatim query, aliases, state
    ("ICD_TUGHLAKABAD", "ICD Tughlakabad (CONCOR)", "Tughlakabad Inland Container Depot, Delhi", ["Tughlakabad", "ICD Tughlakabad", "ICD TKD"], "Delhi"),
    ("ICD_DADRI", "ICD Dadri (CONCOR)", "Dadri, Gautam Buddha Nagar, Uttar Pradesh", ["Dadri", "ICD Dadri", "Greater Noida ICD"], "Uttar Pradesh"),
    ("ICD_GARHI_HARSARU", "ICD Garhi Harsaru (CONCOR)", "Garhi Harsaru, Gurgaon, Haryana", ["Garhi Harsaru", "ICD Garhi Harsaru", "ICD Gurgaon"], "Haryana"),
    ("ICD_KATHUWAS", "ICD Kathuwas (CONCOR)", "Inland Container Depot - ICD Kathuwas, Rajasthan", ["Kathuwas", "ICD Kathuwas", "Neemrana ICD"], "Rajasthan"),
    ("ICD_KANAKPURA", "ICD Kanakpura, Jaipur (CONCOR)", "Kanakpura, Jaipur, Rajasthan", ["Kanakpura", "ICD Jaipur"], "Rajasthan"),
    ("ICD_LUDHIANA", "ICD Dhandari Kalan, Ludhiana (CONCOR)", "Dhandari Kalan, Ludhiana, Punjab", ["Dhandari Kalan", "ICD Ludhiana", "Ludhiana ICD"], "Punjab"),
    ("ICD_MORADABAD", "ICD Moradabad (CONCOR)", "Moradabad, Uttar Pradesh", ["ICD Moradabad", "Moradabad ICD"], "Uttar Pradesh"),
    ("ICD_KHODIYAR", "ICD Khodiyar, Ahmedabad (CONCOR)", "ICD Khodiyar depot, Gandhinagar, Gujarat", ["Khodiyar", "ICD Khodiyar"], "Gujarat"),
    ("ICD_SABARMATI", "ICD Sabarmati, Ahmedabad (CONCOR)", "Sabarmati, Ahmedabad, Gujarat", ["ICD Sabarmati", "Sabarmati ICD"], "Gujarat"),
    ("ICD_TALEGAON", "ICD Talegaon, Pune (CONCOR)", "Talegaon Dabhade, Pune, Maharashtra", ["Talegaon", "ICD Talegaon", "ICD Pune"], "Maharashtra"),
    ("ICD_NAGPUR", "MMLP MIHAN, Nagpur (CONCOR)", "Mihan Multi-Modal Logistic Park, Nagpur", ["MIHAN", "ICD Nagpur", "Nagpur MMLP"], "Maharashtra"),
    ("ICD_WHITEFIELD", "ICD Whitefield, Bengaluru (CONCOR)", "Whitefield, Bengaluru, Karnataka", ["Whitefield", "ICD Whitefield", "ICD Bangalore", "ICD Bengaluru"], "Karnataka"),
    ("ICD_IRUGUR", "ICD Irugur, Coimbatore (CONCOR)", "Irugur, Coimbatore, Tamil Nadu", ["Irugur", "ICD Irugur", "ICD Coimbatore"], "Tamil Nadu"),
    ("ICD_SANATHNAGAR", "ICD Sanathnagar, Hyderabad (CONCOR)", "Sanathnagar Industrial Estate, Hyderabad", ["Sanathnagar", "ICD Sanathnagar", "ICD Hyderabad"], "Telangana"),
    ("ICD_TONDIARPET", "ICD Tondiarpet, Chennai (CONCOR)", "Tondiarpet, Chennai, Tamil Nadu", ["Tondiarpet", "ICD Tondiarpet"], "Tamil Nadu"),
]

PLANTS: list[tuple[str, str, list[str], int, str, list[str], list[str], str]] = [
    # id, name, nominatim queries (first hit wins), annual capacity, citation, aliases, oems, state
    ("PLANT_MARUTI_GURUGRAM", "Maruti Suzuki Gurugram plant", ["Maruti Suzuki India Limited, Old Palam Gurgaon Road", "Gurugram, Haryana"],
     500_000, "MSIL_2026", ["Maruti Gurugram", "Maruti Suzuki Gurgaon", "Maruti Gurgaon plant"], ["Maruti Suzuki"], "Haryana"),
    ("PLANT_MARUTI_MANESAR", "Maruti Suzuki Manesar plant", ["Maruti Suzuki Manesar"],
     900_000, "MSIL_2026", ["Maruti Manesar", "Manesar plant", "Manesar"], ["Maruti Suzuki"], "Haryana"),
    ("PLANT_MARUTI_KHARKHODA", "Maruti Suzuki Kharkhoda plant", ["IMT Kharkhoda, Sonipat", "Kharkhoda, Sonipat, Haryana"],
     500_000, "MSIL_2026", ["Maruti Kharkhoda", "Kharkhoda", "IMT Kharkhoda"], ["Maruti Suzuki"], "Haryana"),
    ("PLANT_SUZUKI_HANSALPUR", "Maruti Suzuki Hansalpur plant (Suzuki Motor Gujarat)", ["Suzuki Motor Gujarat Hansalpur"],
     750_000, "MSIL_2026", ["Hansalpur", "Suzuki Motor Gujarat", "Becharaji", "SMG"], ["Maruti Suzuki"], "Gujarat"),
    ("PLANT_HYUNDAI_CHENNAI", "Hyundai Motor India Irungattukottai plant", ["Irungattukottai, Tamil Nadu"],
     850_000, "WIKI_HYUNDAI", ["Hyundai Chennai plant", "Irungattukottai", "Hyundai Sriperumbudur", "Sriperumbudur"], ["Hyundai Motor India"], "Tamil Nadu"),
    ("PLANT_KIA_PENUKONDA", "Kia India Penukonda plant", ["Penukonda, Andhra Pradesh"],
     300_000, "WIKI_KIA", ["Kia Anantapur", "Penukonda", "Kia plant", "Anantapur"], ["Kia India"], "Andhra Pradesh"),
    ("PLANT_TOYOTA_BIDADI", "Toyota Kirloskar Motor Bidadi plants", ["Bidadi, Karnataka"],
     320_000, "WIKI_TOYOTA", ["Toyota Bidadi", "Bidadi", "Toyota Kirloskar"], ["Toyota Kirloskar Motor"], "Karnataka"),
    ("PLANT_RNAIPL_ORAGADAM", "Renault Nissan Automotive India Oragadam plant", ["SIPCOT Oragadam"],
     480_000, "WIKI_RNAIPL", ["Oragadam", "Renault Nissan Oragadam", "RNAIPL"], ["Renault", "Nissan"], "Tamil Nadu"),
    ("PLANT_TATA_SANAND", "Tata Motors Sanand plant", ["Tata Motors Sanand"],
     250_000, "WIKI_SANAND", ["Tata Sanand", "Sanand plant", "Sanand"], ["Tata Motors"], "Gujarat"),
    ("PLANT_TATA_SANAND_2", "Tata Motors Sanand-2 plant (former Ford Sanand)", ["Ford Sanand"],
     240_000, "WIKI_SANAND", ["Ford Sanand", "Sanand 2", "Tata Sanand-2"], ["Tata Motors"], "Gujarat"),
    ("PLANT_TATA_DHARWAD", "Tata Motors Dharwad plant", ["Tata Motors Dharwad"],
     90_000, "WIKI_TATA", ["Tata Dharwad", "Dharwad plant", "Dharwad"], ["Tata Motors"], "Karnataka"),
    ("PLANT_SKODA_VW_CHAKAN", "Skoda Auto Volkswagen India Chakan plant", ["Chakan, Pune, Maharashtra"],
     255_000, "WIKI_SKODA", ["Chakan", "Skoda Chakan", "Volkswagen Chakan", "Chakan plant"], ["Skoda", "Volkswagen"], "Maharashtra"),
    ("PLANT_SKODA_AURANGABAD", "Skoda Auto Volkswagen India Aurangabad plant", ["Shendra MIDC", "Shendra, Chhatrapati Sambhajinagar"],
     60_000, "WIKI_SKODA", ["Skoda Aurangabad", "Shendra", "Aurangabad plant", "Chhatrapati Sambhajinagar"], ["Skoda", "Volkswagen", "Audi"], "Maharashtra"),
    ("PLANT_STELLANTIS_RANJANGAON", "Stellantis Ranjangaon plant", ["Ranjangaon, Maharashtra"],
     160_000, "WIKI_STELLANTIS", ["Ranjangaon", "Jeep Ranjangaon", "Fiat Ranjangaon"], ["Stellantis", "Jeep"], "Maharashtra"),
    ("PLANT_MG_HALOL", "JSW MG Motor India Halol plant", ["Halol, Gujarat"],
     80_000, "WIKI_MG", ["Halol", "MG Halol", "MG Motor Halol"], ["JSW MG Motor India"], "Gujarat"),
]

# Rail services between port and ICD. Double-stack services run on the Western DFC.
RAIL_SERVICES: list[tuple[str, str, bool]] = [
    ("PORT_JNPA", "ICD_TUGHLAKABAD", True), ("PORT_JNPA", "ICD_DADRI", True), ("PORT_JNPA", "ICD_GARHI_HARSARU", True),
    ("PORT_JNPA", "ICD_KATHUWAS", True), ("PORT_JNPA", "ICD_KANAKPURA", True), ("PORT_JNPA", "ICD_LUDHIANA", True),
    ("PORT_JNPA", "ICD_KHODIYAR", True), ("PORT_JNPA", "ICD_TALEGAON", False), ("PORT_JNPA", "ICD_NAGPUR", False),
    ("PORT_MUNDRA", "ICD_TUGHLAKABAD", True), ("PORT_MUNDRA", "ICD_DADRI", True), ("PORT_MUNDRA", "ICD_GARHI_HARSARU", True),
    ("PORT_MUNDRA", "ICD_KATHUWAS", True), ("PORT_MUNDRA", "ICD_LUDHIANA", True), ("PORT_MUNDRA", "ICD_KHODIYAR", True),
    ("PORT_MUNDRA", "ICD_MORADABAD", True), ("PORT_PIPAVAV", "ICD_KATHUWAS", True), ("PORT_PIPAVAV", "ICD_DADRI", True),
    ("PORT_PIPAVAV", "ICD_SABARMATI", True), ("PORT_HAZIRA", "ICD_KHODIYAR", True), ("PORT_HAZIRA", "ICD_TUGHLAKABAD", True),
    ("PORT_CHENNAI", "ICD_WHITEFIELD", False), ("PORT_CHENNAI", "ICD_IRUGUR", False), ("PORT_CHENNAI", "ICD_SANATHNAGAR", False),
    ("PORT_KATTUPALLI", "ICD_WHITEFIELD", False), ("PORT_KAMARAJAR", "ICD_SANATHNAGAR", False),
    ("PORT_KRISHNAPATNAM", "ICD_SANATHNAGAR", False), ("PORT_VISAKHAPATNAM", "ICD_SANATHNAGAR", False),
    ("PORT_VISAKHAPATNAM", "ICD_NAGPUR", False), ("PORT_KOLKATA", "ICD_MORADABAD", False), ("PORT_HALDIA", "ICD_NAGPUR", False),
    ("PORT_COCHIN", "ICD_IRUGUR", False), ("PORT_VOC", "ICD_IRUGUR", False), ("PORT_NEW_MANGALORE", "ICD_WHITEFIELD", False),
]

PORTS_PER_PLANT = 4
ICDS_PER_PLANT = 2
PORTS_PER_ICD_ROAD = 2
MAX_ROAD_KM = 2200.0


def _get(client: httpx.Client, url: str, params: dict[str, Any] | None = None, attempts: int = 4) -> httpx.Response:
    for attempt in range(attempts):
        try:
            r = client.get(url, params=params)
            if r.status_code == 200:
                return r
            last = f"HTTP {r.status_code}: {r.text[:120]}"
        except httpx.HTTPError as exc:
            last = f"{type(exc).__name__}: {exc}"
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed: {last}")


def fetch_portwatch(client: httpx.Client) -> tuple[dict[str, dict[str, Any]], dict[str, float]]:
    rows = _get(client, f"{PW}/PortWatch_ports_database/FeatureServer/0/query",
                {"where": "ISO3='IND'", "outFields": "*", "f": "json", "returnGeometry": "false"}).json()["features"]
    ports = {f["attributes"]["portid"]: f["attributes"] for f in rows}
    since = (datetime.now(UTC) - timedelta(days=90)).strftime("%Y-%m-%d")
    means: dict[str, float] = {}
    for pid in PORTS:
        feats = _get(client, f"{PW}/Daily_Ports_Data/FeatureServer/0/query",
                     {"where": f"portid='{pid}' AND date >= timestamp '{since} 00:00:00'",
                      "outFields": "date,portcalls", "f": "json", "resultRecordCount": "200"}).json().get("features", [])
        calls = [float(f["attributes"]["portcalls"] or 0) for f in feats]
        if calls:
            means[pid] = round(sum(calls) / len(calls), 3)
    return ports, means


def geocode(client: httpx.Client, queries: list[str], cache: dict[str, Any]) -> dict[str, Any]:
    for q in queries:
        if q in cache:
            if cache[q]:
                return cache[q]
            continue
        r = _get(client, "https://nominatim.openstreetmap.org/search", {"q": f"{q}, India", "format": "jsonv2", "limit": 1})
        time.sleep(1.1)  # Nominatim usage policy: max 1 request/second
        hits = r.json()
        cache[q] = ({"lat": round(float(hits[0]["lat"]), 5), "lon": round(float(hits[0]["lon"]), 5),
                     "display_name": hits[0]["display_name"], "osm_type": hits[0].get("osm_type"),
                     "osm_id": hits[0].get("osm_id"), "query": q} if hits else None)
        if cache[q]:
            return cache[q]
    raise RuntimeError(f"No geocode result for any of {queries}")


def osrm_table(client: httpx.Client, coords: list[tuple[float, float]]) -> list[list[float | None]]:
    joined = ";".join(f"{lon},{lat}" for lat, lon in coords)
    data = _get(client, f"https://router.project-osrm.org/table/v1/driving/{joined}", {"annotations": "distance"}).json()
    if data.get("code") != "Ok":
        raise RuntimeError(f"OSRM table error: {data.get('code')} {data.get('message')}")
    return [[(d / 1000.0 if d is not None else None) for d in row] for row in data["distances"]]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="Reuse cached fetches from india_sources.json")
    args = ap.parse_args()
    sources_path = SEEDS / "india_sources.json"
    cache: dict[str, Any] = json.loads(sources_path.read_text(encoding="utf-8")) if sources_path.exists() else {}
    geo_cache: dict[str, Any] = cache.get("geocode_cache", {})

    with httpx.Client(headers=UA, timeout=60, follow_redirects=True) as client:
        if args.offline:
            pw_ports, pw_means = cache["portwatch_ports"], cache["portwatch_mean_daily_calls"]
            fx = cache["fx"]
        else:
            print("Fetching IMF PortWatch ports and 90-day vessel calls ...", flush=True)
            pw_ports, pw_means = fetch_portwatch(client)
            print("Fetching ECB USD/INR rate ...", flush=True)
            fxj = _get(client, "https://api.frankfurter.app/latest", {"from": "USD", "to": "INR"}).json()
            fx = {"usd_inr": float(fxj["rates"]["INR"]), "date": fxj["date"]}
        print("Geocoding ICDs and plants (Nominatim, cached) ...", flush=True)
        icd_geo = {i[0]: geocode(client, [i[2]], geo_cache) for i in ICDS}
        plant_geo = {p[0]: geocode(client, p[2], geo_cache) for p in PLANTS}

        # ---- Ports: published TEU where available, otherwise derived from the national residual
        listed = sum(v[2] for v in PORTS.values() if v[2]) + SMP_KOLKATA_TEU
        national = 25.7e6
        residual = national - listed
        listed_ids = {pid for pid, v in PORTS.items() if v[2]} | {"port207", "port442"}
        residual_pool = {pid: float(a.get("vessel_count_container") or 0) for pid, a in pw_ports.items()
                         if pid not in listed_ids and (a.get("vessel_count_container") or 0) > 0}
        pool_total = sum(residual_pool.values())
        smp_total = float(pw_ports["port207"]["vessel_count_container"]) + float(pw_ports["port442"]["vessel_count_container"])

        entities: list[dict[str, Any]] = []
        for pid, (eid, aliases, teu) in PORTS.items():
            a = pw_ports[pid]
            if teu:
                annual, basis, cits = teu, "Published FY2025-26 container throughput", ["WIKI_PORTS_FY26"]
            elif pid in ("port207", "port442"):
                share = float(a["vessel_count_container"]) / smp_total
                annual = SMP_KOLKATA_TEU * share
                basis = (f"DERIVED: SMP Kolkata FY2025-26 total {SMP_KOLKATA_TEU/1e6:.2f}M TEU split between Kolkata and "
                         f"Haldia docks by PortWatch container vessel counts (share {share:.3f})")
                cits = ["WIKI_PORTS_FY26", "PORTWATCH"]
            else:
                share = float(a["vessel_count_container"]) / pool_total
                annual = residual * share
                basis = (f"DERIVED: national FY2025-26 total 25.7M TEU minus published top-10 ports leaves "
                         f"{residual/1e6:.2f}M TEU, allocated by PortWatch container vessel-count share ({share:.3f})")
                cits = ["PIB_TEU_FY26", "WIKI_PORTS_FY26", "PORTWATCH"]
            entities.append({
                "id": eid, "name": a["fullname"].replace(", India", ""), "entity_type": "PORT",
                "aliases": aliases, "latitude": round(float(a["lat"]), 5), "longitude": round(float(a["lon"]), 5),
                "region": "", "capacity_teu_per_day": round(annual / 365.0, 1), "days_of_cover": None, "daily_demand_teu": None,
                "metadata": {"portwatch_id": pid, "portwatch_name": a["portname"], "locode": a.get("LOCODE"),
                             "annual_teu": round(annual), "capacity_basis": basis,
                             "container_vessel_calls_portwatch": a.get("vessel_count_container"),
                             "baseline_daily_vessel_calls": pw_means.get(pid),
                             "baseline_basis": "Mean daily port calls over the 90 days before build (IMF PortWatch)",
                             "coordinates_source": "IMF PortWatch ports database", "citations": cits},
            })
        for eid, name, _q, aliases, state in ICDS:
            g = icd_geo[eid]
            entities.append({
                "id": eid, "name": name, "entity_type": "ICD", "aliases": aliases,
                "latitude": g["lat"], "longitude": g["lon"], "region": state,
                "capacity_teu_per_day": None, "days_of_cover": None, "daily_demand_teu": None,
                "metadata": {"operator": "CONCOR", "capacity_basis": "Not published per terminal; node left uncapacitated",
                             "coordinates_source": f"OpenStreetMap Nominatim: {g['display_name']}", "citations": ["NOMINATIM"]},
            })
        tpv = MODEL_PARAMETERS["inbound_teu_per_vehicle"]["value"]
        cover = MODEL_PARAMETERS["days_of_cover"]["value"]
        for eid, name, _q, cap, cit, aliases, oems, state in PLANTS:
            g = plant_geo[eid]
            entities.append({
                "id": eid, "name": name, "entity_type": "PLANT", "aliases": aliases,
                "latitude": g["lat"], "longitude": g["lon"], "region": state,
                "capacity_teu_per_day": None, "days_of_cover": cover,
                "daily_demand_teu": round(cap / 365.0 * tpv, 1),
                "metadata": {"oems": oems, "annual_vehicle_capacity": cap, "citations": [cit, "NOMINATIM"],
                             "demand_basis": f"Cited installed capacity {cap:,}/yr / 365 x {tpv} TEU per vehicle (model parameter)",
                             "days_of_cover_basis": "Model parameter (not published)",
                             "coordinates_source": f"OpenStreetMap Nominatim: {g['display_name']}"},
            })

        # Fill port region (state) from the nearest geocoded node in the same coastal area via Nominatim reverse.
        port_states = {k: v for k, v in cache.get("port_states", {}).items() if v and v != "India"}
        for e in entities:
            if e["entity_type"] != "PORT":
                continue
            # Port coordinates sit on the waterline, so reverse-geocode at increasing zoom until a state is found.
            for zoom in (10, 8, 12, 14):
                if e["id"] in port_states:
                    break
                r = _get(client, "https://nominatim.openstreetmap.org/reverse",
                         {"lat": e["latitude"], "lon": e["longitude"], "format": "jsonv2", "zoom": zoom})
                time.sleep(1.1)
                state = (r.json().get("address") or {}).get("state")
                if state:
                    port_states[e["id"]] = state
            e["region"] = port_states.get(e["id"], "")
        # Offshore berths with no reverse-geocode hit take the state of the nearest located node.
        located = [x for x in entities if x["region"]]
        for e in entities:
            if not e["region"]:
                near = min(located, key=lambda x: math.hypot(x["latitude"] - e["latitude"], x["longitude"] - e["longitude"]))
                e["region"] = near["region"]
                e["metadata"]["region_basis"] = f"State of nearest located node ({near['id']})"

        by_id = {e["id"]: e for e in entities}
        order = [e["id"] for e in entities]
        if args.offline:
            dist = cache["osrm_distance_km"]
        else:
            print(f"Fetching OSRM road distance matrix for {len(order)} nodes ...", flush=True)
            dist = osrm_table(client, [(by_id[i]["latitude"], by_id[i]["longitude"]) for i in order])
    idx = {nid: i for i, nid in enumerate(order)}
    # Persist fetched data immediately so a later validation failure can be fixed with --offline.
    cache.update({"portwatch_ports": pw_ports, "portwatch_mean_daily_calls": pw_means, "fx": fx,
                  "port_states": port_states, "geocode_cache": geo_cache, "osrm_node_order": order,
                  "osrm_distance_km": dist})
    sources_path.write_text(json.dumps(cache, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    # ---- Edges
    fx_rate = fx["usd_inr"]
    t_per_teu = MODEL_PARAMETERS["tonnes_per_teu"]["value"]
    road_usd_km = 3.78 * t_per_teu / fx_rate
    rail_usd_km = 1.96 * t_per_teu / fx_rate
    road_cap = 40_000 / 2 / 4.5 * MODEL_PARAMETERS["teu_per_trailer"]["value"]
    rakes = MODEL_PARAMETERS["rail_rakes_per_day"]["value"]

    def road_km(u: str, v: str) -> float | None:
        d = dist[idx[u]][idx[v]]
        return None if d is None or d <= 0 or d > MAX_ROAD_KM else round(d, 1)

    links: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()

    def add_road(u: str, v: str) -> None:
        d = road_km(u, v)
        if d is None or (u, v, "ROAD") in seen:
            return
        seen.add((u, v, "ROAD"))
        links.append({"source": u, "target": v, "key": "ROAD_0", "mode": "ROAD", "distance_km": d,
                      "transit_time_hrs": round(d / 37.5, 2), "capacity_teu_per_day": round(road_cap, 1),
                      "base_cost_per_teu": round(max(1.0, d * road_usd_km), 2), "active": True,
                      "provenance": {"distance": "OSRM", "transit": "TRUCK_SPEED", "capacity": "IRC64", "cost": "FREIGHT_COST"}})

    ports = [e["id"] for e in entities if e["entity_type"] == "PORT"]
    icds = [e["id"] for e in entities if e["entity_type"] == "ICD"]
    plants = [e["id"] for e in entities if e["entity_type"] == "PLANT"]
    def nearest(src: str, pool: list[str], k: int) -> list[str]:
        return sorted((p for p in pool if road_km(p, src) is not None), key=lambda p: road_km(p, src))[:k]
    for pl in plants:
        for p in nearest(pl, ports, PORTS_PER_PLANT):
            add_road(p, pl)
        for i in nearest(pl, icds, ICDS_PER_PLANT):
            add_road(i, pl)
    for i in icds:
        for p in nearest(i, ports, PORTS_PER_ICD_ROAD):
            add_road(p, i)
    # Every port also reaches its nearest inland depots by road, so no gateway is left unconnected.
    for p in ports:
        for i in sorted((i for i in icds if road_km(p, i) is not None), key=lambda i: road_km(p, i))[:PORTS_PER_ICD_ROAD]:
            add_road(p, i)
    for p, i, dfc in RAIL_SERVICES:
        d = road_km(p, i)
        if d is None:
            continue
        speed = 50.0 if dfc else 25.0
        links.append({"source": p, "target": i, "key": "RAIL_0", "mode": "RAIL", "distance_km": d,
                      "transit_time_hrs": round(d / speed, 2), "capacity_teu_per_day": float(rakes * (180 if dfc else 90)),
                      "base_cost_per_teu": round(max(1.0, d * rail_usd_km), 2), "active": True,
                      "dedicated_freight_corridor": dfc,
                      "provenance": {"distance": "OSRM road distance used as rail route-length proxy",
                                     "transit": "RAIL_SPEED", "capacity": "DOUBLE_STACK + rail_rakes_per_day parameter",
                                     "cost": "FREIGHT_COST"}})

    # ---- Validate
    for pl in plants:
        indeg = sum(1 for lk in links if lk["target"] == pl)
        assert indeg >= 2, f"{pl} has only {indeg} inbound links"
    reachable = {lk["target"] for lk in links} | {lk["source"] for lk in links}
    missing = [e["id"] for e in entities if e["id"] not in reachable]
    assert not missing, f"Disconnected nodes: {missing}"

    registry = {"version": "3.0.0", "corridor": "India National Automotive Logistics Network",
                "scale": "v2_india", "built_at": datetime.now(UTC).isoformat(), "entities": entities}
    graph = {"directed": True, "multigraph": True,
             "graph": {"name": "India National Automotive Logistics Network", "version": "3.0.0", "crs": "EPSG:4326",
                       "cost_unit": f"USD per TEU (converted at ECB USD/INR {fx_rate} on {fx['date']})"},
             "nodes": [{"id": e["id"]} for e in entities], "links": links}
    sources = {"built_at": registry["built_at"], "citations": CIT, "model_parameters": MODEL_PARAMETERS,
               "derived_constants": {"road_capacity_teu_per_day_per_direction": round(road_cap, 1),
                                     "road_cost_usd_per_teu_km": round(road_usd_km, 4),
                                     "rail_cost_usd_per_teu_km": round(rail_usd_km, 4),
                                     "national_teu_fy26": national, "residual_teu_allocated": residual},
               "fx": fx, "portwatch_ports": pw_ports, "portwatch_mean_daily_calls": pw_means,
               "port_states": port_states, "geocode_cache": geo_cache, "osrm_node_order": order, "osrm_distance_km": dist}
    (SEEDS / "india_registry.json").write_text(json.dumps(registry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (SEEDS / "india_graph.json").write_text(json.dumps(graph, indent=2) + "\n", encoding="utf-8")
    sources_path.write_text(json.dumps(sources, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    n_rail = sum(1 for lk in links if lk["mode"] == "RAIL")
    print(f"Wrote {len(entities)} entities ({len(ports)} ports, {len(icds)} ICDs, {len(plants)} plants) and "
          f"{len(links)} links ({n_rail} rail) to {SEEDS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
