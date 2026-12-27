# my-trmnl

Private TRMNL calendar plugin. It draws a Sunday–Saturday week grid from Google Calendar through Composio. It does not use TRMNL's native calendar plugin.

TRMNL X lays plugins out at **1040×780** and scales that to the 1872×1404 panel. The original TRMNL is **800×480**.

## Install on the device

You need a TRMNL account with the Developer add-on, or a BYOD license.

1. Open [TRMNL](https://trmnl.com) → **Plugins** → **Private Plugin**.
2. Name it `Calendar`.
3. Set **Strategy** to **Webhook**. Save.
4. Copy the **Webhook URL** from the plugin settings. That URL is the sync target. Do not paste it into chat.
5. Click **Edit Markup**.
   - **Shared** tab: paste `plugin/shared.liquid`
   - **Full** tab: paste `plugin/full.liquid`
6. Save, then add the plugin to the device playlist.

The first screen stays empty until a sync push arrives.

## Keep it in sync

The calendar stays current by pushing a fresh week to that webhook. TRMNL then redraws the device on its next check-in. A push can land about every 15 minutes.

This repo includes a GitHub Action, `.github/workflows/sync-calendar.yml`, that runs every 30 minutes and on **Run workflow**.

In the GitHub repo: **Settings → Secrets and variables → Actions**, add:

| Secret | What to put there |
| --- | --- |
| `TRMNL_WEBHOOK_URL` | The webhook URL from the private plugin |
| `COMPOSIO_API_KEY` | A Composio project API key from the Composio dashboard |
| `COMPOSIO_CONNECTED_ACCOUNT_ID` | Optional. Use this if Composio needs the connected Google Calendar account id |

Do not paste those values into chat or commit them.

Then open **Actions → Sync TRMNL calendar → Run workflow**. After it succeeds, click **Force refresh** on the plugin and confirm the week grid.

Scheduled runs start after this workflow is on the default branch.

Composio is already connected to Google Calendar for this account. The Action uses that connection through the Composio API. It never asks for a Google password or token.

## Local preview

```bash
python3 -m pip install python-liquid
python3 src/build_preview.py --snapshot preview/live-events.json --device x
python3 -m http.server 8000 --directory preview/out
```

## Tests

```bash
python3 -m unittest tests/test_transform.py
```
