"""On-demand HTTPS throughput test against probes advertised by Yandex Internetometer."""
from __future__ import annotations

import contextlib
import http.client
import json
import os
import socket
import ssl
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, replace
from enum import StrEnum
from urllib.parse import urlsplit

import certifi

from .i18n import t
from .local_transport import android_probe_connection

CONFIG_URL = "https://yandex.ru/internet/api/v0/get-probes"
WORKERS = 2
WORKER_LIMIT = 12 * 1024 * 1024  # Each direction: 2 workers × 12 MiB
PHASE_SECONDS = 7
TIMEOUT = 5
SAMPLE_SECONDS = 0.4
Series = tuple[tuple[float, float], ...]


class _Upload:
    """Fixed-length POST body. Count chunks only after HTTPConnection sends them."""

    def __init__(self, data, progress, stop):
        self.data = memoryview(data)
        self.progress = progress
        self.stop = stop

    def __len__(self):
        return len(self.data)

    def __iter__(self):
        block = 16 * 1024
        for offset in range(0, len(self), block):
            if self.stop.is_set():
                raise InterruptedError
            chunk = self.data[offset:offset + block]
            yield chunk
            self.progress(len(chunk))


class _Rates:
    """Interval throughput from the combined byte counter of both workers."""

    def __init__(self):
        self.samples: Series = ()
        self.previous = (0.0, 0)
        self.last = (0.0, 0)

    def sample(self, elapsed: float, total: int) -> Series:
        if elapsed <= self.last[0]:
            return self.samples
        # Merge a very short final interval to avoid a spurious last spike.
        if self.samples and elapsed - self.last[0] < SAMPLE_SECONDS / 2:
            self.samples = self.samples[:-1]
        else:
            self.previous = self.last
        start, count = self.previous
        rate = (total - count) * 8 / (elapsed - start) / 1e6
        self.last = (elapsed, total)
        self.samples = (*self.samples, (elapsed, rate))
        return self.samples


def desktop_connector(router_ip):
    """Pin IPv4 connections to the local address used to reach the router."""
    def source_for(ip):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect((ip, 443))
            return probe.getsockname()[0]

    source = source_for(router_ip)

    def connect(address, timeout):
        host, port = address
        for _, _, _, _, target in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM):
            if source_for(target[0]) == source:
                return socket.create_connection(target, timeout, source_address=(source, 0))
        raise OSError("different route")
    return connect


def probe_pairs(config):
    """Only pair bulk download/upload URLs on the same Yandex CDN host."""
    def candidates(direction):
        result = {}
        for item in config[direction]["probes"]:
            if item.get("timeout"):
                continue
            for key in ("url", "fallbackUrl"):
                url = item.get(key, "")
                parts = urlsplit(url)
                host = parts.hostname or ""
                if (parts.scheme == "https" and host.endswith((".yandex.net", ".yandex.ru"))
                        and parts.username is None and parts.port in (None, 443)):
                    result.setdefault(host, url)
        return result

    downloads, uploads = candidates("download"), candidates("upload")
    return [(url, uploads[host]) for host, url in downloads.items() if host in uploads]


class Status(StrEnum):
    SELECT = "Выбор сервера…"
    LATENCY = "Измерение задержки…"
    DOWNLOAD = "Измерение приёма…"
    UPLOAD = "Измерение отдачи…"
    DONE = "Замер завершён"
    ERROR = "Замер недоступен. Проверьте интернет через роутер."
    STOPPED = "Замер остановлен"


@dataclass(frozen=True)
class Reading:
    status: str = ""
    host: str = ""
    download: float | None = None
    upload: float | None = None

    latency: float | None = None
    jitter: float | None = None
    received: int = 0
    sent: int = 0
    download_rates: Series = ()
    upload_rates: Series = ()

    def metrics(self):
        def number(value, digits):
            return "—" if value is None else f"{value:.{digits}f}"

        return (
            (t("Скачивание"), number(self.download, 1), t("Мбит/с")),
            (t("Отдача"), number(self.upload, 1), t("Мбит/с")),
            (t("Отклик HTTPS"), number(self.latency, 1), t("мс")),
            (t("Джиттер"), number(self.jitter, 1), t("мс")),
        )

    def details(self):
        if not self.host:
            return ""
        return (self.host + "\n" + t("Трафик") + f"  ↓ {self.received / 2**20:.1f}"
                + f"   ↑ {self.sent / 2**20:.1f} " + t("МиБ"))

    def text(self) -> str:
        lines = [t(self.status)] if self.status else []
        for arrow, value in (("↓", self.download), ("↑", self.upload)):
            if value is not None:
                lines.append(f"{arrow} {value:.1f} " + t("Мбит/с"))
        if self.host:
            lines.append(self.host)
        return "\n".join(lines)


