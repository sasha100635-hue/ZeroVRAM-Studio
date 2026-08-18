# ZeroVRAM Studio

> **Early Demo**
>
> ZeroVRAM Studio is currently an early demonstration build.
> The application is under active development and is not yet feature-complete.

<p align="center">
  <img src="docs/screenshots/zerovram-studio-images-ui.png" alt="ZeroVRAM Studio Images interface" width="100%">
</p>

## Image Generation

![ZeroVRAM Studio Image Generation](docs/screenshots/zerovram-studio-image-generation.png)

## Example Output

![ZeroVRAM Studio Generated Result](docs/screenshots/zerovram-studio-generated-result.png)
## Current Demo Status

ZeroVRAM Studio currently provides a shared AI-assisted image Prompt Writer
with anime-focused technical prompt knowledge.

It can be used with supported image workflows such as Juggernaut, but v0.1.0
does not yet provide separate model-specific Prompt Writers for each checkpoint
or model family.

Other generation workflows can still be used manually when their required
models, Custom Nodes, ComfyUI components, and dependencies are installed and
configured.

For workflows without dedicated AI prompt writing support, users can provide
their own positive and negative prompts directly through the generation
interface.

### Current limitations

- Anime-focused technical visual prompt knowledge is currently included.
- Dedicated model-specific Prompt Writers are not yet available for every image model family.
- Dedicated FLUX / FLUX 2 prompt writing is not yet implemented.
- No FLUX / FLUX 2 workflow is bundled or verified in v0.1.0.
- Video-specific AI prompt writing is not yet implemented.
- Video workflows currently use manually supplied prompts.
- Other model families may require manually supplied prompts.
- Dedicated model-specific prompt knowledge and memory are still under development.
- Some workflows require external models, ComfyUI components, or optional Custom Nodes.

A workflow being available in ZeroVRAM Studio does not necessarily mean that
model-specific AI prompt writing is available for that workflow.

ZeroVRAM Studio intentionally does not treat one universal prompt format as
correct for every model family.

Future development is intended to separate prompt knowledge and memory by model
family so that incompatible syntax, weighting, negative-prompt conventions,
and image/video rules do not interfere with each other.

## Manual Workflows

Generation workflows without dedicated AI prompt writing can still be used
with manually supplied prompts, provided that the required local models,
ComfyUI components, and dependencies are installed.

The generation workflow and the AI Prompt Writer are separate capabilities.

## Overview

ZeroVRAM Studio is a Windows desktop application for local chat and optional media generation. Chat uses a user-configured local Ollama server. Image and video generation use separately installed ComfyUI workflows and models.

The source repository does not contain Ollama, ComfyUI, model weights, checkpoints, generated media, personal chats, personal memory, credentials, or runtime logs.

## Features

- PySide6 desktop interface.
- Local Ollama chat integration.
- Optional ComfyUI image and video generation.
- Animagine and Juggernaut image workflow support.
- Optional HunyuanVideo, LTX-Video, and Wan/MMAudio workflows.
- Visible installation and dependency diagnostics.
- Local runtime storage controlled by the user.

## System Requirements

- Windows 10 or Windows 11, x64.
- A writable installation directory.
- Ollama and an installed compatible model for local chat.
- ComfyUI and compatible GPU resources for optional media generation.
- Sufficient disk space for user-selected model files.
- Git is required only when installing optional Custom Nodes.

Source development additionally requires Python 3.10 and the packages listed in `requirements.txt`.

## Installation

1. Run `SETUP_ZEROVRAM_STUDIO.bat` from the root of the extracted release archive.
2. Follow the visible menu and install only the components you intend to use.
3. Run the diagnostics before starting ZeroVRAM Studio.

Do not move individual files out of the extracted directory.

## Quick Setup

`SETUP_ZEROVRAM_STUDIO.bat` provides these actions:

