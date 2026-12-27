"""Render the TRMNL Liquid markup into a local HTML preview."""

from __future__ import annotations

import json
from pathlib import Path

from liquid import Environment

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugin"


def render_markup(payload: dict) -> str:
    env = Environment()
    shared = (PLUGIN / "shared.liquid").read_text(encoding="utf-8")
    full = (PLUGIN / "full.liquid").read_text(encoding="utf-8")
    template = env.parse(shared + "\n" + full)
    return template.render(payload)


def render_preview_html(payload: dict, *, device: str = "x") -> str:
    markup = render_markup(payload)
    if device == "og":
        screen_class = "screen screen--og screen--1bit"
        size_note = "TRMNL OG layout size 800×480"
    else:
        screen_class = "screen screen--v2 screen--lg screen--4bit"
        size_note = "TRMNL X plugin layout 1040×780 (device panel 1872×1404, scaled 1.8×)"
    payload_json = json.dumps(payload)
    return f"""<!DOCTYPE html>
<html>
  <head>
    <meta charset="utf-8" />
    <title>TRMNL calendar preview</title>
    <link rel="stylesheet" href="https://trmnl.com/css/latest/plugins.css" />
    <script src="https://trmnl.com/js/latest/plugins.js"></script>
    <style>
      body.environment.trmnl {{
        margin: 0;
        background: #d8d8d8;
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 12px;
        padding: 16px;
        font-family: sans-serif;
      }}
      .preview-note {{
        color: #222;
        font-size: 14px;
      }}
      .screen {{
        overflow: hidden;
        transform: none !important;
      }}
      .screen--v2 {{
        width: 1040px !important;
        height: 780px !important;
      }}
      .screen--og {{
        width: 800px !important;
        height: 480px !important;
      }}
    </style>
  </head>
  <body class="environment trmnl">
    <div class="preview-note">{size_note}</div>
    <div class="{screen_class}">
      <div class="view view--full">
        {markup}
      </div>
    </div>
    <script type="application/json" id="payload">{payload_json}</script>
    <script>
      function fitPreviewScreen() {{
        var screen = document.querySelector(".screen");
        if (!screen) return;
        screen.style.setProperty("transform", "none", "important");
        screen.style.setProperty("margin", "0", "important");
      }}
      document.addEventListener("DOMContentLoaded", fitPreviewScreen);
      window.addEventListener("load", fitPreviewScreen);
    </script>
  </body>
</html>
"""
