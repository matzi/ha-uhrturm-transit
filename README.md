# Uhrturm Transit (TRIAS) for Home Assistant

Departure boards and "when do I have to leave?" for any public transport provider
that offers a **TRIAS** (VDV 431-2) interface, e.g. Austrian and German transport
associations using EFA.

Named after Graz's iconic clock tower, this integration was built and tested for
**Graz and Steiermark (Verkehrsverbund Steiermark / Verbundlinie)**, but works
out of the box with **any TRIAS-compatible API endpoint** across Austria, Germany,
and Switzerland.

- **Departure boards** with a real *direction* filter: only vehicles that later stop at
  a chosen stop ("towards Hauptbahnhof"), optionally limited to lines.
- **Commutes** from stops or addresses to a stop or address: tells you *when to leave*
  and *which station to walk to*, taking your walking times into account.
- Real-time delays, cancellations, a disruption binary sensor per board/commute.
- Polls only when useful: boards and commutes can be limited to a time window and/or
  to while an entity is on; boards also slow down when nothing leaves soon.
- Actions for ad-hoc queries (`uhrturm_oepnv.search_stops`, `uhrturm_oepnv.get_departures`, `uhrturm_oepnv.plan_trip`).
  `search_stops` with `addresses: true` also finds addresses; their `geo:LAT,LON` ID
  works as `origin`/`destination` of `plan_trip`.
- UI configuration, English and German.

## Installation

### Marketplace (custom repository)

1. *Settings → Marketplace → Add from link*, enter `matzi/ha-uhrturm-transit`
   (or the full GitHub URL) and select *Add*. If asked, pick the type *Integration*.
2. Open *Uhrturm Transit (TRIAS)* in the list and select *Install*; you land directly
   in the setup flow. Updates require a restart of Home Assistant.

Adding custom repositories requires the Marketplace to be connected to GitHub.
Installed via HACS before Home Assistant 2026.11? The Marketplace migrates it
automatically.

### Manual

Copy `custom_components/uhrturm_oepnv` to `<config>/custom_components/uhrturm_oepnv` and restart.

Requires Home Assistant 2026.1 or newer.

## Setup

1. *Settings → Devices & services → Add integration → Uhrturm Transit (TRIAS).*
   Enter the endpoint URL and your requestor ref / API key from your provider.
2. On the integration page add as many **departure boards** and **commutes** as you
   like (buttons *Add departure board* / *Add commute*). Every one becomes a device.

### Departure board

Search the stop, pick it, then set:

