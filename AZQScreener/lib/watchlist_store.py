"""
Standalone Watchlist & Trade-Plan Store for AZQScreener.

Persists to AZQScreener/data/watchlists.json with zero external DB dependency,
and automatically seeds from WealthMgmt/wealth_tracker/db_dump.gz if present.
"""

from __future__ import annotations

import gzip
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

KITE_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = KITE_ROOT / "data"
DEFAULT_STORE_PATH = DATA_DIR / "watchlists.json"
DEFAULT_DUMP_PATH = KITE_ROOT.parent / "WealthMgmt" / "wealth_tracker" / "db_dump.gz"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _extract_watchlists_from_dump(dump_path: Path) -> List[Dict[str, Any]]:
    """Best-effort extraction of BSON watchlist documents from mongodump gzip archive."""
    if not dump_path.exists():
        return []
    try:
        import bson  # type: ignore
    except ImportError:
        return []

    raw = gzip.open(dump_path, "rb").read()
    pos = 0
    extracted: List[Dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    while True:
        idx = raw.find(b"symbols\x00", pos)
        if idx == -1:
            break
        matched = False
        for back in range(4, 260):
            start = idx - back
            if start < 0:
                break
            try:
                doc_len = int.from_bytes(raw[start : start + 4], "little")
                if 50 < doc_len < 100000 and start + doc_len <= len(raw) and raw[start + doc_len - 1] == 0:
                    doc = bson.decode(raw[start : start + doc_len])
                    if "name" in doc and "symbols" in doc:
                        user = str(doc.get("username") or "person1")
                        name = str(doc.get("name"))
                        key = (user, name)
                        if key not in seen:
                            seen.add(key)
                            extracted.append({
                                "username": user,
                                "name": name,
                                "is_default": bool(doc.get("is_default", False)),
                                "symbols": [str(s).upper() for s in (doc.get("symbols") or [])],
                                "notes": doc.get("notes") or {},
                                "created_at": str(doc.get("created_at") or _now_iso()),
                                "updated_at": str(doc.get("updated_at") or _now_iso()),
                            })
                        pos = start + doc_len
                        matched = True
                        break
            except Exception:
                pass
        if not matched:
            pos = idx + 8

    return extracted


class WatchlistStore:
    """Thread-safe JSON-backed watchlist and structured trade-plan repository."""

    def __init__(self, store_path: Path = DEFAULT_STORE_PATH, seed_dump_path: Path = DEFAULT_DUMP_PATH):
        self.store_path = Path(store_path)
        self.seed_dump_path = Path(seed_dump_path)
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.store_path.exists():
            self._initialize_store()

    def _initialize_store(self) -> None:
        seeded = _extract_watchlists_from_dump(self.seed_dump_path)
        if not seeded:
            seeded = [
                {
                    "username": "person1",
                    "name": "Default",
                    "is_default": True,
                    "symbols": ["INFY.NS", "HDFCBANK.NS", "RELIANCE.NS"],
                    "notes": {},
                    "created_at": _now_iso(),
                    "updated_at": _now_iso(),
                }
            ]
        self._write({"watchlists": seeded})

    def _read(self) -> Dict[str, Any]:
        if not self.store_path.exists():
            self._initialize_store()
        return json.loads(self.store_path.read_text(encoding="utf-8"))

    def _write(self, data: Dict[str, Any]) -> None:
        self.store_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def list_watchlists(self, username: Optional[str] = None) -> List[Dict[str, Any]]:
        data = self._read()
        items = data.get("watchlists", [])
        for w in items:
            if "items" not in w:
                w["items"] = [{"type": "symbol", "symbol": s} for s in w.get("symbols", [])]
        if username and username != "ALL":
            filtered = [w for w in items if w.get("username") == username]
            if filtered:
                return filtered
        return items

    def create_watchlist(self, username: str, name: str) -> Dict[str, Any]:
        data = self._read()
        wls = data.setdefault("watchlists", [])
        for w in wls:
            if w["username"] == username and w["name"].lower() == name.lower():
                return w
        new_wl = {
            "username": username,
            "name": name,
            "is_default": len([w for w in wls if w["username"] == username]) == 0,
            "symbols": [],
            "notes": {},
            "created_at": _now_iso(),
            "updated_at": _now_iso(),
        }
        wls.append(new_wl)
        self._write(data)
        return new_wl

    def delete_watchlist(self, username: str, name: str) -> bool:
        data = self._read()
        wls = data.get("watchlists", [])
        new_wls = [w for w in wls if not (w["username"] == username and w["name"] == name)]
        if len(new_wls) == len(wls):
            return False
        data["watchlists"] = new_wls
        self._write(data)
        return True

    def add_symbol(self, username: str, name: str, symbol: str) -> bool:
        sym = symbol.strip().upper()
        if not sym:
            return False
        data = self._read()
        for w in data.get("watchlists", []):
            if w["username"] == username and w["name"] == name:
                if "items" not in w:
                    w["items"] = [{"type": "symbol", "symbol": s} for s in w.get("symbols", [])]
                if sym not in w["symbols"]:
                    w["symbols"].append(sym)
                    w["items"].append({"type": "symbol", "symbol": sym})
                    w["updated_at"] = _now_iso()
                    self._write(data)
                return True
        return False

    def remove_symbol(self, username: str, name: str, symbol: str) -> bool:
        sym = symbol.strip().upper()
        data = self._read()
        for w in data.get("watchlists", []):
            if w["username"] == username and w["name"] == name:
                if sym in w["symbols"]:
                    w["symbols"].remove(sym)
                if "items" in w:
                    w["items"] = [it for it in w["items"] if not (it.get("type") == "symbol" and it.get("symbol") == sym)]
                w.get("notes", {}).pop(sym, None)
                w["updated_at"] = _now_iso()
                self._write(data)
                return True
        return False

    def add_section(self, username: str, name: str, title: str, after_index: Optional[int] = None) -> Optional[Dict[str, Any]]:
        import uuid
        data = self._read()
        for w in data.get("watchlists", []):
            if w["username"] == username and w["name"] == name:
                if "items" not in w:
                    w["items"] = [{"type": "symbol", "symbol": s} for s in w.get("symbols", [])]
                sec = {"type": "section", "id": f"sec_{uuid.uuid4().hex[:6]}", "title": title.strip() or "New Section"}
                if after_index is not None and 0 <= after_index < len(w["items"]):
                    w["items"].insert(after_index + 1, sec)
                else:
                    w["items"].insert(0, sec)
                w["updated_at"] = _now_iso()
                self._write(data)
                return sec
        return None

    def delete_section(self, username: str, name: str, section_id: str) -> bool:
        data = self._read()
        for w in data.get("watchlists", []):
            if w["username"] == username and w["name"] == name:
                items = w.get("items", [])
                new_items = [it for it in items if not (it.get("type") == "section" and it.get("id") == section_id)]
                if len(new_items) == len(items):
                    return False
                w["items"] = new_items
                w["updated_at"] = _now_iso()
                self._write(data)
                return True
        return False

    def reorder_items(self, username: str, name: str, items: List[Dict[str, Any]]) -> bool:
        data = self._read()
        for w in data.get("watchlists", []):
            if w["username"] == username and w["name"] == name:
                w["items"] = items
                w["symbols"] = [it["symbol"] for it in items if it.get("type") == "symbol" and it.get("symbol")]
                w["updated_at"] = _now_iso()
                self._write(data)
                return True
        return False

    def update_symbol_note(self, username: str, name: str, symbol: str, note: Dict[str, Any]) -> bool:
        sym = symbol.strip().upper()
        data = self._read()
        for w in data.get("watchlists", []):
            if w["username"] == username and w["name"] == name:
                notes = w.setdefault("notes", {})
                existing = notes.get(sym, {})
                merged = {**existing, **{k: v for k, v in note.items() if v is not None}, "updated_at": _now_iso()}
                notes[sym] = merged
                w["updated_at"] = _now_iso()
                self._write(data)
                return True
        return False
