<div align="center">

# 📡 KAIROS
### Kernel-Level AI Intent Resource Orchestration System

*An explainable agentic LLM framework for intent translation, ML-based dynamic network slicing,
and Linux kernel-level resource allocation*

Next Generation Networks module project

> 📸 **[Add banner or dashboard screenshot here]**
> Save it as `docs/images/banner.png`, then replace this line with `![KAIROS dashboard](docs/images/banner.png)`

</div>

---

## 📖 About

KAIROS is a hardware-based miniature of an O-RAN style slicing loop. A **Raspberry Pi 4B** is the edge router and
Wi-Fi hotspot. An **XGBoost** model classifies live traffic into the three 5G slice types (**eMBB**, **uRLLC**,
**mMTC**), an allocator enforces per-slice bandwidth with Linux **`tc` (HTB)** and **`iptables`** marks, and a
**local LLM** (Ollama) lets an operator observe and change the network in plain language.

The project grew in two stages:

1. **Simulation (laptop):** Scapy + XGBoost wrote predictions to a shared SQLite bus; a PRB allocator
   (160 PRBs for a 30 MHz carrier) and a Streamlit dashboard visualised it. See [`archive/`](archive/).
2. **Real hardware (this repo's focus):** the loop moved to the Pi, which enforces slices on real client traffic,
   with an agentic LLM layer and a React dashboard on top.

> ✏️ **Scope note:** slicing is *emulated* with Linux traffic control on one Wi-Fi hop. It is not a real RAN or
> 5G core. The agent is **operator-driven**: it acts when asked. Autonomous operation is future work.

## ✨ What it does

| Layer | Component | Role |
|---|---|---|
| Perception | `live_classifier.py` (Pi) | Sniffs `wlan0` with Scapy, builds flows, extracts 14 features every 2 s, labels each flow with XGBoost |
| Decision and enforcement | `allocator.py` (Pi) | Reads real demand as the `tc` byte-counter delta, sets HTB class rates with a 10% minimum share, marks packets 10 / 20 / 30 with `iptables` |
| Transport | `ws_server.py` (Pi) | Pushes live state to the dashboard over WebSocket (port 8765) |
| Control API | `api_server.py` (laptop) | Runs actions on the Pi over SSH and keeps the applied-rules registry |
| Agent | `agent.py` (laptop) | Local LLM with tool calling, tool-choice guard, CSV audit log, viewable reasoning |
| Interface | React dashboard (laptop) | Live slice rates, device table with status tags, threat banner, agent chat |

### Agent tools (8)

| Tool | Purpose |
|---|---|
| `get_network_state` | Read slice rates and active devices |
| `force_slice` | Move a device to a slice (expires after a set time so the allocator resumes control) |
| `block_malicious_ip` / `unblock_ip` | Drop or restore traffic by IP address |
| `block_device` / `unblock_device` | Drop or restore traffic by **MAC address**, which survives IP changes |
| `set_bandwidth_cap` / `remove_bandwidth_cap` | Limit or release one device's speed |

### Safeguards

- IPv4 and MAC validation on both the agent and API sides, with no shell injection through SSH
- The Pi's own address, the Pi's own MACs, the computer running the API, and anything in `PROTECTED_MACS` cannot be blocked
- Idempotent rules: repeated blocks do not stack, and re-capping replaces the old cap
- Destructive tools are described as "only if the user explicitly asks", and a code-level guard corrects wrong tool choices
- Every command is written to a daily CSV audit log (`pc_agent/logs/`, not committed)

## 🖼️ Screenshots

> 📸 **[Add image of the live dashboard]** → `docs/images/dashboard.png`
>
> 📸 **[Add image of a device showing MAC BLOCKED and IP BLOCKED tags]** → `docs/images/blocked-tags.png`
>
> 📸 **[Add image of the agent chat with the 🧠 Thinking dropdown open]** → `docs/images/agent-chat.png`
>
> 📸 **[Add photo of the Raspberry Pi testbed]** → `docs/images/hardware.png`

## 🎬 Demo video

> 🎥 **[Add demo video]** → put the file in `docs/videos/` (under 50 MB), or upload to YouTube (unlisted) and paste the link here.

## 🏗️ Architecture

> 🖼️ **[Add architecture diagram]** → `docs/diagrams/architecture.png` (the figure from the report, page 4)

```
 Clients (laptop, phone, IoT)  10.42.0.x
          │  Wi-Fi hotspot (wlan0)
          ▼
 ┌──────────────────────────────┐   SSH :22     ┌────────────────────────────────┐
 │ Raspberry Pi 4B  (data plane)│◄──────────────│ Laptop  (control plane)        │
 │  live_classifier  XGBoost    │               │  api_server.py   FastAPI :8000 │
 │  allocator   tc HTB+iptables │──WebSocket───►│  chat_server.py  bridge  :8001 │
 │  ws_server               8765│   live state  │  agent.py   Ollama LLM         │
 └───────────────┬──────────────┘               │  dashboard  React/Vite   :5173 │
                 │ eth0                         └──────────────┬─────────────────┘
                 └──── Ethernet (Windows ICS 192.168.137.x) ───┘──► Internet
```

Closed loop: sniff and classify (every 2 s) → allocate (tc delta, 10% floor) → enforce (HTB + iptables marks) → observe and act (dashboard and agent).

## 📊 Results (lab testbed)

| Measure | Result | Notes |
|---|---|---|
| Classifier accuracy, held-out test set | **98.9%** (177 flows) | Two errors, both eMBB ↔ uRLLC |
| Classifier accuracy, real captured flows | **97.18%**, macro F1 0.98 | 4 eMBB flows labelled uRLLC, 1 the other way |
| Inference on the Pi | 0.0382 ms per flow, 6.76 ms for 177 flows | Model RAM 2.18 MB |
| Allocator on the Pi | 11.65 MB RAM, 123.9 ms average loop | Targets react within 1 to 2 cycles |
| Throughput and loss on `wlan0` | Saturates at about **57 Mbps**, **0%** packet loss | One lab setup, few clients |
| End-to-end demo | Client moved mMTC → eMBB by the agent: speed test rose from about 1.5 to above 10 Mbps | |

> ⚠️ **Read these results carefully.** The mMTC class has only 4 test flows. The test and real-data sets have identical
> class counts and may overlap, so treat accuracy as an upper bound. Enforcement under a saturating per-slice load has
> not been verified yet. Whether the 57 Mbps ceiling comes from the Pi's Wi-Fi hardware or its CPU is not isolated.

> 📸 **[Add results charts]** → `docs/results/` (confusion matrices, throughput, packet loss, allocation).

## 📁 Repository structure

```
kairos-5g-slicing/
├── README.md
├── requirements.txt         laptop Python packages
├── docs/                    images, videos, diagrams, results, report, setup notes
├── pc_agent/                laptop: agent.py, api_server.py, chat_server.py (+ legacy ui.py)
├── dashboard/               React (Vite) live dashboard
├── raspberry_pi/            Pi: classifier/, allocator/, ws_server.py
├── ml/                      feature extraction and model training
├── evaluation/              inference benchmark, throughput and packet-loss tests
├── models/                  trained XGBoost model (.joblib)
└── archive/                 v1 simulation and older material
```

## ✅ Prerequisites

- Python 3.11 on the laptop (we used a Conda env named `agent_ui`) and Python 3 on the Pi (Debian 13)
- Node.js 20 or newer (install normally from nodejs.org)
- [Ollama](https://ollama.com) with a tool-calling model, default `lfm2.5:latest` (`ollama pull lfm2.5`)
- Raspberry Pi 4B running Debian 13, with `iproute2` and the `iptables` compatibility package installed
- Passwordless SSH from the laptop to the Pi (key based)
- Windows Internet Connection Sharing on the Ethernet adapter to the Pi (laptop side `192.168.137.1`)

## 🚀 Getting started

**1. Clone**
```bash
git clone https://github.com/<owner>/kairos-5g-slicing.git
cd kairos-5g-slicing
```

**2. Raspberry Pi** (hotspot first: `nmcli` hotspot on `wlan0`, IPv4 forwarding on, SSH on)
```bash
sudo pip3 install -r raspberry_pi/requirements.txt --break-system-packages
sudo python3 raspberry_pi/classifier/live_classifier.py   # terminal 1
sudo python3 raspberry_pi/allocator/allocator.py          # terminal 2
python3 raspberry_pi/ws_server.py                         # terminal 3 (port 8765)
```
Reset the Pi's network state with `sudo tc qdisc del dev wlan0 root` and `sudo iptables -t mangle -F`.

**3. Laptop backend** (from `pc_agent/`)
```bash
pip install -r ../requirements.txt
uvicorn api_server:app --port 8000
uvicorn chat_server:app --port 8001
```

**4. Dashboard** (from `dashboard/`)
```bash
npm install
npm run dev
```
Open http://localhost:5173.

## ⚙️ Configuration

| Setting | Where | Default |
|---|---|---|
| Pi address and user | `PI_IP`, `PI_USER` in `pc_agent/api_server.py`; `WS_URI` in `dashboard/src/hooks.js` and `pc_agent/ui.py` | `192.168.137.175`, `projectpi` |
| Pi state files | `UI_STATE_FILE`, `SRC_STATE_FILE`, `DST_STATE_FILE` in `api_server.py` | `/home/projectpi/...` |
| Ollama model | env `OLLAMA_MODEL` | `lfm2.5:latest` |
| Context size / GPU layers | env `OLLAMA_NUM_CTX`, `OLLAMA_NUM_GPU` | `4096`, `12` (low-VRAM laptop GPU) |
| Agent → API URL | env `NETWORK_API_URL` | `http://localhost:8000` |
| Audit log folder | env `OLLAMA_LOG_DIR` | `pc_agent/logs/` |
| Never-block MACs | env `PROTECTED_MACS` (comma separated) | empty |

Never commit the hotspot password, SSH keys or `.env` files.

## 🚧 Known limitations

- Only 4 mMTC test flows; the accuracy figures are an upper bound
- Throughput tops out at about 57 Mbps; classifier and shaper compete for the Pi's CPU under heavy load
- Slice reallocation after an IP change takes about 2 to 4 seconds
- The decision loop is 2 seconds, so "near-real-time" here means seconds, not milliseconds
- The agent reacts to operator requests; it does not yet decide on its own
- MAC blocking can be bypassed by MAC spoofing, and phones with private Wi-Fi addresses may change their MAC
- The LLM runs on a 6 GB laptop GPU, so replies are slow

## 🗺️ Roadmap

- [x] Simulation: classify, then allocate (SQLite bus, PRB allocator, Streamlit)
- [x] Slicing on the Pi with `tc` HTB and `iptables`
- [x] Tool-calling agent, React dashboard, MAC and IP blocking
- [x] Daily CSV audit log and viewable agent reasoning
- [ ] Agent acts autonomously on signals (`tc` overlimits, uRLLC latency, flood detection)
- [ ] Larger, more balanced dataset and an independent test capture
- [ ] Per-slice `iperf` tests with latency and jitter
- [ ] API authentication and confirmation prompts for destructive actions
- [ ] Pi services as `systemd` units behind one start script

## 👥 Team

| Name | Role |
|---|---|
| W P H G Dharmapala | *e.g. agent and API* |
| B G A D Priyanga | *e.g. Raspberry Pi networking* |
| H P A Silva | *e.g. ML and dashboard* |

*Add student IDs only if the repository stays private.*

## 📄 License

*Add a license here, or remove this section if the repository is only for coursework.*
