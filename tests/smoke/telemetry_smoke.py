"""Exercise real OTLP HTTP protobuf export and a separate metrics listener."""

import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)
from tcp_smoke import server


def main():
    batches = []

    class Collector(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.path == "/v1/traces"
            data = self.rfile.read(int(self.headers["Content-Length"]))
            batches.append(ExportTraceServiceRequest.FromString(data))
            self.send_response(200)
            self.send_header("Content-Type", "application/x-protobuf")
            self.end_headers()

    key = secrets.token_hex(32)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with HTTPServer(("127.0.0.1", 0), Collector) as receiver:
        thread = threading.Thread(target=receiver.serve_forever, daemon=True)
        thread.start()
        try:
            with (
                server(
                    "services.mock_provider:app",
                    MOCK_STATUS="503",
                    MOCK_TRACE_ENDPOINT=f"http://127.0.0.1:{receiver.server_port}/v1/traces",
                ) as mock,
                server(
                    "ai_gateway.main:create_app",
                    GATEWAY_KEY=key,
                    UPSTREAM_URL=mock + "/v1",
                    GATEWAY_METRICS_PORT=str(port),
                    GATEWAY_TRACE_ENDPOINT=f"http://127.0.0.1:{receiver.server_port}/v1/traces",
                ) as url,
                httpx.Client(trust_env=False) as client,
            ):
                r = client.post(
                    url + "/v1/chat/completions",
                    headers={"Authorization": "Bearer " + key},
                    json={
                        "model": "gateway-default",
                        "messages": [{"role": "user", "content": "private-test"}],
                    },
                )
                assert r.status_code == 503
                metrics = client.get(f"http://127.0.0.1:{port}/metrics").text
                assert 'gateway_attempts_total{result="failure"} 1.0' in metrics
                assert "gateway_request_seconds_count 1.0" in metrics
        finally:
            receiver.shutdown()
            thread.join()
    spans = [
        s
        for batch in batches
        for rs in batch.resource_spans
        for ss in rs.scope_spans
        for s in ss.spans
    ]
    assert (
        next(s for s in spans if s.name == "mock.generate").parent_span_id
        == next(s for s in spans if s.name == "provider.attempt").span_id
    )
    assert all(s.trace_id.hex() == r.headers["x-request-id"] for s in spans)
    assert {"provider.attempt", "gateway.chat"} <= {
        s.name for s in spans if s.status.code == 2
    }
    assert all(x not in str(batches) + metrics for x in (key, "private-test"))
    print("OTLP and Prometheus passed. One 503,", len(spans), "correlated spans")


if __name__ == "__main__":
    main()
