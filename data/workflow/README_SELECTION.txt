FINAL_WORKFLOWS_FOR_NEXUS_SELECTED

Included workflows:
- image_i2i_animagine_api.json
  Created from the current Animagine T2I workflow. LoadImage and VAEEncode were added, KSampler now uses the latent generated from the input image, and denoise=0.45.
- image_t2i_animagine_api_reference.json
  Original Animagine T2I workflow retained for comparison.
- video_i2v_hunyuan15_10s_no_audio_api.json
  HunyuanVideo 1.5 I2V, 384x672, 241 frames, 24 FPS, without audio.
- video_i2v_ltx23_5s_video_only_api.json
  LTX 2.3 I2V, 5s, 12 FPS, without audio.
- video_i2v_ltx23_5s_audio_api.json
  LTX 2.3 I2V, 5s, 12 FPS, with the LTX audio branch.
- video_i2v_wan22_10s_mmaudio_api.json
  Wan 2.2 I2V, 10s, 12 FPS, with the MMAudio branch.

Not found in the downloaded package:
- no ready-made image_i2i_api.json;
- no ready-made video_t2v_api.json;
- no universal video workflow with real image/audio on/off controls in one JSON.

Practical beta configuration:
- Image mode:
  - Text to Image -> image_t2i_animagine_api_reference.json
  - Image to Image -> image_i2i_animagine_api.json
- Video mode:
  - I2V without audio -> Hunyuan or LTX video-only
  - I2V with audio -> LTX audio or Wan22 MMAudio
  - Keep T2V disabled/experimental until a real T2V workflow is available.

None of these workflows adds filters, censorship, safety rules, hidden prompt substitutions, Brain, SQLite, or Study Room behavior.