| Option | Meaning |
|---|---|
| Towards (stop) | Only vehicles that stop there later on. You search by name and pick a stop – or choose the `(*)` entry to match every stop whose name contains the text. |
| Lines | Comma-separated line names, empty = all |
| Direction ref | Provider's DirectionRef (`inward`/`outward`, `H`/`R`). Defined per line – combine with *Lines*. Usually *Towards* is the better choice. |
| Load departures | All the time (default), or only on fixed days/times and/or while an entity is on – see [When data is loaded](#when-data-is-loaded) |
| Walking time to the stop | Departures you cannot reach anymore are hidden |
| Disruption threshold | Delay (min) that turns the disruption sensor on |
| Update interval | Seconds; automatically 5 min while nothing leaves within 30 min |

### Commute

Add one or more start points, then the destination, then choose when connections are
loaded (see [When data is loaded](#when-data-is-loaded)) and the display options.

Start points and the destination can each be a **stop** or an **address** – type
e.g. `Herrengasse 16, Graz` and pick the 🏠 entry:

- **Stop**: you enter the walking time (from home to the stop, or from the destination
  stop to work).
- **Address**: the journey planner is asked with the address's coordinates and
  calculates the walk to and from the stops itself, so no walking time is needed. It
  also picks the best nearby stops on its own, so one address is often enough instead
  of several home stations.

For every start point a trip request is made; each result gets a *leave home at* time
(departure − walking time to the station where you actually board, or the planner's
start time for an address). Identical and dominated connections (another one leaves
later and arrives no later) are dropped.

Configured addresses are removed from diagnostics downloads.

### When data is loaded

Every board and commute has a *Load departures* / *Load connections* option:

- **All the time**: polls around the clock. Cannot be combined with the options below.
- **Only on fixed days and times**: weekdays and a time window (e.g. Mon–Fri 06:00–09:00).
- **Only while an entity is on**: an `input_boolean`, `switch`, `binary_sensor` or
  `schedule` helper. Switching it on loads the data immediately, switching it off
  clears the sensors. Use it for irregular schedules, e.g. an alarm-clock sensor, a
  "working from the office today" toggle, or a presence sensor.

The two restrictions can be ticked together. Next to the entity you then choose how they
combine:

- **Both** (default): data is only loaded while the entity is on **and** inside the
  time window (e.g. "office day" toggle, but only Mon–Fri 06:00–09:00).
- **Either**: data is loaded inside the time window, **or** at any other time while the
  entity is on (e.g. Mon–Fri 06:00–09:00, plus whenever "going out" is on).

The days and times and the entity are asked in the following steps.

While not active, no requests are sent: the departure / connection sensors are
`unknown`, have the attribute `active: false`, and the disruption sensor is `unknown`.
Boards created before this option load all the time, commutes keep their time window.
Change it any time with *Edit departure board* / *Edit commute*.

## Entities

**Departure board**

| Entity | State | Attributes |
|---|---|---|
| `sensor.<board>_departure_1` | timestamp (real-time) of the next departure | `index`, `active`, `line`, `destination`, `delay`, `platform`, `planned`, `realtime`, `departures` (list) |
| `sensor.<board>_departure_2` … `_departure_<n>` | timestamp of the 2nd … n-th departure | same, without list |
| `binary_sensor.<board>_disruption` | on if a shown departure is cancelled or late | `affected` |

*Number of departures* in the board settings sets n (1–20, default 5). Cancelled
vehicles are skipped by the numbered sensors (they still appear in `departures` and
trigger the disruption sensor). Lowering n removes the surplus sensors. Boards created
before this version keep their `…_next_departure` / `…_following_departure` entity IDs
for departure 1 and 2.

**Commute**

| Entity | State | Attributes |
|---|---|---|
| `sensor.<commute>_leave_at` | timestamp: leave home | `station`, `board_stop`, `lines`, `departure`, `arrival`, `changes`, `delay`, `active`, `connections` (list) |
| `sensor.<commute>_station` | enum: configured start point used (for an address start see `boarding_stop`) | |
| `sensor.<commute>_boarding_stop` | stop where the first vehicle is boarded | `line`, `destination`, `platform`, `departure` |
| `sensor.<commute>_route` | lines ridden, e.g. `63 → 1 → 31E` | `lines`, `changes`, `legs` (list: line, from, to, platform, times) |
| `sensor.<commute>_departure` | timestamp of the first vehicle | |
| `sensor.<commute>_arrival` | timestamp at work (incl. walk) | |
| `sensor.<commute>_delay` | minutes | |
| `sensor.<commute>_…_connection_2` … `_connection_<n>` | the same seven sensors for the 2nd … n-th connection | same, `leave_at` without list |
| `binary_sensor.<commute>_disruption` | on if the next connection is cancelled/late | |

Two settings of the commute control this:

- *Number of connections* (1–10, default 5): how many upcoming connections are loaded
  and listed in the `connections` attribute.
- *Connections with own sensors* (1–10, default 1, at most the number of connections):
  n, the number of connections that get a full set of sensors. Each connection can use a
  different station, boarding stop and route, so connection 2 gets e.g.
  `sensor.home_work_leave_at_connection_2`, `sensor.home_work_route_connection_2`,
  `sensor.home_work_arrival_connection_2`. The unnumbered sensors are connection 1.

Cancelled connections are skipped by these sensors (they still appear in `connections`
and trigger the disruption sensor); sensors without a connection are `unknown`.
Lowering n removes the surplus sensors.

While the commute is not active the sensors are `unknown`. The large list attributes
(`departures`, `connections`) are excluded from the recorder.

## Dashboard card

The integration ships a card for departure boards and commutes; it is loaded
automatically (no resource to add). *Edit dashboard → Add card → Uhrturm departures*,
or in YAML:

```yaml
type: custom:uhrturm-departures-card
entity: sensor.krenngasse_hbf_departure_1   # board: its first departure sensor
                                             # commute: sensor.<commute>_leave_at
title: Krenngasse → Hbf                     # optional, default: stop / commute name
hide_cancelled: false                        # optional
line_colors:                                 # optional, override automatic colours
  "1": "#e2001a"
  "58": "#0069b4"
```

The card shows what the entity carries:

- **Departure board** (`…_departure_1`): one row per departure: a coloured line badge
  (each line gets its own colour), the destination and the minutes until departure
  (real-time). While the board is not active it says so.
- **Commute** (`…_leave_at`): one row per connection from the `connections` list: the
  line badges (`63 › 1`), the boarding stop, departure → arrival, travel time and
  changes, and the minutes until you have to leave. While the commute is not active it
  says so.

Delays are red and show the delay (`7 min +2`); cancelled entries are struck through.

## Examples

### Dashboard (markdown card)

```yaml
type: markdown
title: Krenngasse → Hbf
content: >
  {% set s = 'sensor.krenngasse_hbf_departure_1' %}
  | | Linie | Ziel | |
  |---|---|---|---|
  {% for d in state_attr(s, 'departures') or [] -%}
  | {{ as_timestamp(d.time) | timestamp_custom('%H:%M') }}
  | {{ d.line }} | {{ d.destination }}
  | {{ '❌' if d.cancelled else ('+' ~ d.delay if d.delay else '') }} |
  {% endfor %}
```

### Notification: time to leave

```yaml
alias: Commute – leave now
triggers:
  - trigger: template
    value_template: >
      {% set t = states('sensor.home_work_leave_at') %}
      {{ t not in ['unknown', 'unavailable']
         and (as_datetime(t) - now()).total_seconds() <= 300 }}
conditions:
  - condition: state
    entity_id: person.me
    state: home
actions:
  - action: notify.mobile_app_my_phone
    data:
      title: Losgehen!
      message: >
        {% set t = as_datetime(states('sensor.home_work_leave_at')) %}
        In {{ ((t - now()).total_seconds() / 60) | round }} min zur
        {{ states('sensor.home_work_boarding_stop') }}
        (Steig {{ state_attr('sensor.home_work_boarding_stop', 'platform') or '?' }}):
        {{ states('sensor.home_work_route') }},
        an {{ as_timestamp(states('sensor.home_work_arrival')) | timestamp_custom('%H:%M') }}
```

### Actions

```yaml
action: uhrturm_oepnv.get_departures
data:
  config_entry_id: <entry id>
  stop: "at:46:5001"
  towards: Hauptbahnhof
  count: 5
response_variable: result
```

`uhrturm_oepnv.search_stops` returns stop IDs for a name, `uhrturm_oepnv.plan_trip` returns
connections between two stop IDs (or `geo:LAT,LON`).

## Troubleshooting

Download the diagnostics of the integration entry: it contains the last TRIAS request
(API key redacted) and response. Providers differ in details; please attach it to issues.

The scripts in `tools/` are standalone (only `requests` needed) and useful to test an
endpoint outside Home Assistant (`TRIAS_DUMP=1` writes the raw XML).

## Development

```bash
pip install -r requirements_test.txt
pytest
```
