"""Tiny stand-in for /auth/device and /hm/trainings used by site persistence tests."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ADMIN_PASSWORD = "test-site-admin-password"
TRAININGS: dict[int, dict] = {}
NEXT_ID = 1
TOKENS: dict[str, str] = {}


def _json(handler: BaseHTTPRequestHandler, status: int, payload) -> None:
    body = b"" if payload is None else json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type, X-App-Id")
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    if body:
        handler.wfile.write(body)


def _read_json(handler: BaseHTTPRequestHandler) -> dict:
    length = int(handler.headers.get("Content-Length") or 0)
    if not length:
        return {}
    return json.loads(handler.rfile.read(length).decode("utf-8"))


def _role(handler: BaseHTTPRequestHandler) -> str | None:
    auth = handler.headers.get("Authorization") or ""
    if not auth.lower().startswith("bearer "):
        return None
    return TOKENS.get(auth.split(" ", 1)[1].strip())


def _training_out(item: dict, admin: bool) -> dict:
    bookings = item["bookings"]
    return {
        "id": item["id"],
        "date": item["date"],
        "time": item["time"],
        "title": item["title"],
        "description": item["description"],
        "place": item["place"],
        "duration_min": item["duration_min"],
        "capacity": item["capacity"],
        "booked_count": len(bookings),
        "spots_left": max(0, item["capacity"] - len(bookings)),
        "names": [booking["name"] for booking in bookings] if admin else [],
        "my_booking": None,
        "bookings": bookings if admin else None,
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A003
        return

    def do_OPTIONS(self):  # noqa: N802
        _json(self, 204, None)

    def do_POST(self):  # noqa: N802
        global NEXT_ID
        path = urlparse(self.path).path
        if path == "/auth/device":
            token = f"member-{len(TOKENS) + 1}"
            TOKENS[token] = "member"
            _json(self, 200, {"access_token": token})
            return
        if path == "/hm/admin/login":
            if _role(self) is None:
                _json(self, 401, {"detail": "Missing bearer token"})
                return
            body = _read_json(self)
            if body.get("password") != ADMIN_PASSWORD:
                _json(self, 401, {"detail": {"code": "bad_password", "message": "Неверный пароль. Этот вход только для Ильи."}})
                return
            token = f"admin-{len(TOKENS) + 1}"
            TOKENS[token] = "admin"
            _json(self, 200, {"access_token": token, "role": "admin", "demo": False})
            return
        if path == "/hm/trainings":
            if _role(self) != "admin":
                _json(self, 403, {"detail": {"code": "admin_only", "message": "Этот раздел только для Ильи."}})
                return
            body = _read_json(self)
            item = {
                "id": NEXT_ID,
                "date": body["date"],
                "time": body["time"],
                "title": body["title"],
                "description": body.get("description") or "",
                "place": body["place"],
                "duration_min": body["duration_min"],
                "capacity": body["capacity"],
                "bookings": [],
            }
            TRAININGS[NEXT_ID] = item
            NEXT_ID += 1
            _json(self, 201, _training_out(item, True))
            return
        _json(self, 404, {"detail": "not found"})

    def do_GET(self):  # noqa: N802
        parsed = urlparse(self.path)
        role = _role(self)
        if parsed.path == "/hm/me":
            if role is None:
                _json(self, 401, {"detail": "Missing bearer token"})
                return
            _json(self, 200, {"role": "admin" if role == "admin" else "member"})
            return
        if parsed.path == "/hm/trainings":
            if role is None:
                _json(self, 401, {"detail": "Missing bearer token"})
                return
            query = parse_qs(parsed.query)
            start = (query.get("from") or ["2026-12-01"])[0]
            end = (query.get("to") or ["2027-01-31"])[0]
            rows = [
                _training_out(item, role == "admin")
                for item in TRAININGS.values()
                if start <= item["date"] <= end
            ]
            rows.sort(key=lambda item: (item["date"], item["time"], item["id"]))
            _json(self, 200, rows)
            return
        if parsed.path.startswith("/hm/trainings/"):
            if role is None:
                _json(self, 401, {"detail": "Missing bearer token"})
                return
            tid = int(parsed.path.rsplit("/", 1)[-1])
            item = TRAININGS.get(tid)
            if item is None:
                _json(self, 404, {"detail": {"code": "not_found", "message": "Тренировки нет."}})
                return
            _json(self, 200, _training_out(item, role == "admin"))
            return
        _json(self, 404, {"detail": "not found"})

    def do_PUT(self):  # noqa: N802
        path = urlparse(self.path).path
        if not path.startswith("/hm/trainings/"):
            _json(self, 404, {"detail": "not found"})
            return
        if _role(self) != "admin":
            _json(self, 403, {"detail": {"code": "admin_only", "message": "Этот раздел только для Ильи."}})
            return
        tid = int(path.rsplit("/", 1)[-1])
        item = TRAININGS.get(tid)
        if item is None:
            _json(self, 404, {"detail": {"code": "not_found", "message": "Тренировки нет."}})
            return
        body = _read_json(self)
        item.update(
            {
                "date": body["date"],
                "time": body["time"],
                "title": body["title"],
                "description": body.get("description") or "",
                "place": body["place"],
                "duration_min": body["duration_min"],
                "capacity": body["capacity"],
            }
        )
        _json(self, 200, _training_out(item, True))

    def do_DELETE(self):  # noqa: N802
        path = urlparse(self.path).path
        if not path.startswith("/hm/trainings/"):
            _json(self, 404, {"detail": "not found"})
            return
        if _role(self) != "admin":
            _json(self, 403, {"detail": {"code": "admin_only", "message": "Этот раздел только для Ильи."}})
            return
        tid = int(path.rsplit("/", 1)[-1])
        if tid not in TRAININGS:
            _json(self, 404, {"detail": {"code": "not_found", "message": "Тренировки нет."}})
            return
        del TRAININGS[tid]
        _json(self, 204, None)


def serve(host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), Handler)
    return server
