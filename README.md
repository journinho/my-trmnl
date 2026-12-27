# my-trmnl

Private TRMNL calendar plugin for a TRMNL X. It reads Google Calendar through Composio and draws a seven-day week view. It does not use TRMNL's native calendar plugin.

## What TRMNL expects

A private plugin can poll a public URL, receive a webhook, or use static JSON. This project uses **Polling**:

1. TRMNL GETs a public HTTPS URL on each refresh (as often as every 15 minutes).
2. The response must be JSON under 100 KB. Root keys become Liquid variables.
3. Markup is Liquid in the Full layout tab. TRMNL wraps it in the screen/view chrome.

Screen sizes:

- **TRMNL X:** panel 1872×1404, 16 greys. Plugins lay out at **1040×780** and scale 1.8×. Landscape is the default.
- **TRMNL OG:** **800×480**. The same markup stacks the seven days as rows on that smaller layout.

TRMNL refuses polling URLs on private addresses such as `192.168.x.x` or `127.0.0.1`. The JSON endpoint has to be on the public internet.

## Local preview

```bash
python3 -m pip install python-liquid
python3 src/build_preview.py --device x
python3 -m http.server 8000 --directory preview/out
```

Open `http://127.0.0.1:8000`. The sample fixture uses invented events. To preview a real snapshot, pass `--snapshot path/to/events.json`.

## Live data through Composio

The fetch code calls Composio tool `GOOGLECALENDAR_EVENTS_LIST` on the already connected Google Calendar account. It never asks for a Google token.

On the machine that will answer TRMNL, set:

- `COMPOSIO_API_KEY` — Composio project API key
- `COMPOSIO_USER_ID` and/or `COMPOSIO_CONNECTED_ACCOUNT_ID` — so Composio uses the connected calendar
- optional `TRMNL_POLL_TOKEN` — shared secret TRMNL sends as `Authorization: Bearer …`

Then:

```bash
python3 src/server.py
```

`GET /calendar.json` returns the Liquid payload. `GET /` is the local preview.

## TRMNL plugin settings

These steps stay with the device owner. This repo does not create the TRMNL plugin or host the URL.

1. Host `src/server.py` on a public HTTPS URL. A free host is enough; do not put the Composio key in the plugin markup.
2. In TRMNL: Plugins → Private Plugin. Strategy: **Polling**. Polling verb: **GET**.
3. Polling URL: `https://YOUR-HOST/calendar.json`
4. If you set `TRMNL_POLL_TOKEN`, add header: `Authorization: Bearer YOUR-TOKEN`
5. Paste `plugin/full.liquid` into the Full markup tab and `plugin/shared.liquid` into Shared.
6. Force refresh, then add the plugin to the device playlist.

Webhook is the fallback if you cannot host a public URL: a scheduled job would fetch Composio and POST `{"merge_variables": ...}` to the plugin webhook URL. Polling is the better fit here because the calendar changes through the day.

## Tests

```bash
python3 -m unittest tests/test_transform.py
```
