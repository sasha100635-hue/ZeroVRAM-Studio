from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import ssl
import struct
import threading
import time
import urllib.parse
from typing import Callable


class ComfyProgressMonitor:
    """Read real ComfyUI progress events without extra dependencies."""

    def __init__(
        self,
        base_url: str,
        client_id: str,
        prompt_id: str,
        on_progress: Callable[[int, str], None] | None,
        cancel_event: threading.Event,
    ) -> None:
        self.base_url = str(base_url).rstrip("/")
        self.client_id = str(client_id)
        self.prompt_id = str(prompt_id)
        self.on_progress = on_progress
        self.cancel_event = cancel_event
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._socket: socket.socket | None = None
        self._sampler_started_at: float | None = None
        self._sampler_node = ""
        self._last_value = 0
        self._last_maximum = 0

    def start(self) -> None:
        if self.on_progress is None or self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run,
            name="ComfyProgressMonitor",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        sock = self._socket
        self._socket = None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=0.8)
        self._thread = None

    def _emit(self, percent: int, text: str) -> None:
        callback = self.on_progress
        if callback is None:
            return
        try:
            safe_percent = int(percent)
            if safe_percent < 0:
                safe_percent = 0
            safe_percent = max(0, min(100, safe_percent))
            callback(safe_percent, str(text))
        except Exception:
            pass

    def _run(self) -> None:
        try:
            self._socket = self._connect_websocket()
            self._emit(10, "ComfyUI начал рендеринг")
            while not self._stop_event.is_set() and not self.cancel_event.is_set():
                message = self._receive_text_frame(self._socket)
                if message is None:
                    continue
                self._handle_message(message)
        except Exception:
            if not self._stop_event.is_set() and not self.cancel_event.is_set():
                self._emit(0, "Rendering... progress data unavailable")
        finally:
            sock = self._socket
            self._socket = None
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    def _handle_message(self, raw: str) -> None:
        try:
            payload = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return
        if not isinstance(payload, dict):
            return
        event_type = str(payload.get("type") or "")
        data = payload.get("data")
        if not isinstance(data, dict):
            data = {}

        event_prompt = str(data.get("prompt_id") or "")
        if event_prompt and event_prompt != self.prompt_id:
            return

        if event_type == "progress":
            try:
                value = int(data.get("value", 0))
                maximum = int(data.get("max", 0))
            except (TypeError, ValueError):
                return
            if maximum <= 0:
                return
            node = str(data.get("node") or "")
            if (
                self._sampler_started_at is None
                or node != self._sampler_node
                or value < self._last_value
                or maximum != self._last_maximum
            ):
                self._sampler_started_at = time.monotonic()
                self._sampler_node = node
            self._last_value = max(0, value)
            self._last_maximum = maximum
            raw_percent = max(0.0, min(1.0, value / maximum))
            overall_percent = 10 + int(round(raw_percent * 84))
            eta_text = self._estimate_eta(value, maximum)
            label = f"Step {value}/{maximum} · {int(round(raw_percent * 100))}%"
            if eta_text:
                label += f" · remaining ~{eta_text}"
            self._emit(overall_percent, label)
            return

        if event_type == "executing":
            node = data.get("node")
            if node is None:
                self._emit(95, "Render finished · saving result")
            elif self._last_maximum <= 0:
                self._emit(15, "ComfyUI is rendering...")
            return

        if event_type == "execution_error":
            self._emit(0, "ComfyUI error")

    def _estimate_eta(self, value: int, maximum: int) -> str:
        started = self._sampler_started_at
        if started is None or value <= 0 or maximum <= value:
            return ""
        elapsed = max(0.0, time.monotonic() - started)
        if elapsed < 1.2:
            return ""
        remaining = elapsed * (maximum - value) / max(1, value)
        return self._format_seconds(remaining)

    @staticmethod
    def _format_seconds(seconds: float) -> str:
        total = max(0, int(round(seconds)))
        if total < 60:
            return f"{total} сек"
        minutes, secs = divmod(total, 60)
        if minutes < 60:
            return f"{minutes} мин {secs:02d} сек"
        hours, minutes = divmod(minutes, 60)
        return f"{hours} ч {minutes:02d} мин"

    def _connect_websocket(self) -> socket.socket:
        parsed = urllib.parse.urlparse(self.base_url)
        secure = parsed.scheme == "https"
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if secure else 80)
        base_path = parsed.path.rstrip("/")
        path = f"{base_path}/ws?clientId={urllib.parse.quote(self.client_id)}"
        if not path.startswith("/"):
            path = "/" + path

        raw_sock = socket.create_connection((host, port), timeout=3.0)
        if secure:
            context = ssl.create_default_context()
            sock: socket.socket = context.wrap_socket(raw_sock, server_hostname=host)
        else:
            sock = raw_sock
        sock.settimeout(0.45)

        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        ).encode("ascii")
        sock.sendall(request)
        response = self._read_http_headers(sock)
        status_line = response.split(b"\r\n", 1)[0]
        if b" 101 " not in status_line:
            raise ConnectionError(f"WebSocket handshake failed: {status_line!r}")

        expected = base64.b64encode(
            hashlib.sha1(
                (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")
            ).digest()
        ).decode("ascii")
        headers = response.decode("latin1", errors="replace").split("\r\n")
        accept = ""
        for line in headers[1:]:
            if line.lower().startswith("sec-websocket-accept:"):
                accept = line.split(":", 1)[1].strip()
                break
        if accept and accept != expected:
            raise ConnectionError("Invalid WebSocket accept key")
        return sock

    @staticmethod
    def _read_http_headers(sock: socket.socket) -> bytes:
        buffer = bytearray()
        while b"\r\n\r\n" not in buffer:
            chunk = sock.recv(4096)
            if not chunk:
                raise ConnectionError("WebSocket closed during handshake")
            buffer.extend(chunk)
            if len(buffer) > 65536:
                raise ConnectionError("WebSocket handshake headers are too large")
        return bytes(buffer.split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n")

    def _receive_text_frame(self, sock: socket.socket) -> str | None:
        try:
            first_two = self._recv_exact(sock, 2)
        except socket.timeout:
            return None
        if first_two is None:
            raise ConnectionError("WebSocket closed")
        first, second = first_two
        opcode = first & 0x0F
        masked = bool(second & 0x80)
        length = second & 0x7F
        if length == 126:
            raw = self._recv_exact(sock, 2)
            if raw is None:
                raise ConnectionError("Incomplete WebSocket frame")
            length = struct.unpack("!H", raw)[0]
        elif length == 127:
            raw = self._recv_exact(sock, 8)
            if raw is None:
                raise ConnectionError("Incomplete WebSocket frame")
            length = struct.unpack("!Q", raw)[0]
        mask = self._recv_exact(sock, 4) if masked else None
        payload = self._recv_exact(sock, length) if length else b""
        if payload is None:
            raise ConnectionError("Incomplete WebSocket frame")
        if mask:
            payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        if opcode == 0x8:
            raise ConnectionError("WebSocket close frame")
        if opcode == 0x9:
            self._send_control_frame(sock, 0xA, payload)
            return None
        if opcode != 0x1:
            return None
        return payload.decode("utf-8", errors="replace")

    @staticmethod
    def _recv_exact(sock: socket.socket, size: int) -> bytes | None:
        data = bytearray()
        while len(data) < size:
            try:
                chunk = sock.recv(size - len(data))
            except socket.timeout:
                if not data:
                    raise
                continue
            if not chunk:
                return None
            data.extend(chunk)
        return bytes(data)

    @staticmethod
    def _send_control_frame(sock: socket.socket, opcode: int, payload: bytes) -> None:
        payload = payload[:125]
        mask = os.urandom(4)
        header = bytes([0x80 | (opcode & 0x0F), 0x80 | len(payload)])
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        sock.sendall(header + mask + masked)
