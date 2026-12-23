"""Regression coverage for routing, bounded transfers, cancellation and endpoint changes."""
import contextlib
import io
import json
import socket
import threading
from unittest.mock import MagicMock

import pytest

from core import speedtest as speed

DL = "https://mos.cdn.yandex.net/dl"
UL = "https://mos.cdn.yandex.net/ul"
CONFIG = {"download": {"probes": [{"url": DL}]}, "upload": {"probes": [{"url": UL}]}}


class Response(io.BytesIO):
    def getheader(self, name, default):
        return default


def test_malformed_probes_do_not_hide_a_working_fallback():
    config = {"download": {"probes": [
        None, {"url": 123}, {"url": "https://[bad"},
        {"url": "https://mos.cdn.yandex.net:bad/dl", "fallbackUrl": DL},
    ]}, "upload": CONFIG["upload"]}
    assert speed.probe_pairs(config) == [(DL, UL)]


def test_pairs():
    probes = [None, "https://foreign.example/file", "http://mos.cdn.yandex.net/file",
              "https://user@mos.cdn.yandex.net/file", "https://mos.cdn.yandex.net:444/file"]
    config = {"download": {"probes": [
        {"url": DL + "small", "timeout": 100}, *({"url": url or ""} for url in probes),
        {"url": DL, "fallbackUrl": "https://other.yandex.ru/dl"}]},
        "upload": CONFIG["upload"]}
    assert speed.probe_pairs(config) == [(DL, UL)]


@pytest.mark.parametrize("mode", ["success", "cancel", "failure", "fallback", "no_latency"])
def test_measurement(monkeypatch, mode):
    run = speed.SpeedTest()
    monkeypatch.setattr(speed, "desktop_connector", lambda _: None)
    monkeypatch.setattr(speed, "WORKER_LIMIT", 160 * 1024)
    config = json.loads(json.dumps(CONFIG))
    sizes: dict[str, list[int]] = {"download": [], "upload": []}
    if mode == "fallback":
        config["download"]["probes"].insert(0, {"url": DL.replace("mos.", "bad.")})
        config["upload"]["probes"].insert(0, {"url": UL.replace("mos.", "bad.")})

    @contextlib.contextmanager
    def request(conn, url, connect, tls, body=None, limit=None, *, timings=None):
        if "bad." in url:
            raise OSError
        if url == speed.CONFIG_URL:
            yield Response(json.dumps(config).encode())
        elif timings is not None:
            if mode == "no_latency":
                raise OSError("HTTP 405")
            timings.append([12, 14, 10, 13, 11][len(timings)])
            yield Response()
        elif url == DL:
            sizes["download"].append(limit)
            if mode == "cancel":
                run.cancel()
            yield Response(bytes(limit))
        else:
            assert url == UL
            if mode == "failure":
                raise OSError
            sizes["upload"].append(len(b"".join(body)))
            yield Response(b"OK")

    monkeypatch.setattr(run, "_request", request)
    run._run("192.0.2.1", False)
    assert not run.running
    if mode == "cancel":
        assert run.reading.status == "Замер остановлен"
    elif mode == "failure":
        assert "недоступен" in run.reading.status
    else:
        assert run.reading.status == "Замер завершён"
        if mode == "no_latency":
            assert run.reading.latency is None and run.reading.jitter is None
        else:
            assert run.reading.latency == 12 and run.reading.jitter == 2.75
        assert run.reading.received == run.reading.sent == speed.WORKER_LIMIT * speed.WORKERS
        assert run.reading.download_rates and run.reading.upload_rates
        assert any(rate > 0 for _, rate in run.reading.upload_rates)
        assert run.reading.download > 0 and run.reading.upload > 0
        assert all(sum(values) == speed.WORKER_LIMIT * speed.WORKERS for values in sizes.values())
        assert "mos.cdn.yandex.net" in run.reading.details()


