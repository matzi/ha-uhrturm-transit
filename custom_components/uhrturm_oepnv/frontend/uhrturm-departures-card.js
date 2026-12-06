/**
 * Uhrturm Transit card: departure boards and commutes.
 *
 * The mode follows the entity:
 * - departure board (sensor with a `departures` list, i.e. `<board>_departure_1`):
 *   one row per departure: coloured line badge, destination, minutes.
 * - commute (sensor with a `connections` list, i.e. `<commute>_leave_at`):
 *   one row per connection: line badges, boarding stop, departure/arrival, changes
 *   and the minutes until you have to leave.
 * Delays are shown in red ("7 min +2"), cancellations struck through.
 *
 * type: custom:uhrturm-departures-card
 * entity: sensor.<board>_departure_1  # or sensor.<commute>_leave_at
 * title: Krenngasse → Hbf            # optional, default: stop / commute name
 * hide_cancelled: false               # optional
 * line_colors:                        # optional, overrides the automatic colours
 *   "7": "#e2001a"
 */

const CARD_TAG = "uhrturm-departures-card";

// well distinguishable colours; numeric lines use n % length, so neighbours differ
const PALETTE = [
  "#e53935", "#1e88e5", "#43a047", "#fb8c00", "#8e24aa", "#00897b",
  "#fdd835", "#6d4c41", "#d81b60", "#3949ab", "#7cb342", "#00acc1",
  "#f4511e", "#5e35b1", "#c0ca33", "#546e7a",
];

const TEXTS = {
  en: {
    now: "now", cancelled: "cancelled", empty: "No departures", unavailable: "Entity unavailable",
    no_connections: "No connections", inactive: "Not active",
    direct: "direct", change: "change", changes: "changes", leave: "leave in",
  },
  de: {
    now: "jetzt", cancelled: "entfällt", empty: "Keine Abfahrten", unavailable: "Entität nicht verfügbar",
    no_connections: "Keine Verbindungen", inactive: "Nicht aktiv",
    direct: "direkt", change: "Umstieg", changes: "Umstiege", leave: "los in",
  },
};

function lineColor(line, overrides) {
  const name = String(line ?? "");
  if (overrides && overrides[name]) return overrides[name];
  if (/^\d+$/.test(name)) return PALETTE[Number(name) % PALETTE.length];
  let hash = 0;
  for (const ch of name) hash = (hash * 31 + ch.codePointAt(0)) >>> 0;
  return PALETTE[hash % PALETTE.length];
}

