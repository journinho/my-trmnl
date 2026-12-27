// TRMNL Serverless (Node 20). Runs on every plugin refresh and returns the week grid.
// The Composio For You consumer key comes from the plugin form field, never from markup.
// Calendar reads go through Composio Connect MCP, not the Platform tools-execute API.

const MCP_URL = "https://connect.composio.dev/mcp";
const MCP_PROTOCOL = "2025-03-26";

const TZ = "Europe/Brussels";
const GRID_START = 8 * 60;
const GRID_END = 20 * 60;
const MAX_ALL_DAY_LANES = 3;

function field(input, key) {
  const values =
    (input && input.trmnl && input.trmnl.plugin_settings && input.trmnl.plugin_settings.custom_fields_values) ||
    {};
  return (values[key] || "").trim();
}

function brusselsParts(date) {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: TZ,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    weekday: "short",
    hourCycle: "h23",
  }).formatToParts(date);
  const get = (type) => parts.find((part) => part.type === type).value;
  return {
    year: Number(get("year")),
    month: Number(get("month")),
    day: Number(get("day")),
    hour: Number(get("hour")),
    minute: Number(get("minute")),
    weekday: get("weekday"),
  };
}

function mondayOf(parts) {
  const utc = Date.UTC(parts.year, parts.month - 1, parts.day);
  const weekday = new Date(utc).getUTCDay();
  const delta = weekday === 0 ? 6 : weekday - 1;
  return new Date(utc - delta * 86400000);
}

function isoDate(date) {
  return date.toISOString().slice(0, 10);
}

function addDays(date, days) {
  return new Date(date.getTime() + days * 86400000);
}

function brusselsMidnightStamp(day) {
  const probe = new Date(Date.UTC(day.getUTCFullYear(), day.getUTCMonth(), day.getUTCDate(), 12, 0, 0));
  const parts = brusselsParts(probe);
  const asUtc = Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour, parts.minute);
  const offsetMin = Math.round((asUtc - probe.getTime()) / 60000);
  const sign = offsetMin >= 0 ? "+" : "-";
  const abs = Math.abs(offsetMin);
  const hh = String(Math.floor(abs / 60)).padStart(2, "0");
  const mm = String(abs % 60).padStart(2, "0");
  return `${isoDate(day)}T00:00:00${sign}${hh}:${mm}`;
}

function selfDeclined(event) {
  return (event.attendees || []).some((attendee) => attendee.self && attendee.responseStatus === "declined");
}

function skip(event) {
  return event.status === "cancelled" || event.eventType === "workingLocation" || selfDeclined(event);
}

function bounds(event) {
  if (event.start && event.start.date) {
    return {
      allDay: true,
      start: new Date(`${event.start.date}T00:00:00Z`),
      end: new Date(`${(event.end && event.end.date) || event.start.date}T00:00:00Z`),
      startDay: event.start.date,
      endDay: (event.end && event.end.date) || event.start.date,
    };
  }
  return {
    allDay: false,
    start: new Date(event.start.dateTime),
    end: new Date((event.end && event.end.dateTime) || event.start.dateTime),
  };
}

function pct(value) {
  return Math.max(0, Math.min(100, value)).toFixed(2);
}

function pack(events) {
  const ordered = [...events].sort((a, b) => a.startMin - b.startMin || a.endMin - b.endMin);
  let active = [];
  let cluster = [];
  const flush = () => {
    if (!cluster.length) return;
    const cols = Math.max(...cluster.map((item) => item.col)) + 1;
    for (const item of cluster) {
      item.left = pct((item.col * 100) / cols);
      item.width = pct(100 / cols - 1.5);
    }
    cluster = [];
  };
  for (const event of ordered) {
    active = active.filter((item) => item.endMin > event.startMin);
    if (!active.length) flush();
    const used = new Set(active.map((item) => item.col));
    let col = 0;
    while (used.has(col)) col += 1;
    event.col = col;
    active.push(event);
    cluster.push(event);
  }
  flush();
}

function redact(text) {
  return String(text || "").replace(/ck_[A-Za-z0-9]+/g, "[redacted]");
}

