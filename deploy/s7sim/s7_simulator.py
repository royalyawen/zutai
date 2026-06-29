#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Local S7 DB simulator driven by Node-RED historical replay HTTP posts."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import signal
import struct
import threading
import time
import math
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from snap7.server import Server
from snap7.type import SrvArea, WordLen
from snap7 import util


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "outputs" / "fuxa_integration" / "generated" / "s7_simulator_config.json"
DECIMAL_PLACES = 2


LOG = logging.getLogger("s7-simulator")


def as_number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def round_number(value: Any, digits: int = DECIMAL_PLACES) -> float | None:
    number = as_number(value)
    if number is None or not math.isfinite(number):
        return None
    return round(number, digits)


def stable_default(point: dict[str, Any]) -> float:
    seed = int(hashlib.sha1(point["name"].encode("utf-8")).hexdigest()[:8], 16)
    ptype = point.get("type")
    text = f"{point.get('name','')} {point.get('comment','')}"
    if ptype == "Bool":
        return 1 if seed % 9 in {0, 1, 2} else 0
    if ptype in {"Int", "DInt"}:
        return seed % 100
    if "温度" in text:
        return 20 + (seed % 8000) / 10
    if "压力" in text:
        return -100 + (seed % 3000) / 10
    if "流量" in text:
        return (seed % 20000) / 10
    if any(k in text for k in ["O2", "CO", "NO", "SO2", "含量"]):
        return seed % 500
    return (seed % 10000) / 100


def finite_number(*values: Any) -> float | None:
    for value in values:
        number = as_number(value)
        if number is not None and math.isfinite(number):
            return number
    return None


