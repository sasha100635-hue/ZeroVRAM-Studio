from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class VramReleaseResult:
    servers_checked: int
    servers_reached: int
    models_found: int
    models_unloaded: int
    errors: tuple[str, ...] = ()


class VramReleaseService:
    def __init__(
        self,
        urls: list[str] | tuple[str, ...],
        timeout: float = 2.5,
    ) -> None:
        unique: list[str] = []
        for value in urls:
            clean = str(value).strip().rstrip("/")
            if clean and clean not in unique:
                unique.append(clean)
        self.urls = tuple(unique)
        self.timeout = max(0.5, float(timeout))

    def release_all(
        self,
        wait_seconds: float = 1.5,
    ) -> VramReleaseResult:
        reached = 0
        found = 0
        unloaded = 0
        errors: list[str] = []

        for base_url in self.urls:
            try:
                models = self._running_models(base_url)
            except Exception as exc:
                errors.append(f"{base_url}: {exc}")
                continue

            reached += 1
            found += len(models)

            for model in models:
                try:
                    self._unload_model(base_url, model)
                except Exception as exc:
                    errors.append(
                        f"{base_url} / {model}: {exc}"
                    )
                else:
                    unloaded += 1

        if unloaded > 0 and wait_seconds > 0:
            time.sleep(min(10.0, max(0.0, float(wait_seconds))))

        return VramReleaseResult(
            servers_checked=len(self.urls),
            servers_reached=reached,
            models_found=found,
            models_unloaded=unloaded,
            errors=tuple(errors),
        )

    def _running_models(self, base_url: str) -> list[str]:
        payload = self._request_json(
            base_url,
            "GET",
            "/api/ps",
        )
        values = payload.get("models", [])
        if not isinstance(values, list):
            return []

        result: list[str] = []
        for item in values:
            if not isinstance(item, dict):
                continue
            name = item.get("name") or item.get("model")
            if isinstance(name, str) and name.strip():
                clean = name.strip()
                if clean not in result:
                    result.append(clean)
        return result

    def _unload_model(
        self,
        base_url: str,
        model: str,
    ) -> None:
        # Ollama unloads a loaded model when keep_alive is zero.
        self._request_json(
            base_url,
            "POST",
            "/api/generate",
            {
                "model": model,
                "prompt": "",
                "stream": False,
                "keep_alive": 0,
            },
        )

    def _request_json(
        self,
        base_url: str,
        method: str,
        endpoint: str,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        data = None
        headers = {"Content-Type": "application/json"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")

        request = Request(
            f"{base_url}{endpoint}",
            data=data,
            headers=headers,
            method=method,
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
        except HTTPError as exc:
            details = exc.read().decode(
                "utf-8",
                errors="replace",
            )
            raise RuntimeError(
                f"HTTP {exc.code}: {details[:300]}"
            ) from exc
        except URLError as exc:
            raise RuntimeError(str(exc.reason)) from exc
        except TimeoutError as exc:
            raise RuntimeError("таймаут") from exc

        if not raw:
            return {}
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("повреждённый JSON") from exc
        return value if isinstance(value, dict) else {}
