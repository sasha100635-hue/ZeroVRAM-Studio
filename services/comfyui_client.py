from __future__ import annotations

import json
import mimetypes
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from services.comfy_payload_guard import sanitize_comfy_prompt_payload


@dataclass(frozen=True)
class ComfyOutput:
    filename: str
    subfolder: str
    output_type: str
    media_type: str


class ComfyUIClient:
    def __init__(
        self,
        base_url: str,
        timeout: int = 30,
    ) -> None:
        clean = base_url.strip().rstrip("/")
        if not clean:
            clean = "http://127.0.0.1:8188"
        self.base_url = clean
        self.timeout = max(5, int(timeout))
        self.client_id = uuid.uuid4().hex

    def health(self) -> dict[str, Any]:
        try:
            value = self._get_json("/system_stats")
        except RuntimeError:
            value = self._get_json("/object_info")
        return value if isinstance(value, dict) else {}

    def queue_prompt(
        self,
        workflow: dict[str, Any],
    ) -> str:
        payload = self._post_json(
            "/prompt",
            {
                "prompt": workflow,
                "client_id": self.client_id,
            },
        )
        prompt_id = str(payload.get("prompt_id", "")).strip()
        if not prompt_id:
            error = payload.get("error") or payload
            raise RuntimeError(
                f"ComfyUI не вернул prompt_id: {error}"
            )
        return prompt_id

    def upload_image(
        self,
        source: Path,
        subfolder: str = "yumiko_references",
    ) -> str:
        source = Path(source)

        if not source.is_file():
            raise FileNotFoundError(
                f"Референс не найден: {source}"
            )

        boundary = (
            "----YumikoBoundary"
            + uuid.uuid4().hex
        )
        content_type = (
            mimetypes.guess_type(
                source.name
            )[0]
            or "application/octet-stream"
        )
        parts: list[bytes] = []

        def field(
            name: str,
            value: str,
        ) -> None:
            parts.extend(
                [
                    (
                        f"--{boundary}\r\n"
                        .encode("ascii")
                    ),
                    (
                        "Content-Disposition: "
                        "form-data; "
                        f'name="{name}"'
                        "\r\n\r\n"
                    ).encode("utf-8"),
                    str(value).encode("utf-8"),
                    b"\r\n",
                ]
            )

        field("type", "input")
        field("subfolder", subfolder)
        field("overwrite", "true")

        parts.extend(
            [
                (
                    f"--{boundary}\r\n"
                    .encode("ascii")
                ),
                (
                    "Content-Disposition: "
                    "form-data; "
                    'name="image"; '
                    f'filename="{source.name}"'
                    "\r\n"
                ).encode("utf-8"),
                (
                    f"Content-Type: "
                    f"{content_type}"
                    "\r\n\r\n"
                ).encode("ascii"),
                source.read_bytes(),
                b"\r\n",
                (
                    f"--{boundary}--\r\n"
                    .encode("ascii")
                ),
            ]
        )

        data, _ = self._request(
            "/upload/image",
            method="POST",
            data=b"".join(parts),
            headers={
                "Content-Type": (
                    "multipart/form-data; "
                    f"boundary={boundary}"
                )
            },
        )

        try:
            payload = json.loads(
                data.decode("utf-8")
            )
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise RuntimeError(
                "ComfyUI не подтвердил "
                "загрузку референса."
            ) from exc

        if not isinstance(payload, dict):
            raise RuntimeError(
                "ComfyUI вернул неверный ответ "
                "при загрузке референса."
            )

        name = str(
            payload.get("name")
            or source.name
        ).strip()
        folder = str(
            payload.get("subfolder")
            or ""
        ).strip()

        if not name:
            raise RuntimeError(
                "ComfyUI не вернул "
                "имя референса."
            )

        return (
            f"{folder.rstrip('/')}/{name}"
            if folder
            else name
        )

    def delete_queued(
        self,
        prompt_id: str,
    ) -> None:
        clean = str(
            prompt_id or ""
        ).strip()

        if not clean:
            return

        try:
            self._post_json(
                "/queue",
                {
                    "delete": [
                        clean
                    ]
                },
            )
        except RuntimeError:
            return

    def wait_for_outputs(
        self,
        prompt_id: str,
        cancel_event: Event | None = None,
        timeout_seconds: int = 3600,
        poll_seconds: float = 1.0,
    ) -> list[ComfyOutput]:
        deadline = time.monotonic() + max(10, int(timeout_seconds))
        while time.monotonic() < deadline:
            if cancel_event is not None and cancel_event.is_set():
                self.interrupt()
                raise RuntimeError(
                    "Генерация остановлена пользователем."
                )

            history = self._get_json(f"/history/{prompt_id}")
            entry = None
            if isinstance(history, dict):
                entry = history.get(prompt_id)
                if entry is None and "outputs" in history:
                    entry = history

            if isinstance(entry, dict):
                status = entry.get("status")
                if isinstance(status, dict):
                    status_text = str(
                        status.get("status_str", "")
                    ).casefold()
                    messages = status.get("messages", [])
                    if status_text in {"error", "failed"}:
                        raise RuntimeError(
                            f"ComfyUI завершил workflow с ошибкой: {messages}"
                        )

                outputs = self._collect_outputs(entry.get("outputs"))
                completed = bool(outputs)
                if isinstance(status, dict):
                    completed = completed or bool(
                        status.get("completed", False)
                    )
                if completed:
                    if not outputs:
                        raise RuntimeError(
                            "Workflow завершён, но не вернул фото или видео. "
                            "Проверь узел сохранения результата."
                        )
                    return outputs

            time.sleep(max(0.2, float(poll_seconds)))

        raise TimeoutError(
            f"ComfyUI не завершил задание за {timeout_seconds} секунд."
        )

    def download_output(
        self,
        output: ComfyOutput,
        destination: Path,
    ) -> Path:
        query = urlencode(
            {
                "filename": output.filename,
                "subfolder": output.subfolder,
                "type": output.output_type,
            }
        )
        data, content_type = self._get_bytes(f"/view?{query}")
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)

        suffix = Path(output.filename).suffix
        if not suffix:
            suffix = mimetypes.guess_extension(
                content_type.split(";", 1)[0]
            ) or ".bin"
        target = destination.with_suffix(suffix)
        target.write_bytes(data)
        return target

    def interrupt(self) -> None:
        try:
            self._post_json("/interrupt", {})
        except RuntimeError:
            return

    def release_memory(
        self,
        *,
        unload_models: bool = True,
        free_memory: bool = True,
    ) -> bool:
        """Best-effort VRAM release before loading the Ollama vision model."""
        try:
            self._post_json(
                "/free",
                {
                    "unload_models": bool(unload_models),
                    "free_memory": bool(free_memory),
                },
            )
        except RuntimeError:
            return False
        return True

    def _collect_outputs(
        self,
        raw_outputs: Any,
    ) -> list[ComfyOutput]:
        if not isinstance(raw_outputs, dict):
            return []
        collected: list[ComfyOutput] = []
        seen: set[tuple[str, str, str]] = set()
        for node_output in raw_outputs.values():
            if not isinstance(node_output, dict):
                continue
            for field, media_type in (
                ("images", "image"),
                ("gifs", "video"),
                ("videos", "video"),
                ("audio", "audio"),
            ):
                values = node_output.get(field, [])
                if not isinstance(values, list):
                    continue
                for item in values:
                    if not isinstance(item, dict):
                        continue
                    filename = str(item.get("filename", "")).strip()
                    if not filename:
                        continue
                    subfolder = str(item.get("subfolder", ""))
                    output_type = str(item.get("type", "output"))
                    key = (filename, subfolder, output_type)
                    if key in seen:
                        continue
                    seen.add(key)
                    collected.append(
                        ComfyOutput(
                            filename=filename,
                            subfolder=subfolder,
                            output_type=output_type,
                            media_type=media_type,
                        )
                    )
        return collected

    def _get_json(self, path: str) -> Any:
        data, _content_type = self._request(
            path,
            method="GET",
        )
        try:
            return json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"ComfyUI вернул не JSON для {path}."
            ) from exc

    def _post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(sanitize_comfy_prompt_payload(payload)).encode("utf-8")
        data, _content_type = self._request(
            path,
            method="POST",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        if not data:
            return {}
        try:
            value = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"ComfyUI вернул не JSON для {path}."
            ) from exc
        return value if isinstance(value, dict) else {}

    def _get_bytes(self, path: str) -> tuple[bytes, str]:
        return self._request(path, method="GET")

    def _request(
        self,
        path: str,
        method: str,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[bytes, str]:
        url = self.base_url + path
        request = Request(
            url,
            data=data,
            method=method,
            headers=headers or {},
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                return (
                    response.read(),
                    str(response.headers.get("Content-Type", "")),
                )
        except HTTPError as exc:
            try:
                details = exc.read().decode("utf-8", errors="replace")
            except Exception:
                details = str(exc)
            raise RuntimeError(
                f"ComfyUI HTTP {exc.code}: {details[:1600]}"
            ) from exc
        except URLError as exc:
            raise RuntimeError(
                f"ComfyUI недоступен по адресу {self.base_url}: {exc.reason}"
            ) from exc
        except TimeoutError as exc:
            raise RuntimeError(
                f"ComfyUI не ответил вовремя: {self.base_url}"
            ) from exc
