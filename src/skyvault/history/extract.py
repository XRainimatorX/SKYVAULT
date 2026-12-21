"""Reduce raw historical tables to the records SKYVAULT keeps.

Important:
Pure functions over rows (lists of dicts of strings, as a CSV reader or a
spreadsheet reader gives them): no file, no network. scripts/data/ reads
the raw downloads and writes what these return, so a test can run the same
reduction on a few raw rows and get the committed records back.
Every function returns rows in a fixed order with a fixed set of columns.
"""

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from typing import Any

Row = dict[str, Any]

CDB90_COLUMNS = [
    "isqno", "name", "war", "year", "attacker_str", "defender_str",
    "attacker_cas", "defender_cas", "wina", "post1", "terra1", "terra2",
    "terra3", "front_width_attacker", "front_width_defender",
    "duration_days", "latitude", "longitude",
]  # fmt: skip


def _number(value: Any) -> str:
    """A number written without a trailing .0; empty for a missing value."""
    if value is None:
        return ""
    text = str(value).strip()
    if text in ("", "nan", "NaN", "NA", "None", "Unknown"):
        return ""
    try:
        number = float(text.replace(",", ""))
    except ValueError:
        return ""
    if number != number:  # NaN
        return ""
    return str(int(number)) if number == int(number) else repr(round(number, 6))


def cdb90(battles: Iterable[Row], terrain: Iterable[Row]) -> list[Row]:
    """
    One row per CDB90 battle (flat/battles.csv joined with the first
    relational/terrain.csv row of each battle), sorted by isqno.
    """
    first_terrain: dict[str, Row] = {}
    for row in terrain:
        first_terrain.setdefault(str(row["isqno"]), row)
    out = []
    for battle in battles:
        key = str(battle["isqno"])
        ground = first_terrain.get(key, {})
        when = str(battle.get("datetime") or "")[:4]
        out.append(
            {
                "isqno": int(key),
                "name": str(battle["name"]).strip(),
                "war": str(battle["war"]).strip(),
                "year": int(when) if when.isdigit() else "",
                "attacker_str": _number(battle["attacker_str"]),
                "defender_str": _number(battle["defender_str"]),
                "attacker_cas": _number(battle["attacker_cas"]),
                "defender_cas": _number(battle["defender_cas"]),
                "wina": _number(battle["wina"]),
                "post1": _code(battle.get("post1")),
                "terra1": _code(ground.get("terra1")),
                "terra2": _code(ground.get("terra2")),
                "terra3": _code(ground.get("terra3")),
                "front_width_attacker": _number(battle.get("front_width_attacker")),
                "front_width_defender": _number(battle.get("front_width_defender")),
                "duration_days": _number(battle.get("duration_days")),
                "latitude": _number(battle.get("latitude")),
                "longitude": _number(battle.get("longitude")),
            }
        )
    return sorted(out, key=lambda row: row["isqno"])


def _code(value: Any) -> str:
    text = "" if value is None else str(value).strip()
    return "" if text in ("nan", "NaN", "None") else text


UCDP_COLUMNS = [
    "country", "region", "year", "type_of_violence", "events",
    "deaths_best", "deaths_low", "deaths_high",
]  # fmt: skip


def ucdp_ged(events: Iterable[Row]) -> list[Row]:
    """
    UCDP GED events summed per country, year and type of violence (1 state-
    based, 2 non-state, 3 one-sided): event count and best / low / high
    fatality estimates. Sorted by country, year, type.
    """
    totals: dict[tuple[str, str, int, int], list[int]] = defaultdict(
        lambda: [0, 0, 0, 0]
    )
    for event in events:
        key = (
            str(event["country"]).strip(),
            str(event["region"]).strip(),
            int(float(event["year"])),
            int(float(event["type_of_violence"])),
        )
        total = totals[key]
        total[0] += 1
        total[1] += int(float(event["best"]))
        total[2] += int(float(event["low"]))
        total[3] += int(float(event["high"]))
    return [
        {
            "country": country,
            "region": region,
            "year": year,
            "type_of_violence": kind,
            "events": total[0],
            "deaths_best": total[1],
            "deaths_low": total[2],
            "deaths_high": total[3],
        }
        for (country, region, year, kind), total in sorted(
            totals.items(), key=lambda item: (item[0][0], item[0][2], item[0][3])
        )
    ]


FEMA_COLUMNS = [
    "disaster_number", "state", "declaration_type", "incident_type", "title",
    "incident_begin", "incident_end", "declaration_date", "areas",
    "declaration_days",
]  # fmt: skip

FEMA_INCIDENTS = (
    "Hurricane",
    "Flood",
    "Severe Storm",
    "Coastal Storm",
    "Tropical Storm",
)


def fema_declarations(summaries: Iterable[Row], first_year: int = 2011) -> list[Row]:
    """
    One row per weather disaster declaration (OpenFEMA
    DisasterDeclarationsSummaries has a row per designated area): the
    number of designated areas and the days from the incident's start to
    the declaration. Only incident types in FEMA_INCIDENTS from first_year.
    """
    grouped: dict[int, Row] = {}
    for row in summaries:
        if row.get("incidentType") not in FEMA_INCIDENTS:
            continue
        begin = _date(row.get("incidentBeginDate"))
        if begin is None or begin.year < first_year:
            continue
        number = int(row["disasterNumber"])
        entry = grouped.setdefault(
            number,
            {
                "disaster_number": number,
                "state": row["state"],
                "declaration_type": row["declarationType"],
                "incident_type": row["incidentType"],
                "title": str(row.get("declarationTitle") or "").strip(),
                "incident_begin": begin.date().isoformat(),
                "incident_end": _iso_day(row.get("incidentEndDate")),
                "declaration_date": _iso_day(row.get("declarationDate")),
                "areas": 0,
                "declaration_days": "",
            },
        )
        entry["areas"] += 1
    for entry in grouped.values():
        declared = _date(entry["declaration_date"])
        begun = _date(entry["incident_begin"])
        if declared is not None and begun is not None:
            entry["declaration_days"] = (declared - begun).days
    return [grouped[number] for number in sorted(grouped)]


