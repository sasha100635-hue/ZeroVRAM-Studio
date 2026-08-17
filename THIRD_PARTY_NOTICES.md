# Third-Party Components

ZeroVRAM Studio uses or can integrate with third-party software. This inventory identifies components visible in the source and Windows release. It does not replace the license notices supplied by each upstream project.

## Bundled With Windows Release

| Component | Role | Upstream project/package | License |
| --- | --- | --- | --- |
| CPython 3.10 runtime | Python runtime | Python / CPython | See upstream distribution / not bundled in this repository. |
| Qt 6 | Desktop user interface | The Qt Company / Qt | See upstream distribution / not bundled in this repository. |
| PySide6 | Python Qt bindings | Qt for Python / PySide6 | See upstream distribution / not bundled in this repository. |
| Shiboken6 | PySide6 binding support | Qt for Python / Shiboken6 | See upstream distribution / not bundled in this repository. |
| OpenSSL | Runtime cryptographic library | OpenSSL | See upstream distribution / not bundled in this repository. |
| SQLite | Local database runtime | SQLite | See upstream distribution / not bundled in this repository. |
| libffi | Foreign-function interface support | libffi | See upstream distribution / not bundled in this repository. |
| cffi | Python foreign-function interface | cffi | See upstream distribution / not bundled in this repository. |
| Microsoft Visual C++ runtime | Windows runtime support | Microsoft Visual C++ Redistributable | See upstream distribution / not bundled in this repository. |
| SoundFile / libsndfile | Optional audio file support | PySoundFile / libsndfile | See upstream distribution / not bundled in this repository. |
| pypdf | PDF text processing | pypdf | See upstream distribution / not bundled in this repository. |

## Downloaded By Optional Installers

These components are not included in the source repository. Their installers or model files are downloaded only when the user explicitly runs the corresponding optional installer.

| Component | Role | Upstream project/package | License |
| --- | --- | --- | --- |
| Ollama | Local model runtime | Ollama | See upstream distribution / not bundled in this repository. |
| ComfyUI | Local media-generation runtime | ComfyUI | See upstream distribution / not bundled in this repository. |
| KJNodes | Optional ComfyUI custom nodes | KJNodes | See upstream distribution / not bundled in this repository. |
| VideoHelperSuite | Optional ComfyUI video nodes | ComfyUI-VideoHelperSuite | See upstream distribution / not bundled in this repository. |
| MMAudio | Optional audio-generation nodes/models | MMAudio | See upstream distribution / not bundled in this repository. |
| Hugging Face model files | Optional local model weights | Model-specific upstream repositories | See each model's upstream distribution and license. |

## Optional / Referenced Components

These packages are referenced by optional voice features and are not included in the public source repository as model installers or model weights.

| Component | Role | Upstream project/package | License |
| --- | --- | --- | --- |
| PyTorch | Optional voice inference | PyTorch | See upstream distribution / not bundled in this repository. |
| NumPy | Optional audio processing | NumPy | See upstream distribution / not bundled in this repository. |
| sounddevice | Optional audio input/output | python-sounddevice | See upstream distribution / not bundled in this repository. |
| faster-whisper | Optional speech recognition | faster-whisper | See upstream distribution / not bundled in this repository. |
| OmegaConf | Optional Silero configuration support | OmegaConf | See upstream distribution / not bundled in this repository. |
| Silero models | Optional speech synthesis model | Silero Models | See upstream distribution / not bundled in this repository. |

No project license for ZeroVRAM Studio is provided by this file.
