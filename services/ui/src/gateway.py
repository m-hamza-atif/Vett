import json
from time import monotonic
from collections.abc import Iterator
from typing import Any

import httpx


class GatewayError(RuntimeError):
    pass


class Gateway:
    def __init__(self, base_url: str, token: str = "") -> None:
        self.base_url = base_url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            timeout = 435 if method == "POST" and path.endswith("/challenge") else 20
            with httpx.Client(timeout=timeout, trust_env=False) as client:
                reply = client.request(method, self.base_url + path, headers=self.headers, **kwargs)
                reply.raise_for_status()
                return reply.json() if reply.content else None
        except httpx.HTTPStatusError as exc:
            detail = None
            if exc.response.is_client_error:
                try:
                    detail = exc.response.json().get("detail")
                except ValueError:
                    pass
            message = detail if isinstance(detail, str) else f"Gateway returned HTTP {exc.response.status_code}."
            raise GatewayError(message) from exc
        except (ValueError, httpx.RequestError) as exc:
            raise GatewayError("Could not get a response from the gateway.") from exc

    def events(self, run_id: str, after: int) -> Iterator[tuple[int, dict[str, Any]]]:
        headers = {**self.headers, "Accept": "text/event-stream", "Last-Event-ID": str(after)}
        try:
            with httpx.Client(timeout=httpx.Timeout(3, read=1.5), trust_env=False) as client:
                with client.stream("GET", f"{self.base_url}/runs/{run_id}/events",
                                   headers=headers, params={"after": after}) as response:
                    response.raise_for_status()
                    deadline = monotonic() + 1.5
                    for item in parse_events(response.iter_lines(), after):
                        yield item
                        if monotonic() >= deadline:
                            break
        except (httpx.TimeoutException, httpx.RemoteProtocolError):
            return
        except httpx.HTTPError as exc:
            raise GatewayError("Live events are temporarily unavailable.") from exc


def parse_events(lines: Iterator[str], after: int = 0) -> Iterator[tuple[int, dict[str, Any]]]:
    event_id: int | None = None
    kind = ""
    data: list[str] = []
    for line in lines:
        if not line:
            if data:
                try:
                    payload = json.loads("\n".join(data))
                    if isinstance(payload, dict):
                        offset = event_id if event_id is not None else after + 1
                        if offset > after:
                            yield offset, {"event": kind or payload.get("event", "message"), **payload}
                            after = offset
                except ValueError:
                    pass
            event_id, kind, data = None, "", []
        elif line.startswith("id:"):
            try:
                event_id = int(line.partition(":")[2])
            except ValueError:
                event_id = None
        elif line.startswith("event:"):
            kind = line.partition(":")[2].strip()
        elif line.startswith("data:"):
            data.append(line.partition(":")[2].removeprefix(" "))
