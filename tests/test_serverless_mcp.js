const assert = require("node:assert/strict");
const { run, parseMcpBody, fetchWeek } = require("../plugin/serverless.js");

const SECRET = "sk_live_arbitrary_secret_9f3a";
const EVENT_DETAIL = "Weekly Leadership Meeting with private notes";

function assertSafe(err) {
  const text = String(err && err.message ? err.message : err);
  assert.equal(text.includes(SECRET), false);
  assert.equal(text.includes(EVENT_DETAIL), false);
  return true;
}

function jsonResponse(body, extraHeaders) {
  const headers = new Map(Object.entries({ "content-type": "application/json", ...(extraHeaders || {}) }));
  return {
    ok: true,
    status: 200,
    headers: { get: (name) => headers.get(name.toLowerCase()) || headers.get(name) || null },
    text: async () => JSON.stringify(body),
  };
}

function sseResponse(body, extraHeaders) {
  const headers = new Map(Object.entries({ "content-type": "text/event-stream", ...(extraHeaders || {}) }));
  return {
    ok: true,
    status: 200,
    headers: { get: (name) => headers.get(name.toLowerCase()) || null },
    text: async () => `event: message\ndata: ${JSON.stringify(body)}\n\n`,
  };
}

function listing(items) {
  return {
    successful: true,
    data: {
      results: [
        { index: 0, tool_slug: "GOOGLECALENDAR_EVENTS_LIST", response: { successful: true, data: { items } } },
        { index: 1, tool_slug: "GOOGLECALENDAR_EVENTS_LIST", response: { successful: true, data: { items: [] } } },
      ],
    },
  };
}

async function testInitializeAndList() {
  const calls = [];
  const fetchImpl = async (url, options) => {
    calls.push({ url, headers: options.headers, body: JSON.parse(options.body) });
    assert.equal(url, "https://connect.composio.dev/mcp");
    assert.equal(options.headers["x-consumer-api-key"], "test-consumer-key");
    assert.equal(options.headers["x-api-key"], undefined);
    const payload = JSON.parse(options.body);
    if (payload.method === "initialize") {
      return jsonResponse(
        { jsonrpc: "2.0", id: 1, result: { protocolVersion: "2025-03-26", capabilities: {} } },
        { "mcp-session-id": "sess-1" },
      );
    }
    if (payload.method === "notifications/initialized") {
      assert.equal(options.headers["Mcp-Session-Id"], "sess-1");
      return jsonResponse({});
    }
    if (payload.method === "tools/call") {
      assert.equal(payload.params.name, "COMPOSIO_MULTI_EXECUTE_TOOL");
      const slugs = payload.params.arguments.tools.map((tool) => tool.tool_slug);
      assert.deepEqual(slugs, ["GOOGLECALENDAR_EVENTS_LIST", "GOOGLECALENDAR_EVENTS_LIST"]);
      assert.equal(payload.params.arguments.tools[0].arguments.calendarId, "primary");
      assert.equal(payload.params.arguments.tools[1].arguments.calendarId, "en.be#holiday@group.v.calendar.google.com");
      return sseResponse({
        jsonrpc: "2.0",
        id: 2,
        result: { content: [{ type: "text", text: JSON.stringify(listing([{ summary: "Standup", start: { dateTime: "2026-12-28T09:30:00+01:00" }, end: { dateTime: "2026-12-28T09:45:00+01:00" } }])) }] },
      });
    }
    throw new Error(`unexpected method ${payload.method}`);
  };

  const week = await fetchWeek("test-consumer-key", "2026-12-28T00:00:00+01:00", "2027-01-04T00:00:00+01:00", fetchImpl);
  assert.equal(week.events[0].summary, "Standup");
  assert.deepEqual(week.holidays, []);
  assert.equal(calls.length, 3);
  assert.equal(calls.some((call) => call.url.includes("backend.composio.dev")), false);
}

async function testHolidayFailureKeepsPrimary() {
  const fetchImpl = async (_url, options) => {
    const payload = JSON.parse(options.body);
    if (payload.method === "initialize") {
      return jsonResponse({ jsonrpc: "2.0", id: 1, result: {} }, { "mcp-session-id": "sess-2" });
    }
    if (payload.method === "notifications/initialized") return jsonResponse({});
    return jsonResponse({
      jsonrpc: "2.0",
      id: 2,
      result: {
        content: [
          {
            type: "text",
            text: JSON.stringify({
              successful: true,
              data: {
                results: [
                  { index: 0, response: { successful: true, data: { items: [{ summary: "Standup" }] } } },
                  { index: 1, error: "holiday calendar unavailable", response: { successful: false } },
                ],
              },
            }),
          },
        ],
      },
    });
  };
  const week = await fetchWeek("test-consumer-key", "2026-12-28T00:00:00+01:00", "2027-01-04T00:00:00+01:00", fetchImpl);
  assert.equal(week.events.length, 1);
  assert.deepEqual(week.holidays, []);
}

