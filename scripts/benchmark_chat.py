import argparse
import json
import statistics
import time
import urllib.error
import urllib.request
from typing import Any


def _post_json(url: str, payload: dict[str, Any], api_key: str | None = None) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(url=url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc


def _extract_assistant_text(response: dict[str, Any]) -> str:
    choices = response.get("choices") or []
    if not choices:
        return ""
    msg = choices[0].get("message") or {}
    content = msg.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text":
                parts.append(part.get("text") or "")
        return "\n".join(parts).strip()
    return ""


def _measure(
    url: str,
    model: str,
    messages: list[dict[str, Any]],
    api_key: str | None = None,
) -> tuple[float, dict[str, Any]]:
    start = time.perf_counter()
    data = _post_json(url, {"model": model, "messages": messages, "stream": False}, api_key=api_key)
    elapsed_ms = (time.perf_counter() - start) * 1000
    return elapsed_ms, data


def _percentile(sorted_values: list[float], p: float) -> float:
    if not sorted_values:
        return 0.0
    idx = int(round((p / 100) * (len(sorted_values) - 1)))
    return sorted_values[idx]


def _summary(samples: list[float]) -> dict[str, float]:
    values = sorted(samples)
    return {
        "count": float(len(values)),
        "avg_ms": round(statistics.mean(values), 2) if values else 0.0,
        "p50_ms": round(_percentile(values, 50), 2),
        "p95_ms": round(_percentile(values, 95), 2),
        "p99_ms": round(_percentile(values, 99), 2),
        "min_ms": round(values[0], 2) if values else 0.0,
        "max_ms": round(values[-1], 2) if values else 0.0,
    }


def run_benchmark(base_url: str, model: str, loops: int, api_key: str | None) -> dict[str, Any]:
    endpoint = f"{base_url.rstrip('/')}/v1/chat/completions"

    cold_messages = [{"role": "user", "content": "Benchmark cold start ping."}]
    cold_ms, cold_resp = _measure(endpoint, model, cold_messages, api_key)
    cold_assistant = _extract_assistant_text(cold_resp)

    warm_samples: list[float] = []
    for idx in range(loops):
        messages = [{"role": "user", "content": f"Warm benchmark ping #{idx}"}]
        elapsed, _ = _measure(endpoint, model, messages, api_key)
        warm_samples.append(elapsed)

    seed_user = {"role": "user", "content": "Reusable session seed."}
    seed_assistant = {"role": "assistant", "content": cold_assistant or "Seed acknowledged."}
    reuse_samples: list[float] = []
    for idx in range(loops):
        messages = [
            seed_user,
            seed_assistant,
            {"role": "user", "content": f"Reuse benchmark follow-up #{idx}"},
        ]
        elapsed, _ = _measure(endpoint, model, messages, api_key)
        reuse_samples.append(elapsed)

    return {
        "endpoint": endpoint,
        "model": model,
        "cold_start_ms": round(cold_ms, 2),
        "warm": _summary(warm_samples),
        "reuse_session": _summary(reuse_samples),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark /v1/chat/completions latency.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="API base URL")
    parser.add_argument("--model", required=True, help="Model name")
    parser.add_argument("--loops", type=int, default=5, help="Number of warm/reuse iterations")
    parser.add_argument("--api-key", default=None, help="Bearer token if API key is enabled")
    parser.add_argument("--out", default=None, help="Optional output JSON file path")
    args = parser.parse_args()

    result = run_benchmark(args.base_url, args.model, max(1, args.loops), args.api_key)
    output = json.dumps(result, ensure_ascii=False, indent=2)
    print(output)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(output)


if __name__ == "__main__":
    main()
