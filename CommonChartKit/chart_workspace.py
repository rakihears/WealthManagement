"""
Persistent Chart Defaults & Drawing Objects Store for AZQScreener.

Supports both interactive UI drawing tools (Trendline, Horizontal S/R Line, Zone Box)
and live agent-driven additions/updates via REST API.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Dict, List

KITE_ROOT = Path(__file__).resolve().parent.parent
DEFAULTS_FILE = KITE_ROOT / "data" / "chart_defaults.json"
DRAWINGS_FILE = KITE_ROOT / "data" / "drawings.json"
LAYOUTS_FILE = KITE_ROOT / "data" / "symbol_layouts.json"

INITIAL_CHART_DEFAULTS: Dict[str, Any] = {
    "chart_engine": "lightweight",  # "lightweight" | "echarts" | "tradingview_widget" | "plotly"
    "chart_style": "candlestick",
    "period": "1y",
    "interval": "1d",
    "scale_mode": "auto",  # "auto" | "log"
    "default_panes": 1,
    "show_subpanes": True,
    "up_color": "#10b981",
    "down_color": "#ef4444",
    "default_overlays": {
        "ema20": True,
        "ema50": True,
        "ema200": True,
        "patterns": True,
        "volume": True,
    },
    "drawing_defaults": {
        "hline_color": "#f59e0b",
        "trendline_color": "#38bdf8",
        "box_color": "rgba(99, 102, 241, 0.18)",
    },
}


class ChartWorkspaceStore:
    """JSON-backed persistence for chart defaults and per-symbol drawings."""

    def __init__(
        self,
        defaults_path: Path = DEFAULTS_FILE,
        drawings_path: Path = DRAWINGS_FILE,
        layouts_path: Path = LAYOUTS_FILE,
    ):
        self.defaults_path = Path(defaults_path)
        self.drawings_path = Path(drawings_path)
        self.layouts_path = Path(layouts_path)
        self.defaults_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.defaults_path.exists():
            self.defaults_path.write_text(json.dumps(INITIAL_CHART_DEFAULTS, indent=2), encoding="utf-8")
        if not self.drawings_path.exists():
            self.drawings_path.write_text(json.dumps({}, indent=2), encoding="utf-8")
        if not self.layouts_path.exists():
            self.layouts_path.write_text(json.dumps({}, indent=2), encoding="utf-8")

    def get_defaults(self) -> Dict[str, Any]:
        return json.loads(self.defaults_path.read_text(encoding="utf-8"))

    def update_defaults(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        cur = self.get_defaults()
        for k, v in patch.items():
            if isinstance(v, dict) and isinstance(cur.get(k), dict):
                cur[k] = {**cur[k], **v}
            elif v is not None:
                cur[k] = v
        self.defaults_path.write_text(json.dumps(cur, indent=2), encoding="utf-8")
        return cur

    def _read_drawings(self) -> Dict[str, List[Dict[str, Any]]]:
        return json.loads(self.drawings_path.read_text(encoding="utf-8"))

    def _write_drawings(self, data: Dict[str, List[Dict[str, Any]]]) -> None:
        self.drawings_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def list_drawings(self, symbol: str) -> List[Dict[str, Any]]:
        return self._read_drawings().get(symbol.strip().upper(), [])

    def add_drawing(self, symbol: str, drawing: Dict[str, Any]) -> Dict[str, Any]:
        sym = symbol.strip().upper()
        data = self._read_drawings()
        items = data.setdefault(sym, [])
        obj = {"id": drawing.get("id") or uuid.uuid4().hex[:8], **drawing}
        items.append(obj)
        self._write_drawings(data)
        return obj

    def update_drawing(self, symbol: str, drawing_id: str, patch: Dict[str, Any]) -> Dict[str, Any] | None:
        sym = symbol.strip().upper()
        data = self._read_drawings()
        items = data.get(sym, [])
        for idx, d in enumerate(items):
            if d.get("id") == drawing_id:
                updated = {**d, **{k: v for k, v in patch.items() if v is not None}}
                items[idx] = updated
                self._write_drawings(data)
                return updated
        return None

    def delete_drawing(self, symbol: str, drawing_id: str) -> bool:
        sym = symbol.strip().upper()
        data = self._read_drawings()
        items = data.get(sym, [])
        new_items = [d for d in items if d.get("id") != drawing_id]
        if len(new_items) == len(items):
            return False
        data[sym] = new_items
        self._write_drawings(data)
        return True

    def clear_drawings(self, symbol: str) -> None:
        sym = symbol.strip().upper()
        data = self._read_drawings()
        data[sym] = []
        self._write_drawings(data)

    # --- Named Per-Symbol Chart Layouts ---
    def _read_layouts(self) -> Dict[str, List[Dict[str, Any]]]:
        return json.loads(self.layouts_path.read_text(encoding="utf-8"))

    def _write_layouts(self, data: Dict[str, List[Dict[str, Any]]]) -> None:
        self.layouts_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def list_symbol_layouts(self, symbol: str) -> List[Dict[str, Any]]:
        return self._read_layouts().get(symbol.strip().upper(), [])

    def save_symbol_layout(self, symbol: str, name: str, drawings: List[Dict[str, Any]], indicators: List[str]) -> Dict[str, Any]:
        sym = symbol.strip().upper()
        data = self._read_layouts()
        items = data.setdefault(sym, [])
        layout = {"name": name.strip(), "drawings": drawings, "indicators": indicators}
        for i, existing in enumerate(items):
            if existing.get("name", "").lower() == layout["name"].lower():
                items[i] = layout
                self._write_layouts(data)
                return layout
        items.append(layout)
        self._write_layouts(data)
        return layout

    def delete_symbol_layout(self, symbol: str, name: str) -> bool:
        sym = symbol.strip().upper()
        data = self._read_layouts()
        items = data.get(sym, [])
        new_items = [x for x in items if x.get("name", "").lower() != name.lower()]
        if len(new_items) == len(items):
            return False
        data[sym] = new_items
        self._write_layouts(data)
        return True