1. Install or verify Ollama and Qwen 3.5.
2. Install ComfyUI.
3. Install the Animagine workflow dependencies.
4. Install the Juggernaut workflow dependencies.
5. Install optional Custom Nodes.
6. Check the base installation.
7. Check generation dependencies.
8. Start ZeroVRAM Studio.

You may use chat without installing ComfyUI. Media generation requires ComfyUI and the dependencies of the selected workflow.

## Ollama + Qwen

Run option 1 in `SETUP_ZEROVRAM_STUDIO.bat` or run `INSTALL_OLLAMA_QWEN.bat` directly.

The installer checks for Ollama, verifies its Windows digital signature when it downloads the official installer, starts the ZeroVRAM Studio Ollama endpoint at `http://127.0.0.1:11438`, and offers to pull the exact configured Qwen model.

The installer writes `selected_model` only after the user explicitly starts this installation action and the exact model tag is available. ZeroVRAM Studio does not silently substitute another model.

## Optional ComfyUI Setup

Run option 2 in `SETUP_ZEROVRAM_STUDIO.bat` or run `INSTALL_COMFYUI.bat`.

ComfyUI is an external component and is not included in `ZeroVRAMStudio.exe`. The installer downloads the selected official portable archive and verifies the available release metadata before extraction.

Image and video model files are installed separately for the selected workflow.

## Animagine

Use `INSTALL_WORKFLOW_ANIMAGINE.bat` for the Animagine workflow dependencies.

For `iaaaamage_txt2img_animagine_fixed.json`, use `INSTALL_IAAAAMAGE_TXT2IMG_ANIMAGINE_FIXED.bat`. This workflow uses `WAI-Nsfw-Illustrious-15.safetensors`. CLIP and VAE are loaded from the checkpoint by `CheckpointLoaderSimple`.

## Juggernaut

Use `INSTALL_WORKFLOW_JUGGERNAUT.bat` for the Juggernaut workflow dependencies.

The installer does not replace the selected workflow or download unrelated models. Generation succeeds only when the required checkpoint and workflow dependencies are present in the configured ComfyUI installation.

## Custom Nodes

Run `INSTALL_CUSTOM_NODES.bat` only when the selected workflow requires Custom Nodes.

The script requires Git and uses the repositories listed in the included manifest. It may execute each node repository's `requirements.txt` through the embedded ComfyUI Python environment. Review third-party repositories and licenses before installation.

## Diagnostics

- `CHECK_ZEROVRAM_STUDIO_INSTALL.bat` checks the base release layout and writable runtime directories.
- `CHECK_GENERATION_DEPENDENCIES.bat` checks dependencies for selected ComfyUI workflows.
- `START_ZEROVRAM_STUDIO.bat` starts the standalone application.
- `START_COMFYUI.bat` starts an installed portable ComfyUI runtime.
- `START_COMFYUI_AND_ZEROVRAM_STUDIO.bat` starts both components.

A missing optional component is reported as missing. Diagnostics do not claim successful generation when dependencies are unavailable.

## Local Data / Privacy

Runtime chats, memory, diary, settings, generated prompts, media files, logs, database journals, API keys, Study Room sessions, fetched web excerpts, and credentials remain local to the user's installation and are excluded from the source repository.

The repository includes a reviewed stock visual-knowledge database containing technical generation rules only. It contains no research sessions, source URLs, fetched excerpts, personal chats, personal memory, machine-specific paths, or user credentials.

Optional web-backed features send requests only when explicitly enabled by the user. Review the privacy terms of third-party providers before using them.

## Known Limitations

- Ollama, ComfyUI, and model weights are installed separately.
- Media generation depends on the selected workflow, models, Custom Nodes, GPU, and upstream compatibility.
- Optional voice dependencies are not bundled in the core standalone package.
- Custom Node repositories and their Python dependencies are third-party components.
- Real generation must be verified on the target system after dependencies are installed.

## Development Status

ZeroVRAM Studio 0.1.0 is an early demo.

The core desktop and local chat paths have been prepared for standalone use. Optional ComfyUI, voice, image, and video paths depend on external installations and are not claimed as universally verified.
