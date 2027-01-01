# Free Google Colab & Kaggle GPU Setup (Experimental)

> **Experimental:** Google Colab's free managed runtimes prohibit web-service/remote-hosting use without compute units and can be reclaimed without warning. Kaggle warns against running persistent LLM serving or inference APIs on free notebooks. Chassis keeps these notebook generators as optional, user-launched helpers for personal interactive work rather than core dependencies.

Google Colab has no provisioning API, so Chassis generates a self-contained one-cell `.ipynb` notebook that you upload and run manually. It starts `llama-server` with an API key behind a free Cloudflare Quick Tunnel and prints connection details for Chassis.

## Steps

1. In Chassis, go to **Runtimes -> Google Colab Free GPU**.
2. Choose a model source:
   - Default T4 preset: `unsloth/Qwen3.5-4B-GGUF` (`Q4_K_M`, ~2.74 GB)
   - Faster/lighter preset: `unsloth/Qwen3.5-2B-GGUF` (`Q4_K_M`, ~1.28 GB)
   - Custom **Hugging Face repo + quant** (optional HF token for gated repos)
   - **Direct GGUF URL**
3. Optionally adjust context size, parallel slots (default `2` for OpenCode compatibility), max session timer (default `180` minutes), and idle auto-stop timer (default `60` minutes; `0` disables either timer).
4. Click **Generate Colab notebook** and download the `.ipynb`.
5. Open [Google Colab](https://colab.research.google.com/), set **Runtime -> Change runtime type -> T4 GPU -> Save**, reconnect, upload the `.ipynb`, and run its single cell.
   - If the cell reports no GPU, free GPU capacity was not assigned; wait and retry later.
   - On Ubuntu 22.04 (glibc 2.35), the cell automatically builds `llama.cpp` from source for the detected GPU architecture (takes a few extra minutes on first run). When host glibc is 2.38+, it downloads the official CUDA prebuilt binary.
   - Logs are written to `/content/chassis-colab/logs/`; the tail of `llama-server.log` prints in the cell if the server exits early.
6. Copy `CHASSIS_ENDPOINT` from the cell output into **Runtimes -> Remote OpenAI Endpoints** (the generated API key is prefilled), save the runtime, connect a registered model using `CHASSIS_MODEL_ID`, and verify with **Check health** or **Quick Completion Check**.

Direct API: `POST /api/v1/runtimes/colab/notebook` (pass `"target": "kaggle"` for the experimental Kaggle notebook).

## Kaggle Mode (Experimental)

Switch the platform toggle in **Runtimes** from **Google Colab** to **Kaggle** to generate `chassis-kaggle-<model>.ipynb`.

- Reuses the same `llama.cpp` + Cloudflare Quick Tunnel script with `/kaggle/working/chassis-kaggle` storage and a `kaggle_...` API key prefix.
- In Kaggle, open **Settings -> Accelerator** and choose **GPU T4 x2** or **GPU P100**, and turn **Internet** **On** before running the cell.
- Kaggle has warned against persistent LLM serving APIs on free notebooks; sessions can stop without warning and account limits apply. Stop the session when done.

## Hardware & Measured Throughput

Free Colab typically assigns a **Tesla T4** (16 GB GDDR6 VRAM, ~12.7 GB RAM, 2 vCPUs), though assignment is dynamic and not guaranteed.

- The notebook warms up with two short completions and prints `CHASSIS_WARM_OUTPUT_TPS` so you can verify speed on the assigned GPU.
- Upstream reference benchmark (`ggml-org/llama.cpp` issue #29513, T4, 16k context, CUDA, `q8_0` KV cache): ~61 tok/s warm output for `Qwen3.5-4B` `Q4_K_M`.
- Live Chassis gateway test (T4, `Qwen3.5-4B` `Q4_K_M` via Cloudflare Quick Tunnel): **47 to 56 tok/s** output, **~1.2s** TTFT, ~1.3% streaming proxy overhead.

## Important Caveats

- Free Colab sessions can disconnect or be reclaimed without warning; GPU availability and runtime hours are not guaranteed (free notebooks run at most 12 hours when available).
- Traffic travels through a public Cloudflare Quick Tunnel protected by the generated `colab_...` API key.
- Google's Colab FAQ prohibits remote-control (SSH/remote desktop) and web-service/file-hosting use on free managed runtimes without compute units, and notes those runtimes may be terminated without warning. Use this only for personal interactive work, follow Colab's terms, and stop the Colab cell when done.
- Chassis does not auto-provision or auto-stop Colab sessions.
- Cloudflare Quick Tunnels time out after ~100 to 120 seconds (`HTTP 524`), so multi-turn coding tool calls are more reliable than huge single-shot generations.
