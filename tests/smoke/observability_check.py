"""Run against the dedicated observability_smoke.sh incident stack."""

import os
import time

import httpx


def wait_for(fetch):
    for _ in range(60):
        try:
            value = fetch()
            if value:
                return value
        except (httpx.HTTPError, ValueError, KeyError):
            pass
        time.sleep(1)
    raise TimeoutError(fetch.__name__)


def main():
    with httpx.Client(trust_env=False, timeout=3) as client:

        def json_get(url, **params):
            r = client.get("http://127.0.0.1:" + url, params=params)
            r.raise_for_status()
            return r.json()

        def dashboard():
            return json_get("3000/api/dashboards/uid/gateway-local")["dashboard"][
                "panels"
            ]

        def query(expr):
            return json_get("9090/api/v1/query", query=expr)["data"]["result"]

        def scrape():
            return any(v["value"][1] == "1" for v in query('up{job="gateway"}'))

        panels = wait_for(dashboard)
        assert len(panels) == 8
        wait_for(scrape)
        response = client.post(
            "http://127.0.0.1:18080/v1/chat/completions",
            headers={"Authorization": "Bearer " + os.environ["GATEWAY_KEY"]},
            json={
                "model": "gateway-default",
                "messages": [{"role": "user", "content": "probe-canary"}],
            },
        )
        assert response.status_code == 503
        trace_id = response.headers["x-request-id"]

        def trace():
            data = json_get("16686/api/traces/" + trace_id)["data"]
            # The two processes export batches independently.
            if data and {"gateway.chat", "provider.attempt", "mock.generate"} <= {
                s["operationName"] for s in data[0]["spans"]
            }:
                return data
            return None

        def recorded():
            return query(
                'gateway_requests_total{status="503",outcome="provider_unavailable"}'
            )

        data = wait_for(trace)
        assert "probe-canary" not in str(data)
        assert {"gateway.chat", "provider.attempt", "mock.generate"} <= {
            s["operationName"] for s in data[0]["spans"]
        }
        assert wait_for(recorded)[0]["value"][1] == "1"
        for panel in panels:
            for target in panel["targets"]:
                query(target["expr"])
        print(
            "Verified 8 Grafana panels, Prometheus queries and one cross-service 503 trace"
        )


if __name__ == "__main__":
    main()