class SpeedTest:
    """One run. Only the UI starts/cancels it; worker threads never touch widgets."""

    def __init__(self):
        self.reading = Reading()
        self.stop = threading.Event()
        self.running = False
        self._lock = threading.Lock()
        self._sockets: set[socket.socket] = set()

    def cancel(self):
        self.stop.set()
        with self._lock:
            for sock in self._sockets:
                with contextlib.suppress(OSError):
                    sock.shutdown(socket.SHUT_RDWR)

    def start(self, router_ip, android=False):
        if self.running:
            return
        self.stop.clear()
        self.running = True
        self.reading = Reading(Status.SELECT)
        threading.Thread(target=self._run, args=(router_ip, android), daemon=True).start()

    def _run(self, router_ip, android):
        try:
            connect = (android_probe_connection if android else desktop_connector)(router_ip)
            tls = ssl.create_default_context(cafile=certifi.where())
            with (
                contextlib.closing(self._connection(CONFIG_URL)) as conn,
                self._request(conn, CONFIG_URL, connect, tls) as response,
            ):
                config = json.loads(response.read(128 * 1024))
            for dl, ul in probe_pairs(config):
                if self.stop.is_set():
                    break
                self.reading = Reading(Status.LATENCY, urlsplit(dl).hostname or "")
                self._latency(dl, connect, tls)
                if self.stop.is_set():
                    break
                self.reading = replace(self.reading, status=Status.DOWNLOAD)
                try:
                    self._phase(dl, connect, tls, upload=False)
                except (OSError, http.client.HTTPException):
                    if self.reading.download is not None:
                        raise
                    continue
                self.reading = replace(self.reading, status=Status.UPLOAD)
                self._phase(ul, connect, tls, upload=True)
                self.reading = replace(self.reading, status=Status.DONE)
                return
            raise OSError("no usable probe")
        except Exception:
            self.reading = replace(self.reading, status=Status.ERROR)
        finally:
            if self.stop.is_set():
                self.reading = replace(self.reading, status=Status.STOPPED)
            self.running = False

    def _latency(self, url, connect, tls):
        samples = []
        with contextlib.closing(self._connection(url)) as conn:
            for _ in range(5):
                if self.stop.is_set():
                    return
                try:
                    with self._request(conn, url, connect, tls, timings=samples) as response:
                        response.read()
                except (OSError, http.client.HTTPException):
                    break
        if samples:
            changes = [abs(b - a) for a, b in zip(samples, samples[1:], strict=False)]
            self.reading = replace(self.reading, latency=statistics.median(samples),
                                   jitter=statistics.mean(changes) if changes else None)

    @staticmethod
    def _connection(url):
        conn = http.client.HTTPConnection(urlsplit(url).hostname, timeout=TIMEOUT)
        conn.auto_open = False  # Only _request may open a router-bound TLS socket.
        return conn

    @contextlib.contextmanager
    def _request(self, conn, url, connect, tls, body=None, limit=None, *, timings=None):
        if self.stop.is_set():
            raise InterruptedError
        parts = urlsplit(url)
        host = parts.hostname or ""
        if conn.sock is None:
            with connect((host, 443), TIMEOUT) as raw:
                conn.sock = tls.wrap_socket(raw, server_hostname=host)
        sock = conn.sock
        with self._lock:
            if self.stop.is_set():
                raise InterruptedError
            self._sockets.add(sock)
        try:
            headers = {"Accept-Encoding": "identity", "Cache-Control": "no-cache"}
            if limit is not None:
                headers["Range"] = f"bytes=0-{limit - 1}"
            if body is not None:
                headers["Content-Length"] = str(len(body))
                headers["Content-Type"] = "application/octet-stream"
            target = parts.path + ("?" + parts.query if parts.query else "")
            method = "POST" if body is not None else "GET"
            started = time.monotonic()
            conn.request("HEAD" if timings is not None else method, target, body, headers)
            with conn.getresponse() as response:
                if response.status not in (200, 206):
                    raise OSError(f"HTTP {response.status}")
                if timings is not None:
                    timings.append((time.monotonic() - started) * 1000)
                yield response
                if not response.isclosed():
                    conn.close()  # Discard unread bytes before reusing a connection.
        finally:
            with self._lock:
                self._sockets.discard(sock)

    def _phase(self, url, connect, tls, *, upload):
        started = time.monotonic()
        total = 0
        field = "upload" if upload else "download"

        submitted = 0

        def progress(size):
            nonlocal submitted
            with self._lock:
                submitted += size

        def record(size):
            nonlocal total
            with self._lock:
                total += size
                elapsed = max(time.monotonic() - started, 0.001)
                self.reading = replace(self.reading, **{field: total * 8 / elapsed / 1e6,
                                                       "sent" if upload else "received": total})

        def transfer():
            sent = 0
            size = 64 * 1024 if upload else 4 * 1024 * 1024
            payload = os.urandom(1024 * 1024) if upload else b""
            with contextlib.closing(self._connection(url)) as conn:
                while (sent < WORKER_LIMIT and not self.stop.is_set()
                       and time.monotonic() - started < PHASE_SECONDS):
                    count = min(size, WORKER_LIMIT - sent)
                    if upload:
                        body = _Upload(payload[:count], progress, self.stop)
                        with self._request(conn, url, connect, tls, body=body) as response:
                            response.read(128)
                        record(count)
                        sent += count
                        size = min(size * 2, len(payload))
                    else:
                        with self._request(conn, url, connect, tls, limit=count) as response:
                            if response.getheader("Content-Type", "").lower().startswith("text/"):
                                raise OSError("unexpected probe content")
                            received = 0
                            while (received < count and not self.stop.is_set()
                                   and time.monotonic() - started < PHASE_SECONDS):
                                chunk = response.read(min(64 * 1024, count - received))
                                if not chunk:
                                    break
                                received += len(chunk)
                                record(len(chunk))
                            if not received:
                                break
                            sent += received

        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            futures = [pool.submit(transfer) for _ in range(WORKERS)]
            rates = _Rates()
            pending = set(futures)
            while pending:
                _, pending = wait(pending, timeout=SAMPLE_SECONDS)
                with self._lock:
                    elapsed = max(time.monotonic() - started, 0.001)
                    samples = rates.sample(elapsed, submitted if upload else total)
                    self.reading = replace(self.reading, **{field + "_rates": samples})
            for future in futures:
                future.result()
        if not total or self.stop.is_set():
            raise OSError("incomplete measurement")
