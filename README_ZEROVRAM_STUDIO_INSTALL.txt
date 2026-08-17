ZEROVRAM STUDIO - QUICK START
================================

1. Run INSTALL_ZEROVRAM_STUDIO.bat. It checks the base installation and does not download large components.
2. Install or start local Ollama and select a model during the first ZeroVRAM Studio launch.
3. For media generation, install ComfyUI with INSTALL_COMFYUI.bat.
   The NVIDIA build is selected by default. Available options:
   INSTALL_COMFYUI.bat nvidia
   INSTALL_COMFYUI.bat nvidia_cu126
   INSTALL_COMFYUI.bat amd
   INSTALL_COMFYUI.bat intel
4. Install models only for the workflow you intend to use with the corresponding INSTALL_WORKFLOW_*.bat.

For data\workflow\iaaaamage_txt2img_animagine_fixed.json:
  INSTALL_IAAAAMAGE_TXT2IMG_ANIMAGINE_FIXED.bat

Despite its filename, this workflow uses the
WAI-Nsfw-Illustrious-15.safetensors checkpoint. CheckpointLoaderSimple loads
its CLIP and VAE from the checkpoint, so separate CLIP or VAE files are not required.

Diagnostics:
  CHECK_ZEROVRAM_STUDIO_INSTALL.bat
  CHECK_GENERATION_DEPENDENCIES.bat

Launch:
  START_ZEROVRAM_STUDIO.bat
  START_COMFYUI.bat
  START_COMFYUI_AND_ZEROVRAM_STUDIO.bat

ComfyUI and large model files are external components and are not included in ZeroVRAMStudio.exe.
The optional voice AI stack (torch, faster-whisper, sounddevice, numpy, and a voice model)
is also not included in the core standalone release. Chat, prompt, Study, and generation UI
work without it; Voice reports missing external dependencies explicitly.
