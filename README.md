# my-trmnl

Private TRMNL calendar plugin. It draws a Monday–Sunday week grid from Google Calendar through Composio. It does not use TRMNL's native calendar plugin.

TRMNL X lays plugins out at **1040×780** and scales that to the 1872×1404 panel. The original TRMNL is **800×480**.

## Install on the device

You need a TRMNL account with the Developer add-on, or a BYOD license.

1. Open [TRMNL](https://trmnl.com) → **Plugins** → **Private Plugin**.
2. Name it `Calendar`.
3. Set **Strategy** to **Polling**. Save.
4. Polling URL: `https://trmnl.com/custom_plugin_example_data.json`  
   That URL is only a placeholder so TRMNL has something to poll. The Serverless script replaces the response with the real week.
5. Paste the YAML from `plugin/settings.yml` into **Form Fields**. Save.
6. Open the plugin settings and enter the Composio project API key in **Composio API key**. Do not paste that key into chat.
7. Click **Edit Markup**.
   - **Shared**: paste `plugin/shared.liquid`
   - **Full**: paste `plugin/full.liquid`
   - **Serverless**: choose Node and paste `plugin/serverless.js`
8. Save, **Force refresh**, then add the plugin to the device playlist.

## Keep it in sync

TRMNL refreshes the plugin on its own schedule, as often as every 15 minutes. On each refresh the Serverless script asks Composio for this Monday–Sunday week and redraws the screen. No GitHub Action, webhook pusher, or separate server is required.

Composio is already connected to Google Calendar for this account. The script uses that connection. It never asks for a Google password.

If the screen says **Add Composio key**, the form field is empty. If the refresh fails, turn on Debug Logs on the plugin settings page.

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