class S7Memory:
    def __init__(self, config_path: Path):
        self.config_path = config_path
        self.config = json.loads(config_path.read_text(encoding="utf-8"))
        self.points = self.config["points"]
        self.points_by_name = {point.get("name"): point for point in self.points}
        self.lock = threading.RLock()
        self.db_data: dict[int, bytearray] = {
            int(db): bytearray(int(size)) for db, size in self.config["db_sizes"].items()
        }
        self.current: dict[str, Any] = {
            "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "last_update": None,
            "index": None,
            "timestamp": None,
            "updated": 0,
            "mapped": 0,
            "total_points": len(self.points),
            "db_sizes": self.config["db_sizes"],
        }
        self._init_defaults()

    def _init_defaults(self) -> None:
        with self.lock:
            for point in self.points:
                self.write_point(point, stable_default(point))

    def write_row(self, row: dict[str, Any], index: Any = None, timestamp: Any = None) -> dict[str, Any]:
        updated = 0
        mapped = 0
        with self.lock:
            for point in self.points:
                field = point.get("csv_field") or ""
                if field and field in row:
                    mapped += 1
                    value = as_number(row.get(field))
                    if value is None:
                        value = stable_default(point)
                else:
                    value = self.dynamic_default(point, row, index)
                if self.write_point(point, value):
                    updated += 1
            self.current.update(
                {
                    "last_update": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "index": index,
                    "timestamp": timestamp,
                    "updated": updated,
                    "mapped": mapped,
                }
            )
            return dict(self.current)

    def write_tags(self, writes: list[dict[str, Any]], source: str = "api") -> dict[str, Any]:
        updated = 0
        missing: list[str] = []
        applied: list[dict[str, Any]] = []
        with self.lock:
            for item in writes:
                name = item.get("name") or item.get("tag") or item.get("id")
                point = self.points_by_name.get(name)
                if not point:
                    missing.append(str(name))
                    continue
                value = item.get("value", 1)
                if self.write_point(point, value):
                    updated += 1
                    applied.append({"name": point["name"], "value": value, "address": point.get("address")})
            self.current.update(
                {
                    "last_update": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "last_write_source": source,
                    "manual_updated": updated,
                }
            )
            return {**dict(self.current), "updated": updated, "missing": missing, "applied": applied}

    def dynamic_default(self, point: dict[str, Any], row: dict[str, Any], index: Any) -> float:
        base = stable_default(point)
        ptype = point.get("type")
        idx = int(index or 0)
        name = point.get("name", "")
        if ptype == "Bool":
            if any(k in name for k in ["RUNNING", "Run", "Ready"]):
                feed = as_number(row.get("feed_1103")) or as_number(row.get("feed_1305")) or 0
                fuel = as_number(row.get("fuel_1203")) or 0
                return 1 if feed > 10 or fuel > 0 else 0
            if any(k in name for k in ["ALARM", "Fault", "Alarm", "故障", "报警"]):
                return 1 if (idx + int(base)) % 271 == 0 else 0
            return 1 if (idx // 60 + int(base)) % 5 == 0 else 0
        if ptype in {"Int", "DInt"}:
            return int(base + (idx % 30))
        if name.endswith(".QOUT") and any(token in name for token in ["UX-1104", "UX-1105", "UX-1106", "UX-1108", "UX-1109"]):
            feed = finite_number(row.get("feed_1103"), row.get("feed_proxy")) or 0.0
            fuel = finite_number(row.get("fuel_1203"), row.get("fuel_1113")) or 0.0
            air_freq = finite_number(row.get("air_freq_1113"), row.get("air_freq_1203")) or 0.0
            active = max(feed / 450.0, fuel / 60.0, air_freq / 45.0, 0.0)
            if active <= 0:
                return 0.0
            offsets = {
                "UX-1104": 0.88,
                "UX-1105": 0.12,
                "UX-1106": 0.74,
                "UX-1108": 0.42,
                "UX-1109": 0.68,
            }
            factor = next((v for k, v in offsets.items() if k in name), 0.5)
            return round(max(0.0, min(100.0, active * (65 + factor * 25) + ((idx // 3) % 7) * 0.12)), 2)
        if "RVF1" in name or "RVF2" in name:
            valve = finite_number(row.get("valve_1113_1"), row.get("valve_1113_2"), row.get("valve_1203"))
            if valve is not None:
                return valve
            fuel = finite_number(row.get("fuel_1113"), row.get("fuel_1203")) or 0.0
            return round(max(0.0, min(100.0, fuel * 1.15)), 2)
        if "CFA" in name:
            current = finite_number(row.get("fan_current_1113"), row.get("fan_current_1203"))
            if current is not None:
                return current
            freq = finite_number(row.get("air_freq_1113"), row.get("air_freq_1203")) or 0.0
            return round(max(0.0, min(100.0, freq * 1.35)), 2)
        return float(base)

    def write_point(self, point: dict[str, Any], value: Any) -> bool:
        db = int(point["db"])
        byte = int(point["byte"])
        bit = point.get("bit")
        ptype = point.get("type")
        data = self.db_data.get(db)
        if data is None or byte < 0 or byte >= len(data):
            return False
        try:
            if ptype == "Bool":
                util.set_bool(data, byte, int(bit or 0), bool(as_number(value)))
            elif ptype == "Real":
                util.set_real(data, byte, float(round_number(value) or 0.0))
            elif ptype == "Int":
                util.set_int(data, byte, int(as_number(value) or 0))
            elif ptype == "DInt":
                util.set_dint(data, byte, int(as_number(value) or 0))
            elif ptype == "Word":
                util.set_word(data, byte, int(as_number(value) or 0) & 0xFFFF)
            elif ptype == "DWord":
                util.set_dword(data, byte, int(as_number(value) or 0) & 0xFFFFFFFF)
            elif ptype == "Byte":
                util.set_byte(data, byte, int(as_number(value) or 0) & 0xFF)
            else:
                return False
            return True
        except (struct.error, ValueError, TypeError, IndexError):
            return False

    def status(self) -> dict[str, Any]:
        with self.lock:
            return dict(self.current)


class Simulator:
    def __init__(self, config_path: Path, s7_port: int, http_port: int):
        self.memory = S7Memory(config_path)
        self.s7_port = s7_port
        self.http_port = http_port
        self.server = Server(log=False)
        self.httpd: ThreadingHTTPServer | None = None
        self.stop_event = threading.Event()
        self._registered_buffers = []

    def start(self) -> None:
        for db, data in self.memory.db_data.items():
            userdata = (WordLen.Byte.ctype * len(data)).from_buffer(data)
            self._registered_buffers.append(userdata)
            self.server.register_area(SrvArea.DB, db, userdata)
        self.server.start(tcp_port=self.s7_port)
        LOG.info("S7 server listening on 0.0.0.0:%s with %s DB areas", self.s7_port, len(self.memory.db_data))
        handler = self.make_handler()
        self.httpd = ThreadingHTTPServer(("0.0.0.0", self.http_port), handler)
        threading.Thread(target=self.httpd.serve_forever, name="s7-http", daemon=True).start()
        LOG.info("HTTP control listening on 0.0.0.0:%s", self.http_port)

    def stop(self) -> None:
        self.stop_event.set()
        if self.httpd:
            self.httpd.shutdown()
        try:
            self.server.stop()
        except Exception:
            LOG.exception("Error stopping S7 server")

    def serve_forever(self) -> None:
        self.start()
        while not self.stop_event.is_set():
            time.sleep(0.5)

    def make_handler(self):
        memory = self.memory

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                LOG.debug("%s - %s", self.address_string(), fmt % args)

            def send_json(self, payload: dict[str, Any], code: int = 200) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                if self.path.startswith("/api/status"):
                    self.send_json({"ok": True, **memory.status()})
                elif self.path.startswith("/api/config"):
                    self.send_json({"ok": True, "config": memory.config})
                else:
                    self.send_json({"ok": False, "error": "not-found"}, 404)

            def do_OPTIONS(self) -> None:
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.end_headers()

            def do_POST(self) -> None:
                if self.path.startswith("/api/current-row"):
                    length = int(self.headers.get("Content-Length") or 0)
                    try:
                        payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                        row = payload.get("row") or payload.get("rawValues") or {}
                        result = memory.write_row(row, payload.get("index"), payload.get("timestamp") or payload.get("ts"))
                        self.send_json({"ok": True, **result})
                    except Exception as exc:
                        LOG.exception("POST /api/current-row failed")
                        self.send_json({"ok": False, "error": str(exc)}, 500)
                    return
                if self.path.startswith("/api/write-tags"):
                    length = int(self.headers.get("Content-Length") or 0)
                    try:
                        payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                        writes = payload.get("writes") or []
                        if not isinstance(writes, list):
                            raise ValueError("writes must be a list")
                        result = memory.write_tags(writes, payload.get("source") or "api")
                        self.send_json({"ok": True, **result})
                    except Exception as exc:
                        LOG.exception("POST /api/write-tags failed")
                        self.send_json({"ok": False, "error": str(exc)}, 500)
                    return
                else:
                    self.send_json({"ok": False, "error": "not-found"}, 404)
                    return

        return Handler


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--s7-port", type=int, default=102)
    parser.add_argument("--http-port", type=int, default=15020)
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args()

    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.INFO), format="%(asctime)s %(levelname)s %(message)s")
    sim = Simulator(args.config, args.s7_port, args.http_port)

    def shutdown(signum, frame):
        LOG.info("Received signal %s, stopping", signum)
        sim.stop()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    sim.serve_forever()


if __name__ == "__main__":
    main()