def _date(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value)[:10]
    try:
        return datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        return None


def _iso_day(value: Any) -> str:
    found = _date(value)
    return "" if found is None else found.date().isoformat()


NOAA_COLUMNS = [
    "event_id", "episode_id", "state", "cz_name", "event_type", "begin",
    "end", "hours", "damage_property_usd", "deaths_direct",
]  # fmt: skip

NOAA_EVENTS = (
    "Hurricane (Typhoon)", "Storm Surge/Tide", "Tropical Storm", "Flood",
    "Flash Flood", "Coastal Flood", "Heavy Rain", "High Wind",
)  # fmt: skip


def noaa_storm_events(details: Iterable[Row], state: str = "LOUISIANA") -> list[Row]:
    """
    NOAA Storm Events of the flood and wind kinds in one state, with their
    duration in hours and property damage in dollars. Sorted by begin, id.
    """
    out = []
    for row in details:
        if row.get("STATE") != state or row.get("EVENT_TYPE") not in NOAA_EVENTS:
            continue
        begin = _storm_time(row["BEGIN_YEARMONTH"], row["BEGIN_DAY"], row["BEGIN_TIME"])
        end = _storm_time(row["END_YEARMONTH"], row["END_DAY"], row["END_TIME"])
        out.append(
            {
                "event_id": int(float(row["EVENT_ID"])),
                "episode_id": int(float(row["EPISODE_ID"])),
                "state": state,
                "cz_name": str(row["CZ_NAME"]).strip(),
                "event_type": row["EVENT_TYPE"],
                "begin": begin.isoformat(timespec="minutes"),
                "end": end.isoformat(timespec="minutes"),
                "hours": round((end - begin).total_seconds() / 3600, 2),
                "damage_property_usd": damage_dollars(row.get("DAMAGE_PROPERTY")),
                "deaths_direct": int(float(row.get("DEATHS_DIRECT") or 0)),
            }
        )
    return sorted(out, key=lambda r: (r["begin"], r["event_id"]))


def _storm_time(yearmonth: Any, day: Any, hhmm: Any) -> datetime:
    ym = str(int(float(yearmonth)))
    clock = int(float(hhmm))
    return datetime(
        int(ym[:4]), int(ym[4:6]), int(float(day)), clock // 100, clock % 100
    )


def damage_dollars(value: Any) -> int | str:
    """NOAA's '1.50M' / '40.00K' / '1.00B' in dollars; empty when not given."""
    text = "" if value is None else str(value).strip()
    if text in ("", "nan"):
        return ""
    scale = {"K": 1e3, "M": 1e6, "B": 1e9}.get(text[-1].upper(), 1.0)
    number = text[:-1] if text[-1].upper() in "KMB" else text
    try:
        return int(round(float(number) * scale))
    except ValueError:
        return ""


OE417_COLUMNS = [
    "year", "began", "restored", "hours", "area", "nerc_region",
    "event_type", "demand_loss_mw", "customers",
]  # fmt: skip


def oe417(rows: Iterable[Row], year: int) -> list[Row]:
    """
    One year's OE-417 annual summary (2011 onward: begin and restoration
    dates and times in separate columns): each event with its duration in
    hours when both ends are known. Kept in the order the summary lists them.
    """
    out = []
    for row in rows:
        began = _oe_time(row.get("Date Event Began"), row.get("Time Event Began"))
        if began is None:
            continue
        restored = _oe_time(
            row.get("Date of Restoration"), row.get("Time of Restoration")
        )
        hours: float | str = ""
        if restored is not None and restored >= began:
            hours = round((restored - began).total_seconds() / 3600, 2)
        out.append(
            {
                "year": year,
                "began": began.isoformat(timespec="minutes"),
                "restored": (
                    "" if restored is None else restored.isoformat(timespec="minutes")
                ),
                "hours": hours,
                "area": " ".join(str(row.get("Area Affected") or "").split()),
                "nerc_region": " ".join(str(row.get("NERC Region") or "").split()),
                "event_type": " ".join(str(row.get("Event Type") or "").split()),
                "demand_loss_mw": _number(row.get("Demand Loss (MW)")),
                "customers": _number(row.get("Number of Customers Affected")),
            }
        )
    return out


def _oe_time(day: Any, clock: Any) -> datetime | None:
    if day is None or clock is None:
        return None
    if isinstance(day, datetime):
        day = day.strftime("%m/%d/%Y")
    text_day, text_clock = str(day).strip(), str(clock).strip()
    if hasattr(clock, "strftime"):
        text_clock = clock.strftime("%H:%M:%S")
    for day_format in ("%m/%d/%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            parsed_day = datetime.strptime(text_day, day_format)
            break
        except ValueError:
            continue
    else:
        return None
    for clock_format in ("%H:%M:%S", "%H:%M", "%I:%M %p", "%I:%M:%S %p"):
        try:
            parsed = datetime.strptime(text_clock, clock_format)
            return parsed_day.replace(hour=parsed.hour, minute=parsed.minute)
        except ValueError:
            continue
    return None