function parseMcpBody(text, contentType) {
  const raw = String(text || "").trim();
  if (!raw) return null;
  if ((contentType || "").includes("text/event-stream") || raw.startsWith("event:") || raw.startsWith("data:")) {
    const messages = [];
    for (const block of raw.split(/\n\n/)) {
      const data = block
        .split(/\n/)
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).trim())
        .join("");
      if (data) messages.push(JSON.parse(data));
    }
    return messages.length ? messages[messages.length - 1] : null;
  }
  return JSON.parse(raw);
}

function rpcResult(message) {
  if (!message) throw new Error("Composio MCP returned an empty response");
  if (message.error) {
    throw new Error(`Composio MCP error: ${redact(message.error.message || "request failed")}`);
  }
  return message.result;
}

function toolPayload(result) {
  if (!result) throw new Error("Composio MCP tool returned no result");
  if (result.isError) {
    const text = (result.content || []).map((part) => part.text || "").join(" ");
    throw new Error(`Composio MCP tool failed: ${redact(text) || "unknown error"}`);
  }
  if (result.structuredContent) return result.structuredContent;
  const text = (result.content || []).filter((part) => part.type === "text").map((part) => part.text).join("");
  if (!text) return result;
  try {
    return JSON.parse(text);
  } catch (err) {
    throw new Error("Composio MCP tool returned non-JSON content");
  }
}

function eventItems(toolResult) {
  const root = toolResult && toolResult.data ? toolResult.data : toolResult;
  const response = root && root.response ? root.response : root;
  if (response && response.successful === false) {
    throw new Error(`Calendar listing failed: ${redact(response.error || "unknown error")}`);
  }
  const data = response && response.data ? response.data : response;
  return {
    items: (data && data.items) || [],
    nextPageToken: data && data.nextPageToken,
  };
}

async function mcpRequest(consumerKey, sessionId, payload, fetchImpl) {
  const headers = {
    "Content-Type": "application/json",
    Accept: "application/json, text/event-stream",
    "x-consumer-api-key": consumerKey,
  };
  if (sessionId) headers["Mcp-Session-Id"] = sessionId;
  const response = await fetchImpl(MCP_URL, {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
  });
  const text = await response.text();
  if (!response.ok && response.status !== 202) {
    throw new Error(`Composio MCP HTTP ${response.status}`);
  }
  const nextSession = response.headers && response.headers.get ? response.headers.get("mcp-session-id") : null;
  const contentType = response.headers && response.headers.get ? response.headers.get("content-type") : "";
  return { message: text ? parseMcpBody(text, contentType) : null, sessionId: nextSession || sessionId };
}

async function openMcpSession(consumerKey, fetchImpl) {
  const initialized = await mcpRequest(
    consumerKey,
    null,
    {
      jsonrpc: "2.0",
      id: 1,
      method: "initialize",
      params: {
        protocolVersion: MCP_PROTOCOL,
        capabilities: {},
        clientInfo: { name: "trmnl-calendar", version: "1.0.0" },
      },
    },
    fetchImpl,
  );
  rpcResult(initialized.message);
  await mcpRequest(
    consumerKey,
    initialized.sessionId,
    { jsonrpc: "2.0", method: "notifications/initialized" },
    fetchImpl,
  );
  return initialized.sessionId;
}

function listArgs(calendarId, timeMin, timeMax, pageToken) {
  const args = {
    calendarId,
    timeMin,
    timeMax,
    timeZone: TZ,
    singleEvents: true,
    orderBy: "startTime",
    maxResults: 100,
    fields: "items(status,summary,start,end,eventType,attendees),nextPageToken",
  };
  if (pageToken) args.pageToken = pageToken;
  return args;
}

async function executeListings(consumerKey, sessionId, jobs, fetchImpl) {
  const called = await mcpRequest(
    consumerKey,
    sessionId,
    {
      jsonrpc: "2.0",
      id: 2,
      method: "tools/call",
      params: {
        name: "COMPOSIO_MULTI_EXECUTE_TOOL",
        arguments: {
          tools: jobs.map((job) => ({ tool_slug: "GOOGLECALENDAR_EVENTS_LIST", arguments: job.args })),
          sync_response_to_workbench: false,
          thought: "List this week's Google Calendar events.",
          current_step: "FETCHING_EVENTS",
        },
      },
    },
    fetchImpl,
  );
  const payload = toolPayload(rpcResult(called.message));
  const data = payload.data || payload;
  if (payload.successful === false) {
    throw new Error(`Composio MCP execute failed: ${redact(payload.error || "unknown error")}`);
  }
  return data.results || [];
}

