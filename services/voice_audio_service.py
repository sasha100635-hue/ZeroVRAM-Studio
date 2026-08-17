from __future__ import annotations

from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Any

from app.paths import VOICE_DIR


class VoiceDependencyError(RuntimeError):
    pass


class MicrophoneRecorder:
    def __init__(
        self,
        sample_rate: int = 16000,
    ) -> None:
        self.sample_rate = max(
            8000,
            int(sample_rate),
        )
        self._stream: Any = None
        self._chunks: list[Any] = []
        self._lock = Lock()

    @property
    def active(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        if self.active:
            return
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise VoiceDependencyError(
                "Не установлен sounddevice. "
                "Дополнительные голосовые зависимости не входят в демо. "
                "Список компонентов указан в requirements_voice.txt."
            ) from exc

        with self._lock:
            self._chunks = []

        def callback(
            indata,
            frames,
            time_info,
            status,
        ) -> None:
            del frames, time_info, status
            with self._lock:
                self._chunks.append(indata.copy())

        try:
            self._stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="float32",
                callback=callback,
            )
            self._stream.start()
        except Exception:
            self._stream = None
            raise

    def stop(
        self,
        output_path: Path,
    ) -> Path:
        stream = self._stream
        self._stream = None
        if stream is None:
            raise RuntimeError(
                "Микрофон не записывает."
            )

        stream.stop()
        stream.close()

        try:
            import numpy as np
            import soundfile as sf
        except ImportError as exc:
            raise VoiceDependencyError(
                "Не установлены numpy/soundfile. "
                "Дополнительные голосовые зависимости не входят в демо. "
                "Список компонентов указан в requirements_voice.txt."
            ) from exc

        with self._lock:
            chunks = list(self._chunks)
            self._chunks = []

        if not chunks:
            raise RuntimeError(
                "Микрофон не передал звук."
            )

        audio = np.concatenate(chunks, axis=0)
        duration = len(audio) / float(self.sample_rate)
        if duration < 0.25:
            raise RuntimeError(
                "Запись слишком короткая."
            )

        output_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        sf.write(
            str(output_path),
            audio,
            self.sample_rate,
            subtype="PCM_16",
        )
        return output_path

    def cancel(self) -> None:
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()
        with self._lock:
            self._chunks = []


def _append_audio_log(message: str) -> None:
    try:
        VOICE_DIR.mkdir(parents=True, exist_ok=True)
        log_path = VOICE_DIR / "voice_audio.log"
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(f"[{timestamp}] {str(message).strip()}\n")
    except Exception:
        return


def stop_all_audio() -> None:
    try:
        import sounddevice as sd
    except ImportError:
        return
    sd.stop()


def _device_key(name: str, hostapi_name: str) -> str:
    return (
        f"{str(hostapi_name).strip()}||"
        f"{str(name).strip()}"
    )


def _hostapi_priority(hostapi_name: str) -> int:
    clean = str(hostapi_name).casefold()
    if "wasapi" in clean:
        return 0
    if "directsound" in clean:
        return 1
    if "mme" in clean:
        return 2
    if "wdm-ks" in clean or "wdm ks" in clean:
        return 4
    return 3


def list_output_devices() -> list[dict[str, object]]:
    try:
        import sounddevice as sd
    except ImportError as exc:
        raise VoiceDependencyError(
            "Не установлен sounddevice. Дополнительные голосовые зависимости не входят в демо. Список компонентов указан в requirements_voice.txt."
        ) from exc
    devices = sd.query_devices()
    hostapis = sd.query_hostapis()
    default_index = None
    try:
        raw_default = sd.default.device
        if isinstance(raw_default, (list, tuple)) and len(raw_default) > 1:
            default_index = int(raw_default[1])
    except (TypeError, ValueError, RuntimeError):
        default_index = None
    output_devices: list[dict[str, object]] = []
    for index, raw_device in enumerate(devices):
        device = dict(raw_device)
        max_output_channels = int(device.get("max_output_channels", 0))
        if max_output_channels <= 0:
            continue
        name = str(device.get("name", "")).strip()
        hostapi_index = int(device.get("hostapi", 0))
        try:
            hostapi_name = str(dict(hostapis[hostapi_index]).get("name", "")).strip()
        except (IndexError, TypeError, ValueError):
            hostapi_name = ""
        is_default = index == default_index
        is_wasapi = "wasapi" in hostapi_name.casefold()
        default_mark = " — по умолчанию" if is_default else ""
        recommended_mark = " — рекомендуется" if is_wasapi else ""
        hostapi_mark = f" [{hostapi_name}]" if hostapi_name else ""
        output_devices.append({
            "key": _device_key(name, hostapi_name),
            "label": f"{name}{hostapi_mark}{default_mark}{recommended_mark}",
            "index": index,
            "name": name,
            "hostapi": hostapi_name,
            "default_samplerate": float(device.get("default_samplerate", 48000.0) or 48000.0),
            "max_output_channels": max_output_channels,
            "is_default": is_default,
            "priority": _hostapi_priority(hostapi_name),
        })
    output_devices.sort(key=lambda item: (0 if bool(item["is_default"]) else 1, int(item["priority"]), str(item["name"]).casefold()))
    return [{"key":"","label":"Системное устройство Windows","index":None,"name":"","hostapi":"","default_samplerate":48000.0,"max_output_channels":2,"is_default":True,"priority":-1}, *output_devices]


