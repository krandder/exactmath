import json
import threading
from http.client import HTTPConnection

import pytest

from schanuel.cli import main
from schanuel.web import CalculatorServer, run_worker
from schanuel.web_worker import calculate


@pytest.fixture(scope="module")
def server():
    with CalculatorServer() as httpd:
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield httpd
        finally:
            httpd.shutdown()
            thread.join(timeout=5)
            assert not thread.is_alive()


def request(server, path="/calculate", method="POST", body=None, **headers):
    conn = HTTPConnection(*server.server_address, timeout=25)
    if method == "POST":
        headers.setdefault("Content-Type", "application/json")
    try:
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        conn.close()


def test_packaged_assets_and_loopback_only(server):
    assert server.url.startswith("http://127.0.0.1:")
    for name in ["/", "/calculator.js", "/calculator.css"]:
        status, headers, body = request(server, name, "GET")
        assert status == 200 and len(body) > 500
        assert headers["Cache-Control"] == "no-store"
        assert "default-src 'self'" in headers["Content-Security-Policy"]
        assert "Access-Control-Allow-Origin" not in headers
    assert request(server, "/nonexistent", "GET")[0] == 404
    assert request(server, "/calculate", "GET")[0] == 404
    assert request(server, "/", "POST")[0] == 404
    assert request(server, "/", "GET", Host="elsewhere.test")[0] == 403
    assert request(server, body=b"{}", Origin="http://elsewhere.test")[0] == 403
    assert request(server, body=b"{}", **{"Content-Type": "text/plain"})[0] == 415
    assert request(server, body=b"x" * 33000)[0] == 413


@pytest.mark.parametrize(
    ("text", "places", "answer", "exact"),
    [
        ("0.1 + 0.2", None, "0.3", True),
        ("1/3", 2, "0.33", False),
        ("sin(30°)", 6, "0.500000", True),
        ("log(2) + log(3) = log(6)", None, True, True),
        ("exp(π × √163) = 262537412640768744", 0, False, True),
        ("exp(π × √163)", 0, "262537412640768744", False),
        ("√(3² + 4²)", 0, "5", True),
        ("π", 2, "3.14", False),
        ("0.00001", 2, "0.00", False),
        ("-1e-40", None, "-1e-40", True),
    ],
)
def test_real_http_calculations(server, text, places, answer, exact):
    body = json.dumps({"expression": text, "places": places}).encode()
    status, _, data = request(server, body=body, Origin=server.url)
    record = json.loads(data)
    assert status == 200 and record["result"] == answer
    assert record["exact"] is exact
    if text == "1/3":
        assert record["fraction"] == "1/3"
    if isinstance(answer, bool):
        assert record["order"] == ("equal to" if answer else "less than")


@pytest.mark.parametrize(
    "payload",
    [
        b"{",
        b"[]",
        b"null",
        b"{}",
        b'{"other":1}',
        b'{"expression":"1/0"}',
        b'{"expression":"2","places":true}',
    ],
)
def test_bad_request_has_no_numerical_result(server, payload):
    status, _, data = request(server, body=payload)
    assert status == 422
    assert set(json.loads(data)) == {"error"}


def test_worker_timeout_and_error_recovery():
    assert "undecided" in run_worker(b'{"expression":"log(2)"}', timeout=0.001)["error"]
    assert run_worker(b'{"expression":"2+2"}')["result"] == "4"
    with pytest.raises(ValueError, match="Too large"):
        calculate("exp(10^10)", 5)
    assert calculate("exp(-10^10)")["exact"] is False
    with pytest.raises(ValueError):
        calculate("0", -1)


def test_busy_and_invalid_port(server):
    with server.slots, server.slots:
        assert request(server, body=b"{}")[0] == 503
    with pytest.raises(ValueError):
        CalculatorServer(65536)
    assert main(["--web", "--port", "-1"]) == 2
    with pytest.raises(SystemExit):
        main(["--port", "8888"])
