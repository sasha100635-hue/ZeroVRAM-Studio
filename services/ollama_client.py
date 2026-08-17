from __future__ import annotations

import json
import logging
import math
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from threading import Event
from typing import Any

from app.paths import LOGS_DIR


LOGS_DIR.mkdir(parents=True, exist_ok=True)
LOGGER = logging.getLogger('yumiko.ollama')
if not LOGGER.handlers:
    handler = logging.FileHandler(LOGS_DIR / 'ollama_debug.log', encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s | %(levelname)s | %(message)s'))
    LOGGER.addHandler(handler)
    LOGGER.setLevel(logging.INFO)
    LOGGER.propagate = False


_THINK_BLOCK = re.compile(r'<think>.*?</think>', flags=re.IGNORECASE | re.DOTALL)
_CONTEXT_ERROR = re.compile(
    r'(exceed_context_size|exceeds the available context size|context size)',
    flags=re.IGNORECASE,
)
CANCELLED_MESSAGE = 'Запрос остановлен пользователем.'
DEFAULT_NUM_CTX = 8192
DEFAULT_NUM_PREDICT = 1024
DEFAULT_MAX_HISTORY_MESSAGES = 18


@dataclass(frozen=True)
class OllamaResult:
    ok: bool
    text: str
    error: str = ''


@dataclass(frozen=True)
class _StreamResult:
    content: str
    thinking_seen: bool
    done_reason: str
    chunks: int
    completed: bool


class ContextWindowError(RuntimeError):
    pass


class OllamaClient:
    def __init__(
        self,
        base_url: str,
        timeout: int = 300,
        *,
        num_ctx: int = DEFAULT_NUM_CTX,
        num_predict: int = DEFAULT_NUM_PREDICT,
        max_history_messages: int = DEFAULT_MAX_HISTORY_MESSAGES,
    ) -> None:
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout
        self.num_ctx = max(4096, int(num_ctx))
        self.num_predict = max(256, min(int(num_predict), self.num_ctx // 2))
        self.max_history_messages = max(4, int(max_history_messages))

    def list_models(self) -> list[str]:
        payload = self._request_json('GET', '/api/tags')
        return [
            str(model['name'])
            for model in payload.get('models', [])
            if isinstance(model, dict) and isinstance(model.get('name'), str)
        ]

    def chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.75,
        cancel_event: Event | None = None,
    ) -> str:
        self._raise_if_cancelled(cancel_event)
        prepared = self._prepare_messages(messages, aggressive=False)

        try:
            first = self._stream_chat_once(
                model=model,
                messages=prepared,
                temperature=temperature,
                cancel_event=cancel_event,
                num_predict=self.num_predict,
            )
        except ContextWindowError:
            LOGGER.warning(
                'Context overflow before generation; retrying with aggressive compaction | model=%s',
                model,
            )
            return self._retry_chat(
                model=model,
                messages=messages,
                temperature=temperature,
                cancel_event=cancel_event,
                reason='context_overflow',
            )

        clean = self._clean_content(first.content)
        if self._is_complete(first, clean):
            return clean

        reason = first.done_reason or ('stream_incomplete' if not first.completed else 'empty')
        LOGGER.warning(
            'Incomplete answer; retrying | model=%s | chars=%s | completed=%s | reason=%s | chunks=%s',
            model,
            len(clean),
            first.completed,
            reason,
            first.chunks,
        )
        return self._retry_chat(
            model=model,
            messages=messages,
            temperature=temperature,
            cancel_event=cancel_event,
            reason=reason,
        )

    def _retry_chat(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float,
        cancel_event: Event | None,
        reason: str,
    ) -> str:
        self._raise_if_cancelled(cancel_event)
        retry_messages = [dict(message) for message in messages]
        retry_messages.append(
            {
                'role': 'user',
                'content': (
                    'Regenerate the complete final answer to the latest user '
                    'request. Return only the final answer, without internal '
                    'reasoning or mention of this retry. Keep the same response '
                    'language requested by the latest user message.'
                ),
            }
        )
        compacted = self._prepare_messages(retry_messages, aggressive=True)
        retry_predict = min(max(self.num_predict, 1536), self.num_ctx // 2)
        try:
            second = self._stream_chat_once(
                model=model,
                messages=compacted,
                temperature=min(float(temperature), 0.45),
                cancel_event=cancel_event,
                num_predict=retry_predict,
            )
        except ContextWindowError as exc:
            raise RuntimeError(
                'Переписка слишком большая даже после автоматического сокращения. '
                'Создай новый чат; важная память Юмико останется сохранённой.'
            ) from exc

        clean = self._clean_content(second.content)
        if self._is_complete(second, clean):
            LOGGER.info('Retry completed successfully | model=%s | trigger=%s', model, reason)
            return clean

        if clean and second.completed:
            # A second length stop may be a genuinely long answer. Return it only
            # when it is substantial, never the tiny fragments seen in the bug.
            if second.done_reason == 'length' and len(clean) >= 400:
                LOGGER.warning(
                    'Retry reached output limit but produced substantial content | model=%s | chars=%s',
                    model,
                    len(clean),
                )
                return clean

        raise RuntimeError(
            'Ollama не смогла сформировать завершённый ответ после автоматического повтора. '
            'Подробности: logs\\ollama_debug.log'
        )

    def ping(self) -> bool:
        self.list_models()
        return True

    def _stream_chat_once(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float,
        cancel_event: Event | None,
        num_predict: int,
    ) -> _StreamResult:
        self._raise_if_cancelled(cancel_event)
        payload: dict[str, Any] = {
            'model': model,
            'messages': messages,
            'stream': True,
            'think': False,
            'keep_alive': '10m',
            'options': {
                'temperature': float(temperature),
                'num_ctx': self.num_ctx,
                'num_predict': int(num_predict),
            },
        }
        request = urllib.request.Request(
            f'{self.base_url}/api/chat',
            data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
            headers={
                'Content-Type': 'application/json',
                'Accept': 'application/x-ndjson',
            },
            method='POST',
        )

        content_parts: list[str] = []
        thinking_seen = False
        done_reason = ''
        chunk_count = 0
        completed = False
        image_count = sum(
            len(message.get('images', []))
            for message in messages
            if isinstance(message.get('images'), list)
        )
        LOGGER.info(
            'POST /api/chat | model=%s | messages=%s | images=%s | num_ctx=%s | num_predict=%s | think=false | stream=true',
            model,
            len(messages),
            image_count,
            self.num_ctx,
            num_predict,
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                while True:
                    self._raise_if_cancelled(cancel_event)
                    raw_line = response.readline()
                    if not raw_line:
                        break
                    chunk_count += 1
                    try:
                        item = json.loads(raw_line.decode('utf-8'))
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        LOGGER.warning('Invalid NDJSON chunk skipped: %s', exc)
                        continue

                    error = item.get('error')
                    if isinstance(error, str) and error.strip():
                        if _CONTEXT_ERROR.search(error):
                            raise ContextWindowError(error.strip())
                        raise RuntimeError(error.strip())

                    message = item.get('message')
                    if isinstance(message, dict):
                        content = message.get('content')
                        if isinstance(content, str) and content:
                            content_parts.append(content)
                        for key in ('thinking', 'reasoning', 'reasoning_content'):
                            reasoning = message.get(key)
                            if isinstance(reasoning, str) and reasoning:
                                thinking_seen = True

                    top_response = item.get('response')
                    if isinstance(top_response, str) and top_response:
                        content_parts.append(top_response)
                    if item.get('done') is True:
                        completed = True
                        reason_value = item.get('done_reason')
                        if isinstance(reason_value, str):
                            done_reason = reason_value
                        break
        except urllib.error.HTTPError as exc:
            details = exc.read().decode('utf-8', errors='replace')
            LOGGER.exception('Ollama HTTP %s | model=%s | %s', exc.code, model, details[:1000])
            if exc.code == 400 and _CONTEXT_ERROR.search(details):
                raise ContextWindowError(details) from exc
            raise RuntimeError(f'Ollama HTTP {exc.code}: {details}') from exc
        except urllib.error.URLError as exc:
            LOGGER.exception('Cannot connect to Ollama | model=%s', model)
            raise RuntimeError(f'Не удалось подключиться к Ollama: {exc.reason}') from exc
        except TimeoutError as exc:
            LOGGER.exception('Ollama timeout | model=%s', model)
            raise RuntimeError('Ollama слишком долго не отвечает.') from exc

        self._raise_if_cancelled(cancel_event)
        content = ''.join(content_parts)
        LOGGER.info(
            'Completed | model=%s | content_chars=%s | thinking=%s | chunks=%s | completed=%s | reason=%s',
            model,
            len(content),
            thinking_seen,
            chunk_count,
            completed,
            done_reason or '-',
        )
        return _StreamResult(content, thinking_seen, done_reason, chunk_count, completed)

    def _prepare_messages(
        self,
        messages: list[dict[str, Any]],
        *,
        aggressive: bool,
    ) -> list[dict[str, Any]]:
        copied = [self._copy_message(message) for message in messages if isinstance(message, dict)]
        if not copied:
            return []

        reserve = max(self.num_predict if not aggressive else 1536, 512)
        safety = 768 if aggressive else 512
        token_budget = max(1200, self.num_ctx - reserve - safety)
        system_budget = max(700, int(token_budget * (0.36 if aggressive else 0.45)))
        history_limit = max(6, self.max_history_messages // 2) if aggressive else self.max_history_messages

        systems = [message for message in copied if message.get('role') == 'system']
        dialogue = [message for message in copied if message.get('role') != 'system']
        dialogue = dialogue[-history_limit:]

        result: list[dict[str, Any]] = []
        used = 0
        if systems:
            system_text = '\n\n'.join(
                str(message.get('content', '')).strip()
                for message in systems
                if str(message.get('content', '')).strip()
            )
            system_text = self._clip_text_to_tokens(system_text, system_budget)
            if system_text:
                result.append({'role': 'system', 'content': system_text})
                used += self._estimate_message_tokens(result[-1])

        available = max(400, token_budget - used)
        selected_reversed: list[dict[str, Any]] = []
        for message in reversed(dialogue):
            estimate = self._estimate_message_tokens(message)
            is_latest = not selected_reversed
            if estimate <= available:
                selected_reversed.append(message)
                available -= estimate
                continue
            if is_latest:
                clipped = dict(message)
                clipped['content'] = self._clip_text_to_tokens(
                    str(message.get('content', '')),
                    max(220, available - 32),
                )
                selected_reversed.append(clipped)
            break

        selected = list(reversed(selected_reversed))
        omitted = len(copied) - len(result) - len(selected)
        if omitted > 0:
            note = (
                f'Техническая заметка: {omitted} старых сообщений исключены из текущего '
                'контекста из-за лимита. Используй сохранённую память и последние реплики.'
            )
            if result and result[0].get('role') == 'system':
                result[0]['content'] = (str(result[0].get('content', '')) + '\n\n' + note).strip()
            else:
                result.insert(0, {'role': 'system', 'content': note})
            LOGGER.info(
                'Context compacted | original_messages=%s | sent_messages=%s | omitted=%s | aggressive=%s | estimated_tokens=%s',
                len(copied),
                len(result) + len(selected),
                omitted,
                aggressive,
                sum(self._estimate_message_tokens(item) for item in result + selected),
            )

        return result + selected

    @staticmethod
    def _copy_message(message: dict[str, Any]) -> dict[str, Any]:
        copied: dict[str, Any] = {
            'role': str(message.get('role', 'user')),
            'content': str(message.get('content', '')),
        }
        images = message.get('images')
        if isinstance(images, list) and images:
            copied['images'] = list(images)
        return copied

    @classmethod
    def _estimate_message_tokens(cls, message: dict[str, Any]) -> int:
        content = str(message.get('content', ''))
        text_tokens = max(4, math.ceil(len(content) / 3.2) + 8)
        images = message.get('images')
        image_tokens = 900 * len(images) if isinstance(images, list) else 0
        return text_tokens + image_tokens

    @staticmethod
    def _clip_text_to_tokens(text: str, token_limit: int) -> str:
        clean = str(text or '').strip()
        char_limit = max(200, int(token_limit * 3.2))
        if len(clean) <= char_limit:
            return clean
        head = int(char_limit * 0.62)
        tail = max(80, char_limit - head - 80)
        return (
            clean[:head].rstrip()
            + '\n\n[...часть контекста автоматически сокращена...]\n\n'
            + clean[-tail:].lstrip()
        )

    @staticmethod
    def _is_complete(result: _StreamResult, clean: str) -> bool:
        return bool(clean) and result.completed and result.done_reason not in {'length'}

    @staticmethod
    def _raise_if_cancelled(cancel_event: Event | None) -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError(CANCELLED_MESSAGE)

    @staticmethod
    def _clean_content(text: str) -> str:
        return _THINK_BLOCK.sub('', text or '').strip()

    def _request_json(
        self,
        method: str,
        endpoint: str,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        data = None
        headers = {'Content-Type': 'application/json'}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        request = urllib.request.Request(
            f'{self.base_url}{endpoint}',
            data=data,
            headers=headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as exc:
            details = exc.read().decode('utf-8', errors='replace')
            raise RuntimeError(f'Ollama HTTP {exc.code}: {details}') from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f'Не удалось подключиться к Ollama: {exc.reason}') from exc
        except json.JSONDecodeError as exc:
            raise RuntimeError('Ollama вернула повреждённый JSON.') from exc