def resolve_output_device_info(device_key: str) -> dict[str, object]:
    clean_key = str(device_key).strip()
    devices = list_output_devices()
    if not clean_key:
        try:
            import sounddevice as sd
            raw_default = sd.default.device
            output_index = None
            if isinstance(raw_default,(list,tuple)) and len(raw_default)>1:
                candidate=int(raw_default[1])
                if candidate>=0: output_index=candidate
            if output_index is not None:
                info=dict(sd.query_devices(output_index)); hostapis=sd.query_hostapis(); hi=int(info.get('hostapi',0))
                try: hn=str(dict(hostapis[hi]).get('name','')).strip()
                except (IndexError,TypeError,ValueError): hn=''
                return {"key":"","label":f"{str(info.get('name','')).strip()} [{hn}]","index":output_index,"name":str(info.get('name','')).strip(),"hostapi":hn,"default_samplerate":float(info.get('default_samplerate',48000.0) or 48000.0),"max_output_channels":int(info.get('max_output_channels',2) or 2),"is_default":True}
        except Exception as exc:
            _append_audio_log(f"Default output lookup failed: {exc}")
        return {"key":"","label":"Системное устройство Windows","index":None,"name":"","hostapi":"","default_samplerate":48000.0,"max_output_channels":2,"is_default":True}
    for device in devices:
        if str(device.get('key',''))==clean_key: return dict(device)
    selected_name=clean_key.split('||',1)[-1] if '||' in clean_key else clean_key
    raise RuntimeError(f"Выбранное устройство вывода недоступно: {selected_name}. Подключи его и нажми «Обновить устройства» либо выбери другой выход.")


def resolve_output_device(device_key: str) -> tuple[int | None, float, str]:
    info=resolve_output_device_info(device_key)
    return (int(info['index']) if info.get('index') is not None else None, float(info.get('default_samplerate',48000.0)), str(info.get('label','')))


def _normalize_output_audio(audio, channels: int):
    try: import numpy as np
    except ImportError as exc: raise VoiceDependencyError("Не установлен numpy. Дополнительные голосовые зависимости не входят в демо. Список компонентов указан в requirements_voice.txt.") from exc
    source=np.asarray(audio,dtype=np.float32)
    if source.ndim==1: source=source.reshape(-1,1)
    if source.ndim!=2: raise RuntimeError("Неверная форма звукового массива.")
    if channels<=1: return np.ascontiguousarray(source[:,:1])
    if source.shape[1]==1: return np.ascontiguousarray(np.repeat(source,channels,axis=1))
    if source.shape[1]>=channels: return np.ascontiguousarray(source[:,:channels])
    missing=channels-source.shape[1]; extra=np.repeat(source[:,-1:],missing,axis=1)
    return np.ascontiguousarray(np.concatenate([source,extra],axis=1))


def play_audio_to_device(audio, samplerate: int, device_key: str = "") -> str:
    try:
        import numpy as np
        import sounddevice as sd
    except ImportError as exc:
        raise VoiceDependencyError("Не установлены numpy/sounddevice. Дополнительные голосовые зависимости не входят в демо. Список компонентов указан в requirements_voice.txt.") from exc
    info=resolve_output_device_info(device_key)
    device_index=int(info['index']) if info.get('index') is not None else None
    output_rate=max(8000,int(round(float(samplerate))))
    max_channels=max(1,int(info.get('max_output_channels',2) or 2)); channels=2 if max_channels>=2 else 1
    normalized=_normalize_output_audio(audio,channels)
    if normalized.size==0: raise RuntimeError("Звуковой массив пустой.")
    peak=float(np.max(np.abs(normalized)))
    if peak<=0.00001: raise RuntimeError("Синтезирован звук нулевой громкости.")
    try:
        sd.check_output_settings(device=device_index,channels=channels,dtype='float32',samplerate=output_rate)
    except Exception as exc:
        msg=f"Устройство не принимает выбранный формат: {info.get('label','')}; {output_rate} Гц; {channels} канал(а). {exc}"
        _append_audio_log(msg); raise RuntimeError(msg) from exc
    _append_audio_log(f"Playback start | device={info.get('label','')} | index={device_index} | rate={output_rate} | channels={channels} | frames={len(normalized)} | peak={peak:.5f}")
    try:
        with sd.OutputStream(samplerate=output_rate,device=device_index,channels=channels,dtype='float32',latency='high') as stream:
            stream.write(normalized)
    except Exception as exc:
        msg=f"Windows не смог воспроизвести звук через {info.get('label','')}: {exc}"
        _append_audio_log(msg); raise RuntimeError(msg) from exc
    _append_audio_log(f"Playback completed | device={info.get('label','')}")
    return str(info.get('label',''))


def play_test_tone(device_key: str = "", frequency: float = 660.0, duration: float = 0.7) -> str:
    try: import numpy as np
    except ImportError as exc: raise VoiceDependencyError("Не установлен numpy. Дополнительные голосовые зависимости не входят в демо. Список компонентов указан в requirements_voice.txt.") from exc
    info=resolve_output_device_info(device_key)
    samplerate=max(8000,int(round(float(info.get('default_samplerate',48000.0)))))
    frame_count=max(1,int(samplerate*float(duration))); timeline=np.arange(frame_count,dtype=np.float32)/float(samplerate)
    fade_frames=min(frame_count//4,max(1,int(samplerate*0.03))); envelope=np.ones(frame_count,dtype=np.float32)
    if fade_frames>1:
        fade=np.linspace(0.0,1.0,fade_frames,dtype=np.float32); envelope[:fade_frames]=fade; envelope[-fade_frames:]=fade[::-1]
    tone=(0.22*np.sin(2.0*np.pi*float(frequency)*timeline)*envelope).astype(np.float32)
    return play_audio_to_device(tone,samplerate,device_key)
