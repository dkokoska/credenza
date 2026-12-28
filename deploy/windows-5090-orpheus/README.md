# Windows 5090 Orpheus 3B TTS Worker (for Metis)

Run **Orpheus 3B** natively on your Windows RTX 5090 (`d5090` / `100.83.194.0`) so Metis uses ultra-expressive studio-grade speech whenever your workstation is awake — and silently falls back to Ubuntu fp32 Kokoro (`blend_transatlantic`) whenever it's asleep or you're away.

---

## Option A — Recommended for RTX 5090 (Blackwell): LM Studio + Orpheus-FastAPI

Zero PyTorch `sm_120` CUDA headaches. LM Studio runs the GGUF model natively on your 5090 (`~4 GB VRAM`), and `Orpheus-FastAPI` converts the audio tokens to clean 24 kHz WAV over an OpenAI-compatible endpoint.

### 1. Load Orpheus 3B GGUF in LM Studio
1. Install [LM Studio](https://lmstudio.ai/) on Windows.
2. Search & download **`orpheus-3b-0.1-ft-Q8_0.gguf`** (by `lex-au` or `unsloth` / `bartowski`).
3. Open the **Developer (Local Server)** tab in LM Studio.
4. Load `orpheus-3b-0.1-ft-Q8_0.gguf` (full GPU offload on RTX 5090) and click **Start Server** on port **`1234`**.

### 2. Start Orpheus-FastAPI on Port `5005`
Open **PowerShell** (as Administrator once if you want the firewall rule added automatically) and run:

```powershell
# From the credenza repo, or copy start-orpheus-5090.ps1 anywhere on Windows:
powershell -ExecutionPolicy Bypass -File .\start-orpheus-5090.ps1
```

This script:
- Clones/updates `lex-au/Orpheus-FastAPI` into `%USERPROFILE%\orpheus-5090`
- Sets up a Python virtual environment and installs dependencies
- Configures `ORPHEUS_API_URL=http://127.0.0.1:1234/v1/completions` and `ORPHEUS_PORT=5005`
- Opens Windows Firewall TCP **`5005`** on Private networks (so Ubuntu `atlas` can reach `http://100.83.194.0:5005` over Tailscale or LAN)
- Starts `Orpheus-FastAPI` listening on `0.0.0.0:5005`

---

## Option B — Alternative: Docker Desktop + GPU Compose

If you prefer Docker Desktop with WSL2 NVIDIA Container Toolkit:

```powershell
git clone https://github.com/lex-au/Orpheus-FastAPI.git
cd Orpheus-FastAPI
docker compose -f docker-compose-gpu.yml up -d
```

Then allow inbound TCP port **`5005`** in Windows Defender Firewall.

---

## Connect to Credenza / Metis

1. In Credenza, open **System Settings → AI & Models → Metis Voice & 3D Avatar**.
2. Confirm **Windows 5090 Orpheus URL** is `http://100.83.194.0:5005` (your `d5090` Tailscale IP).
3. Click **Test 5090** — it should turn green with latency (typically `<10 ms` on LAN).
4. Set **Voice Engine** to **Auto · 5090 Orpheus → Kokoro Fallback** and pick your favorite Orpheus voice (`Tara`, `Leah`, `Jess`, `Mia`, `Zoe`, `Leo`, `Dan`, `Zac`).
5. Click **Test Voice** — the badge will show **`Orpheus 5090`** when served by your 5090, or **`Kokoro CPU`** when automatically falling back!

> **Tip:** To auto-start on login, add a Windows Task Scheduler entry running `powershell -ExecutionPolicy Bypass -File C:\path\to\start-orpheus-5090.ps1`.