async function testHttpErrorDoesNotEchoKey() {
  const fetchImpl = async () => ({
    ok: false,
    status: 401,
    headers: { get: () => "application/json" },
    text: async () => `unauthorized ${SECRET} ${EVENT_DETAIL}`,
  });
  await assert.rejects(() => fetchWeek("test-consumer-key", "a", "b", fetchImpl), (err) => {
    assertSafe(err);
    assert.match(String(err.message), /HTTP 401/);
    return true;
  });
}

async function testRemoteErrorsStayPrivate() {
  const cases = [
    {
      name: "rpc",
      body: { jsonrpc: "2.0", id: 1, error: { message: `${SECRET} ${EVENT_DETAIL}` } },
    },
    {
      name: "tool",
      afterInit: true,
      body: {
        jsonrpc: "2.0",
        id: 2,
        result: { isError: true, content: [{ type: "text", text: `${SECRET} ${EVENT_DETAIL}` }] },
      },
    },
    {
      name: "execute",
      afterInit: true,
      body: {
        jsonrpc: "2.0",
        id: 2,
        result: { structuredContent: { successful: false, error: `${SECRET} ${EVENT_DETAIL}` } },
      },
    },
    {
      name: "listing",
      afterInit: true,
      body: {
        jsonrpc: "2.0",
        id: 2,
        result: {
          structuredContent: {
            successful: true,
            data: {
              results: [
                { index: 0, response: { successful: false, error: `${SECRET} ${EVENT_DETAIL}` } },
              ],
            },
          },
        },
      },
    },
  ];

  for (const item of cases) {
    const fetchImpl = async (_url, options) => {
      const payload = JSON.parse(options.body);
      if (item.afterInit && payload.method === "initialize") {
        return jsonResponse({ jsonrpc: "2.0", id: 1, result: {} }, { "mcp-session-id": "sess-err" });
      }
      if (item.afterInit && payload.method === "notifications/initialized") return jsonResponse({});
      return jsonResponse(item.body);
    };
    await assert.rejects(() => fetchWeek("test-consumer-key", "a", "b", fetchImpl), (err) => {
      assertSafe(err);
      return true;
    });
  }
}

async function testOldApiKeyFieldMakesNoRequest() {
  let calls = 0;
  const screen = await run({
    fetch: async () => {
      calls += 1;
      throw new Error("network request should not run");
    },
    trmnl: { plugin_settings: { custom_fields_values: { composio_api_key: "legacy-platform-key" } } },
  });
  assert.equal(calls, 0);
  assert.equal(screen.week_label, "Add Composio key");
  assert.equal(screen.updated_at, "Missing key");
  assert.equal(screen.has_events, false);
}

async function testRunUsesMockedWeek() {
  const fetchImpl = async (_url, options) => {
    const payload = JSON.parse(options.body);
    if (payload.method === "initialize") {
      return jsonResponse({ jsonrpc: "2.0", id: 1, result: {} }, { "mcp-session-id": "sess-3" });
    }
    if (payload.method === "notifications/initialized") return jsonResponse({});
    return jsonResponse({
      jsonrpc: "2.0",
      id: 2,
      result: {
        structuredContent: listing([
          {
            status: "confirmed",
            summary: "Standup",
            start: { dateTime: "2026-12-22T09:30:00+01:00" },
            end: { dateTime: "2026-12-22T09:45:00+01:00" },
          },
        ]),
      },
    });
  };
  const screen = await run({
    fetch: fetchImpl,
    trmnl: { plugin_settings: { custom_fields_values: { composio_consumer_key: "test-consumer-key" } } },
  });
  assert.equal(screen.days[0].weekday, "MON");
  assert.equal(screen.has_events, true);
}

function testSseParse() {
  const parsed = parseMcpBody('event: message\ndata: {"jsonrpc":"2.0","id":1,"result":{"ok":true}}\n\n', "text/event-stream");
  assert.equal(parsed.result.ok, true);
}

function testUnreadableBodyStaysPrivate() {
  assert.throws(() => parseMcpBody(`not-json ${SECRET} ${EVENT_DETAIL}`, "application/json"), (err) => {
    assertSafe(err);
    return true;
  });
}

(async () => {
  testSseParse();
  testUnreadableBodyStaysPrivate();
  await testInitializeAndList();
  await testHolidayFailureKeepsPrimary();
  await testHttpErrorDoesNotEchoKey();
  await testRemoteErrorsStayPrivate();
  await testOldApiKeyFieldMakesNoRequest();
  await testRunUsesMockedWeek();
  console.log("ok");
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
