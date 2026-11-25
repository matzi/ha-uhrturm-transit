#!/usr/bin/env python3
"""
Try the integration's own commute code against a live TRIAS endpoint.

Unlike commute.py (which has its own copy of the logic), this script imports
custom_components/uhrturm_oepnv/api directly, so it runs exactly the code
Home Assistant runs: same search, same address handling, same commute planner.
Needs aiohttp (pip install aiohttp), Home Assistant is not required.

Configuration via environment variables (same as the other tools):
  TRIAS_URL            endpoint URL
  TRIAS_REQUESTOR_REF  your API key / requestor ref
  TRIAS_DUMP=1         write the last request/response to ./trias_last_request.xml
                       and ./trias_last_response.xml

Start points (--from, repeatable) and the destination (--to) are given as
  TEXT[=WALK]
where TEXT is a stop ID (at:46:5001), coordinates (geo:47.07,15.44) or free
text that is searched like in the config flow (stops and addresses; in a
terminal you pick the hit, otherwise the first one is used). WALK is the
walking time in minutes; it only applies to stops, for addresses the journey
planner calculates the walk (same as the integration).

Examples:
  # what does the config flow offer for this text?
  python integration_commute.py search "Herrengasse 16, Graz"
  python integration_commute.py search "Jakominiplatz" --stops-only

  # address -> address
  python integration_commute.py commute --from "Herrengasse 16, Graz" --to "Hauptbahnhof, Graz"

  # address and two stops as start points, stop as destination, 3 min walk at the end
  python integration_commute.py commute \\
      --from "Herrengasse 16, Graz" --from at:46:5001=4 --from at:46:5002=8 \\
      --to at:46:2000=3 -n 6 --verbose

  # plan for tomorrow morning instead of now
  python integration_commute.py commute --from "..." --to "..." --at 2026-11-26T07:30
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime
import os
from pathlib import Path
import sys

try:
    import aiohttp
except ImportError:
    sys.exit("This script needs aiohttp: pip install aiohttp")

# import the integration's api package without its Home Assistant parts
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "uhrturm_oepnv"))
from api import (
    CommuteOption,
    Place,
    StopInfo,
    TriasApiError,
    TriasClient,
    TriasError,
    plan_commute,
)


def _client(session: aiohttp.ClientSession) -> TriasClient:
    url = os.environ.get("TRIAS_URL")
    if not url:
        sys.exit("TRIAS_URL is not set")
    return TriasClient(session, url, os.environ.get("TRIAS_REQUESTOR_REF", ""))


def _dump(client: TriasClient) -> None:
    if os.environ.get("TRIAS_DUMP"):
        Path("trias_last_request.xml").write_text(client.last_request or "", encoding="utf-8")
        Path("trias_last_response.xml").write_text(client.last_response or "", encoding="utf-8")


def _describe(place: StopInfo) -> str:
    icon = "🏠" if place.is_address else "🚏"
    return f"{icon} {place.label}  [{place.ref}]"


def _local(dt: datetime) -> str:
    return f"{dt.astimezone():%H:%M}"


async def _search(client: TriasClient, query: str, count: int, addresses: bool) -> list[StopInfo]:
    try:
        return await client.search_stops(query, count, addresses=addresses)
    except TriasApiError:
        return []
    finally:
        _dump(client)


async def _resolve(client: TriasClient, spec: str) -> Place:
    """TEXT[=WALK] -> Place, the same way the config flow would store it."""
    text, walk = spec, 0
    head, sep, tail = spec.rpartition("=")
    if sep and tail.strip().isdigit():
        text, walk = head, int(tail)
    text = text.strip()

    if text.startswith("geo:") or (":" in text and " " not in text):
        place = Place(ref=text, name=text, walk_min=walk)
        print(f"  {text!r} -> used as ID, walk {walk} min")
        return place

    found = await _search(client, text, 10, addresses=True)
    if not found:
        sys.exit(f"Nothing found for {text!r}")
    hit = found[0]
    if len(found) > 1 and sys.stdin.isatty():
        # like the dropdown in the config flow
        print(f"  {text!r}:")
        for i, place in enumerate(found, 1):
            print(f"    {i:>2}) {_describe(place)}")
        choice = input("     pick [1]: ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(found):
            hit = found[int(choice) - 1]
    if hit.is_address and walk:
        print(f"  note: walking time ignored for the address {hit.label!r}")
    walk = 0 if hit.is_address else walk  # same rule as the config flow
    print(f"  {text!r} -> {_describe(hit)}, walk {walk} min")
    return Place(ref=hit.ref, name=hit.name or hit.ref, walk_min=walk)


def _print_options(options: list[CommuteOption], now: datetime, verbose: bool) -> None:
    if not options:
        print("No connections found.")
        return
    print(
        f"{'Leave':<6} {'in':<5} {'Start point':<24} {'Board at':<22} {'Dep':<9} "
        f"{'Lines':<14} {'Arr':<6} {'Dur':<5} Chg"
    )
    for o in options:
        d = o.delay_min
        dep = _local(o.departure) + (f" +{d}" if d and d > 0 else "")
        lines = " → ".join(leg.service.line or "?" for leg in o.trip.pt_legs if leg.service)
        mins = max(0, int((o.leave - now).total_seconds() // 60))
        dur = round((o.arrive - o.leave).total_seconds() / 60)
        flag = "  ⚠ cancelled" if o.trip.cancelled else ""
        print(
            f"{_local(o.leave):<6} {str(mins) + chr(39):<5} {o.station[:23]:<24} "
            f"{(o.board_stop or '?')[:21]:<22} {dep:<9} {lines[:13]:<14} "
            f"{_local(o.arrive):<6} {str(dur) + chr(39):<5} {o.trip.interchanges}{flag}"
        )
        if verbose:
            for leg in o.trip.legs:
                if leg.kind == "pt" and leg.board and leg.alight and leg.service:
                    bay = f" ({leg.board.bay})" if leg.board.bay else ""
                    print(
                        f"        {_local(leg.board.time)} {leg.service.line or '?':<5} "
                        f"{leg.board.stop_name}{bay} → {_local(leg.alight.time)} "
                        f"{leg.alight.stop_name}"
                    )
                else:
                    m = round(leg.duration.total_seconds() / 60) if leg.duration else "?"
                    print(
                        f"              {leg.kind} {m}' {leg.start_name or ''} → "
                        f"{leg.end_name or ''}"
                    )


async def _run(a: argparse.Namespace) -> None:
    async with aiohttp.ClientSession() as session:
        client = _client(session)

        if a.cmd == "search":
            found = await _search(client, a.query, a.n, addresses=not a.stops_only)
            if not found:
                print("Nothing found.")
            for place in found:
                print(_describe(place))
            return

        now = datetime.fromisoformat(a.at).astimezone() if a.at else datetime.now().astimezone()
        print("Start points:")
        stations = [await _resolve(client, spec) for spec in a.origin]
        print("Destination:")
        work = await _resolve(client, a.to)
        print()
        try:
            options = await plan_commute(
                client,
                stations,
                work,
                now,
                per_station=max(a.n + 1, 4),  # same as the integration's coordinator
                keep_dominated=a.all,
            )
        finally:
            _dump(client)
        print(f"{' + '.join(s.name for s in stations)} → {work.name}  ({now:%a %H:%M})")
        _print_options(options[: a.n], now, a.verbose)


def main() -> None:
    p = argparse.ArgumentParser(description="Run the integration's commute code live")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("search", help="search stops and addresses like the config flow")
    s.add_argument("query")
    s.add_argument("-n", type=int, default=15, help="max results")
    s.add_argument("--stops-only", action="store_true", help="like the departure board search")

    c = sub.add_parser("commute", help="plan a commute like the commute sensors")
    c.add_argument("--from", dest="origin", action="append", required=True, metavar="TEXT[=WALK]")
    c.add_argument("--to", required=True, metavar="TEXT[=WALK]")
    c.add_argument("-n", type=int, default=5, help="connections to show (sensor count)")
    c.add_argument("--all", action="store_true", help="keep dominated connections")
    c.add_argument("--verbose", action="store_true", help="print all legs")
    c.add_argument("--at", help="plan for this local time (ISO, e.g. 2026-11-26T07:30)")

    try:
        asyncio.run(_run(p.parse_args()))
    except TriasError as err:
        sys.exit(f"Error: {type(err).__name__}: {err}")


if __name__ == "__main__":
    main()