def test_cancel_running_socket_and_no_double_start(monkeypatch):
    run = speed.SpeedTest()
    entered = threading.Event()
    finished = threading.Event()
    sock = MagicMock()
    run._sockets.add(sock)

    def connector(ip):
        entered.set()
        assert run.stop.wait(3)
        finished.set()
        raise OSError

    monkeypatch.setattr(speed, "android_probe_connection", connector)
    run.start("192.0.2.1", android=True)
    assert entered.wait(3)
    run.start("192.0.2.1")
    run.cancel()
    assert finished.wait(3)
    sock.shutdown.assert_called_once_with(socket.SHUT_RDWR)


@pytest.mark.parametrize("status", [200, 403])
def test_https_request(monkeypatch, status):
    run = speed.SpeedTest()
    raw, tls, conn = MagicMock(), MagicMock(), MagicMock()
    conn.sock = None
    response = conn.getresponse.return_value.__enter__.return_value
    response.status = status
    response.isclosed.return_value = False
    with contextlib.ExitStack() as stack:
        if status == 403:
            stack.enter_context(pytest.raises(OSError))
        with run._request(conn, DL + "?token=x", lambda *_: raw, tls, limit=42):
            assert run._sockets == {tls.wrap_socket.return_value}
    tls.wrap_socket.assert_called_once_with(raw.__enter__.return_value, server_hostname="mos.cdn.yandex.net")
    assert conn.request.call_args.args[:2] == ("GET", "/dl?token=x")
    assert conn.request.call_args.args[3]["Range"] == "bytes=0-41"
    assert not run._sockets


def test_desktop_route(monkeypatch):
    route = MagicMock()
    monkeypatch.setattr(socket, "socket", lambda *_: route)
    probe = route.__enter__.return_value
    probe.getsockname.side_effect = [("10.0.0.2", 0), ("10.0.0.3", 0), ("10.0.0.2", 0)]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_: [(2, 1, 0, "", ("192.0.2.2", 443))])
    dial = MagicMock()
    monkeypatch.setattr(socket, "create_connection", dial)
    connect = speed.desktop_connector("10.0.0.1")
    with pytest.raises(OSError, match="different route"):
        connect(("example.test", 443), 3)
    connect(("example.test", 443), 3)
    dial.assert_called_once_with(("192.0.2.2", 443), 3, source_address=("10.0.0.2", 0))


def test_interval_rates_include_stalls_and_merge_short_tail():
    rates = speed._Rates()
    first = rates.sample(0.5, 500_000)
    assert first == ((0.5, 8.0),)
    assert rates.sample(1.0, 500_000)[-1] == (1.0, 0.0)
    assert rates.sample(1.5, 750_000)[-1] == (1.5, 4.0)
    assert rates.sample(1.6, 800_000)[-1][1] == pytest.approx(4.0)
    assert len(rates.samples) == 3
    assert len(first) == 1


def test_upload_counts_each_sent_chunk_and_stops_early():
    sent = []
    stop = threading.Event()
    body = speed._Upload(bytes(65536), sent.append, stop)
    chunks = iter(body)
    first = next(chunks)
    assert not sent
    second = next(chunks)
    assert sent == [len(first)]
    stop.set()
    with pytest.raises(InterruptedError):
        next(chunks)
    assert sum(sent) == len(first) + len(second) < len(body)


def test_upload_uses_fixed_length_and_reports_before_response():
    run = speed.SpeedTest()
    conn = speed.http.client.HTTPConnection("example.invalid")
    conn.sock = MagicMock()
    sent = []
    body = speed._Upload(bytes(65537), sent.append, run.stop)

    def response():
        assert sum(sent) == len(body) and len(sent) == 5
        return contextlib.nullcontext(MagicMock(status=200))

    conn.getresponse = MagicMock(side_effect=response)
    with run._request(conn, UL, None, None, body=body):
        pass
    headers = conn.sock.sendall.call_args_list[0].args[0]
    assert b"Content-Length: 65537" in headers
    assert b"chunked" not in headers
