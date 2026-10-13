"""One provider HTTP effect owned and deadline-killed by its parent process.

Explicit configuration arrives only through stdin; no environment keys, Django
settings, retries, redirects or provider/source tools are read or invoked here.
"""
import json
import sys
from datetime import datetime, timezone
from urllib.parse import urlsplit


def run():
    raw = sys.stdin.buffer.read(131073)
    if len(raw) > 131072:
        raise ValueError("request too large")
    request = json.loads(raw)
    url = request["url"]
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("invalid endpoint")
    key = request["api_key"]
    if type(key) is not str or not key.strip() or len(key) > 8192:
        raise ValueError("invalid dedicated credential")
    deadline = datetime.fromisoformat(request["deadline"])
    remaining = (deadline - datetime.now(timezone.utc)).total_seconds()
    if not 0 < remaining <= 120 or type(request["payload"]) is not dict:
        raise ValueError("deadline expired")
    import requests
    with requests.Session() as session:
        session.trust_env = False
        response = session.post(url, json=request["payload"],
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
            allow_redirects=False, stream=True, timeout=(min(5, remaining / 2), min(30, remaining / 2)))
        try:
            if not 200 <= response.status_code < 300:
                raise ValueError("provider request failed")
            result = bytearray()
            for chunk in response.iter_content(8192):
                if datetime.now(timezone.utc) >= deadline:
                    raise TimeoutError("deadline expired")
                result.extend(chunk)
                if len(result) > 1048576:
                    raise ValueError("response too large")
            # Only response bytes are emitted; errors never print request/config.
            sys.stdout.buffer.write(result)
        finally:
            response.close()


if __name__ == "__main__":
    try:
        run()
    except BaseException:  # noqa: BLE001 - child errors must never print credentials/request bytes
        sys.exit(1)