function textColor(background) {
  const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(background.trim());
  if (!m) return "#fff";
  const [r, g, b] = m.slice(1).map((h) => {
    const c = parseInt(h, 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.4 ? "#000" : "#fff";
}

function esc(value) {
  return String(value ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
  );
}

function isBoard(stateObj) {
  return Array.isArray(stateObj?.attributes.departures);
}

function isCommute(stateObj) {
  return Array.isArray(stateObj?.attributes.connections);
}

class UhrturmDeparturesCard extends HTMLElement {
  static getConfigForm() {
    return {
      schema: [
        { name: "entity", required: true, selector: { entity: { domain: "sensor", integration: "uhrturm_oepnv" } } },
        { name: "title", selector: { text: {} } },
        { name: "hide_cancelled", selector: { boolean: {} } },
        { name: "line_colors", selector: { object: {} } },
      ],
    };
  }

  static getStubConfig(hass) {
    const ids = Object.keys(hass.states).filter((id) => id.startsWith("sensor."));
    const entity =
      ids.find((id) => isBoard(hass.states[id])) ?? ids.find((id) => isCommute(hass.states[id]));
    return { entity: entity ?? "" };
  }

  setConfig(config) {
    if (!config.entity) throw new Error("entity is required");
    this._config = config;
    this._render();
  }

  set hass(hass) {
    const stateObj = hass.states[this._config?.entity];
    const changed = !this._hass || stateObj !== this._hass.states[this._config?.entity];
    this._hass = hass;
    if (changed) this._render(); // hass is set on every state change in HA
  }

  connectedCallback() {
    // minutes count down between state updates
    this._timer = setInterval(() => this._render(), 15000);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  getCardSize() {
    const attrs = this._hass?.states[this._config?.entity]?.attributes ?? {};
    const rows = attrs.departures ?? attrs.connections;
    const perRow = Array.isArray(attrs.connections) ? 1.5 : 1;
    return 1 + Math.ceil((Array.isArray(rows) && rows.length ? rows.length : 1) * perRow);
  }

  getGridOptions() {
    return { columns: 12, min_columns: 4 };
  }

  _lang() {
    return (this._hass?.locale?.language || this._hass?.language || "en").split("-")[0];
  }

  _t(key) {
    return (TEXTS[this._lang()] || TEXTS.en)[key];
  }

  _clock(iso) {
    const ms = Date.parse(iso);
    if (Number.isNaN(ms)) return "";
    const opts = { hour: "2-digit", minute: "2-digit" };
    if (this._hass?.config?.time_zone && this._hass?.locale?.time_zone === "server") {
      opts.timeZone = this._hass.config.time_zone;
    }
    return new Intl.DateTimeFormat(this._hass?.locale?.language || this._lang(), opts).format(ms);
  }

  _badge(line) {
    const color = lineColor(line, this._config.line_colors);
    return `<span class="line" style="background:${esc(color)};color:${textColor(color)}">${esc(line)}</span>`;
  }

  /** Countdown to `iso` with the delay suffix, or "cancelled". */
  _time(iso, delay, cancelled, now) {
    if (cancelled) return `<span class="time late">${esc(this._t("cancelled"))}</span>`;
    const delayed = delay > 0;
    const minutes = Math.max(0, Math.floor((Date.parse(iso) - now) / 60000));
    const label = minutes === 0 ? this._t("now") : `${minutes} min`;
    const plus = delayed ? `<span class="delay">+${delay}</span>` : "";
    return `<span class="time${delayed ? " late" : ""}">${esc(label)}${plus}</span>`;
  }

  // ------------------------------------------------------------------ board

  _departureRow(dep, now) {
    return `
      <div class="row${dep.cancelled ? " cancelled" : ""}">
        ${this._badge(dep.line)}
        <span class="main">${esc(dep.destination)}</span>
        ${this._time(dep.time, Number(dep.delay) || 0, dep.cancelled, now)}
      </div>`;
  }

  _boardBody(stateObj, now) {
    const deps = stateObj.attributes.departures.filter(
      (d) => d.time && !(this._config.hide_cancelled && d.cancelled)
    );
    if (deps.length) return deps.map((d) => this._departureRow(d, now)).join("");
    const key = stateObj.attributes.active === false ? "inactive" : "empty";
    return `<div class="empty">${esc(this._t(key))}</div>`;
  }

  // ---------------------------------------------------------------- commute

  _connectionRow(conn, now) {
    const lines = Array.isArray(conn.lines) ? conn.lines : [];
    const badges = lines.length
      ? lines.map((l) => this._badge(l)).join('<span class="arrow">›</span>')
      : '<ha-icon class="walk" icon="mdi:walk"></ha-icon>';
    const changes = Number(conn.changes) || 0;
    const changesText =
      changes === 0 ? this._t("direct") : `${changes} ${this._t(changes === 1 ? "change" : "changes")}`;
    const details = [
      `${this._clock(conn.departure)} → ${this._clock(conn.arrival)}`,
      conn.duration_min != null ? `${conn.duration_min} min` : null,
      changesText,
    ].filter(Boolean);
    const stop = conn.board_stop || conn.station;
    return `
      <div class="row conn${conn.cancelled ? " cancelled" : ""}">
        <span class="lines">${badges}</span>
        <span class="main">
          <span class="stop">${esc(stop)}</span>
          <span class="details">${esc(details.join(" · "))}</span>
        </span>
        <span class="leave">
          ${conn.cancelled ? "" : `<span class="caption">${esc(this._t("leave"))}</span>`}
          ${this._time(conn.leave, Number(conn.delay) || 0, conn.cancelled, now)}
        </span>
      </div>`;
  }

  _commuteBody(stateObj, now) {
    const conns = stateObj.attributes.connections.filter(
      (c) => c.leave && !(this._config.hide_cancelled && c.cancelled)
    );
    if (conns.length) return conns.map((c) => this._connectionRow(c, now)).join("");
    const key = stateObj.attributes.active === false ? "inactive" : "no_connections";
    return `<div class="empty">${esc(this._t(key))}</div>`;
  }

  /** Name of the device (the commute) the entity belongs to. */
  _deviceName() {
    const deviceId = this._hass.entities?.[this._config.entity]?.device_id;
    const device = deviceId && this._hass.devices?.[deviceId];
    return device ? device.name_by_user || device.name : undefined;
  }

  // ----------------------------------------------------------------- render

  _render() {
    if (!this._config || !this._hass) return;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });

    const stateObj = this._hass.states[this._config.entity];
    const now = Date.now();
    let title = this._config.title;
    let body;
    if (!stateObj || stateObj.state === "unavailable") {
      body = `<div class="empty">${esc(this._t("unavailable"))}</div>`;
    } else if (isCommute(stateObj)) {
      title ??= this._deviceName();
      body = this._commuteBody(stateObj, now);
    } else {
      title ??= stateObj.attributes.stop;
      body = isBoard(stateObj)
        ? this._boardBody(stateObj, now)
        : `<div class="empty">${esc(this._t("empty"))}</div>`;
    }

    this.shadowRoot.innerHTML = `
      <style>
        ha-card { padding: 12px 16px; }
        .title { font-size: 1.2em; font-weight: 500; padding: 4px 0 8px; }
        .row { display: flex; align-items: center; gap: 12px; padding: 5px 0; }
        .line {
          flex: none; min-width: 2.2em; height: 2.2em; padding: 0 4px; box-sizing: border-box;
          display: inline-flex; align-items: center; justify-content: center;
          border-radius: 4px; font-weight: 700; white-space: nowrap;
        }
        .lines { flex: none; display: inline-flex; align-items: center; gap: 2px; }
        .arrow { color: var(--secondary-text-color); padding: 0 1px; }
        .walk { color: var(--secondary-text-color); }
        .main { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .conn .main { display: flex; flex-direction: column; }
        .stop, .details { overflow: hidden; text-overflow: ellipsis; }
        .details { font-size: 0.85em; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
        .leave { flex: none; display: flex; flex-direction: column; align-items: flex-end; }
        .caption { font-size: 0.75em; color: var(--secondary-text-color); }
        .time { flex: none; font-weight: 600; white-space: nowrap; font-variant-numeric: tabular-nums; }
        .late { color: var(--error-color, #db4437); }
        .delay { font-size: 0.8em; margin-left: 4px; }
        .cancelled .main { text-decoration: line-through; color: var(--secondary-text-color); }
        .cancelled .line { opacity: 0.5; }
        .empty { color: var(--secondary-text-color); padding: 4px 0; }
      </style>
      <ha-card>
        ${title ? `<div class="title">${esc(title)}</div>` : ""}
        ${body}
      </ha-card>`;
  }
}

if (!customElements.get(CARD_TAG)) {
  customElements.define(CARD_TAG, UhrturmDeparturesCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: CARD_TAG,
    name: "Uhrturm departures",
    description: "Upcoming departures of an Uhrturm Transit departure board or connections of a commute",
    preview: true,
  });
}