async function fetchWeek(consumerKey, timeMin, timeMax, fetchImpl) {
  const sessionId = await openMcpSession(consumerKey, fetchImpl);
  const jobs = [
    { calendarId: "primary", args: listArgs("primary", timeMin, timeMax) },
    { calendarId: "holiday", args: listArgs("en.be#holiday@group.v.calendar.google.com", timeMin, timeMax) },
  ];
  const results = await executeListings(consumerKey, sessionId, jobs, fetchImpl);
  const primary = results[0];
  if (!primary || primary.error || (primary.response && primary.response.successful === false)) {
    throw new Error("Primary calendar listing failed");
  }
  const events = eventItems(primary).items;
  let holidays = [];
  const holiday = results[1];
  if (holiday && !holiday.error && !(holiday.response && holiday.response.successful === false)) {
    try {
      holidays = eventItems(holiday).items;
    } catch (err) {
      holidays = [];
    }
  }
  return { events, holidays };
}

function shape(events, holidays, now) {
  const parts = brusselsParts(now);
  const monday = mondayOf(parts);
  const sunday = addDays(monday, 6);
  const days = [];
  for (let i = 0; i < 7; i += 1) {
    const day = addDays(monday, i);
    const dayParts = brusselsParts(new Date(Date.UTC(day.getUTCFullYear(), day.getUTCMonth(), day.getUTCDate(), 12)));
    days.push({
      date: isoDate(day),
      weekday: dayParts.weekday.toUpperCase().slice(0, 3),
      day_number: String(day.getUTCDate()),
      is_today: isoDate(day) === `${parts.year}-${String(parts.month).padStart(2, "0")}-${String(parts.day).padStart(2, "0")}`,
      events: [],
    });
  }

  const prepared = [];
  for (const [kind, list] of [
    ["holiday", holidays],
    ["event", events],
  ]) {
    for (const event of list) {
      if (kind === "event" && skip(event)) continue;
      if (!event.start || (!event.start.date && !event.start.dateTime)) continue;
      prepared.push({ kind, event, ...bounds(event), title: (event.summary || "Busy").trim() || "Busy" });
    }
  }

  const allDay = [];
  const seen = new Set();
  for (const item of prepared) {
    if (!item.allDay || seen.has(item.title)) continue;
    const startCol = Math.max(0, Math.round((Date.parse(`${item.startDay}T00:00:00Z`) - monday.getTime()) / 86400000));
    const endCol = Math.min(7, Math.round((Date.parse(`${item.endDay}T00:00:00Z`) - monday.getTime()) / 86400000));
    if (startCol >= endCol) continue;
    seen.add(item.title);
    allDay.push({ title: item.title, start_col: startCol, span: endCol - startCol, holiday: item.kind === "holiday" });
  }

  const lanes = Array.from({ length: MAX_ALL_DAY_LANES }, () => []);
  const bars = [];
  for (const bar of allDay.sort((a, b) => a.start_col - b.start_col || b.span - a.span)) {
    const end = bar.start_col + bar.span;
    const lane = lanes.findIndex((occupied) => occupied.every(([s, e]) => end <= s || bar.start_col >= e));
    if (lane < 0) continue;
    lanes[lane].push([bar.start_col, end]);
    bars.push({ title: bar.title, start_col: bar.start_col + 1, span: bar.span, lane: lane + 1, holiday: bar.holiday });
  }

  for (const day of days) {
    const rows = [];
    for (const item of prepared) {
      if (item.allDay) continue;
      const startParts = brusselsParts(item.start);
      const endParts = brusselsParts(item.end);
      const startDay = `${startParts.year}-${String(startParts.month).padStart(2, "0")}-${String(startParts.day).padStart(2, "0")}`;
      if (startDay !== day.date && !(item.start < new Date(`${day.date}T23:59:59`) && item.end > new Date(`${day.date}T00:00:00`))) {
        // Keep events that overlap this Brussels day.
      }
      const dayStart = `${day.date}`;
      const eventStartDay = `${startParts.year}-${String(startParts.month).padStart(2, "0")}-${String(startParts.day).padStart(2, "0")}`;
      const eventEndDay = `${endParts.year}-${String(endParts.month).padStart(2, "0")}-${String(endParts.day).padStart(2, "0")}`;
      if (eventEndDay < dayStart || eventStartDay > dayStart) continue;
      let startMin = eventStartDay === dayStart ? startParts.hour * 60 + startParts.minute : 0;
      let endMin = eventEndDay === dayStart ? endParts.hour * 60 + endParts.minute : 24 * 60;
      if (endMin <= GRID_START || startMin >= GRID_END) continue;
      const visibleStart = Math.max(startMin, GRID_START);
      const visibleEnd = Math.min(Math.max(endMin, visibleStart + 20), GRID_END);
      rows.push({
        title: item.title,
        time: `${String(startParts.hour).padStart(2, "0")}:${String(startParts.minute).padStart(2, "0")}`,
        startMin,
        endMin,
        top: pct(((visibleStart - GRID_START) * 100) / (GRID_END - GRID_START)),
        height: pct(((visibleEnd - visibleStart) * 100) / (GRID_END - GRID_START)),
        left: "0.00",
        width: "98.50",
        col: 0,
      });
    }
    pack(rows);
    day.events = rows.map((row) => ({
      title: row.title,
      time: row.time,
      top: row.top,
      height: row.height,
      left: row.left,
      width: row.width,
    }));
  }

  const hours = [];
  for (let hour = 8; hour < 20; hour += 1) {
    hours.push({ label: `${String(hour).padStart(2, "0")}:00`, top: pct(((hour - 8) * 100) / 12) });
  }
  const nowMin = parts.hour * 60 + parts.minute;
  const todayIso = `${parts.year}-${String(parts.month).padStart(2, "0")}-${String(parts.day).padStart(2, "0")}`;
  const inWeek = todayIso >= isoDate(monday) && todayIso <= isoDate(sunday);
  const monthName = monday.toLocaleString("en-GB", { month: "short", timeZone: "UTC" });
  const endMonth = sunday.toLocaleString("en-GB", { month: "short", timeZone: "UTC" });

  return {
    timezone: TZ,
    updated_at: `${parts.weekday} ${parts.day} ${now.toLocaleString("en-GB", { month: "short", timeZone: TZ })}, ${String(parts.hour).padStart(2, "0")}:${String(parts.minute).padStart(2, "0")}`,
    heading: `${monday.getUTCDate()} ${monthName} – ${sunday.getUTCDate()} ${endMonth}`,
    week_label: monthName === endMonth ? `${monday.toLocaleString("en-GB", { month: "long", timeZone: "UTC" })} ${monday.getUTCFullYear()}` : `${monthName}–${endMonth} ${sunday.getUTCFullYear()}`,
    days,
    all_day: bars,
    all_day_lanes: Math.max(1, ...bars.map((bar) => bar.lane), 1),
    hours,
    now_top: inWeek && nowMin >= GRID_START && nowMin <= GRID_END ? pct(((nowMin - GRID_START) * 100) / (GRID_END - GRID_START)) : null,
    has_events: bars.length > 0 || days.some((day) => day.events.length > 0),
  };
}

async function run(input) {
  const consumerKey = field(input, "composio_consumer_key") || field(input, "composio_api_key");
  if (!consumerKey) {
    return {
      timezone: TZ,
      heading: "Calendar",
      week_label: "Add Composio key",
      days: [],
      all_day: [],
      all_day_lanes: 1,
      hours: [],
      has_events: false,
      updated_at: "Missing key",
    };
  }
  const now = new Date();
  const parts = brusselsParts(now);
  const monday = mondayOf(parts);
  const nextMonday = addDays(monday, 7);
  const timeMin = brusselsMidnightStamp(monday);
  const timeMax = brusselsMidnightStamp(nextMonday);
  const fetchImpl = (input && input.fetch) || fetch;
  const week = await fetchWeek(consumerKey, timeMin, timeMax, fetchImpl);
  return shape(week.events, week.holidays, now);
}

if (typeof module !== "undefined") {
  module.exports = { run, parseMcpBody, fetchWeek, shape, redact };
}
