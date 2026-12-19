<div align="center">

# 📡 KAIROS

### Kernel-Level AI Intent Resource Orchestration System

*An explainable agentic LLM framework for intent translation, ML-based dynamic network slicing, and Linux kernel-level resource allocation*

![License](https://img.shields.io/badge/license-MIT-blue)
![Python](https://img.shields.io/badge/python-3.11-3776AB?logo=python&logoColor=white)
![React](https://img.shields.io/badge/dashboard-React%20%2B%20Vite-61DAFB?logo=react&logoColor=black)
![Ollama](https://img.shields.io/badge/LLM-Ollama%20(local)-000000)
![Raspberry Pi](https://img.shields.io/badge/edge-Raspberry%20Pi%204B-C51A4A?logo=raspberrypi&logoColor=white)
![Version](https://img.shields.io/badge/current-v2.0%20tc%20layer-00CC96)

Next Generation Networks (NGN) module project · research prototype

<img src="v2.0_tc_layer_implementation/docs/images/normal_network.png" alt="KAIROS v2.0 dashboard showing live slice rates, device table and the agent copilot" width="900">

</div>

---

## Contents

1. [At a glance](#-at-a-glance)
2. [Why this project: intent-driven networking and the 6G direction](#-why-this-project-intent-driven-networking-and-the-6g-direction)
3. [Choose a version](#-choose-a-version)
4. [KAIROS v2.0: the tc-layer implementation](#-kairos-v20-the-tc-layer-implementation)
5. [Results](#-results-v20-on-the-raspberry-pi-testbed)
6. [Getting started with v2.0](#-getting-started-with-v20)
7. [KAIROS v1.0: the simulation stage](#-kairos-v10-the-simulation-stage)
8. [Repository structure](#-repository-structure)
9. [Known limitations](#-known-limitations)
10. [Roadmap](#-roadmap)
11. [Team, acknowledgements, license](#-team)

---

## ✨ At a glance

KAIROS turns a sentence such as *"limit 10.42.0.67 to 5 Mbps"* into a validated action on the Linux kernel of a Raspberry Pi edge router, and shows its reasoning while doing so.

| | |
|---|---|
| **Intent translation** | A local LLM (Ollama) maps natural-language requests to 8 validated tools, with a code-level guard against wrong tool choices |
| **ML slicing** | XGBoost labels live flows as **eMBB**, **uRLLC** or **mMTC** every 2 s from 14 flow-statistics features (no port numbers, no payload) |
| **Kernel enforcement** | `tc` HTB classes shape each slice, `iptables` marks steer each device, a `tc` policer caps single devices, and `iptables` DROP rules block by IP or MAC |
| **Explainability** | Visible reasoning (🧠 Thinking), a per-command action trace, and a daily CSV audit log |
| **Hardware testbed** | Raspberry Pi 4B hotspot, Windows laptop control plane, React live dashboard |
| **Measured** | 97.18% accuracy on real flows, 0.038 ms inference per flow, about 57 Mbps over `wlan0` with 0% packet loss |

> ✏️ **Scope note.** Slicing is *emulated* with Linux traffic control on one Wi-Fi hop. KAIROS is not a real RAN or 5G/6G core. The agent is **operator-driven**: it acts when asked, and autonomous operation is future work.

---

## 🌐 Why this project: intent-driven networking and the 6G direction

Four problems motivate the work:

1. **Static allocation wastes capacity.** A fixed split lets an idle slice hold bandwidth while another starves.
2. **Manual slice management does not scale.** Identifying traffic and pushing policy by hand is slow and error-prone.
3. **Traffic must be recognised without trusting ports or labels.** Encrypted, mixed-protocol traffic forces the classifier to learn from *behaviour*: packet size, timing and rate.
4. **Network control is not accessible to non-experts.** `tc` and `iptables` are powerful but unforgiving. An operator should be able to state an intent in plain language and have it applied safely.

The fourth problem is the research centre of KAIROS. **Intent-based, AI-native network management** is a recurring theme in 6G research: instead of configuring parameters, an operator expresses a goal and the network works out how to meet it. KAIROS builds a small but complete version of that loop on real hardware:

```
intent (natural language)  →  tool call (validated)  →  kernel rule (tc / iptables)
        ▲                                                         │
        └────── explanation (reasoning + audit log) ◄── observation (ML + tc counters)
```

Research questions the testbed is built to answer:

| # | Question | Where it is addressed |
|---|---|---|
| RQ1 | Can a flow-statistics classifier label slices accurately and cheaply enough to run on an edge board? | [Classifier results](#1-classifier-xgboost) |
| RQ2 | Can a small **local** LLM turn operator intent into safe, correct kernel actions? | [Agent and intent translation](#intent-translation-the-6g-research-core) |
| RQ3 | Can every automated action be made explainable and auditable? | [Explainability](#explainability-and-audit) |
| RQ4 | Does kernel-level shaping follow demand without dropping traffic? | [Allocator and throughput results](#3-allocator) |

---

## 🧭 Choose a version

| | **v1.0: simulation** | **v2.0: tc-layer implementation** ⭐ |
|---|---|---|
| Folder | [`v1.0_simulation/`](v1.0_simulation/) | [`v2.0_tc_layer_implementation/`](v2.0_tc_layer_implementation/) |
| Runs on | One Windows laptop | Raspberry Pi 4B (data plane) plus laptop (control plane) |
| Traffic | Sniffed on the laptop's own interface | Real client traffic on the Pi's Wi-Fi hotspot |
| Classifier | Scapy + XGBoost, 2 s windows | Same model and 14 features, now on the Pi |
| Allocation | PRB shares (160 PRBs, 30 MHz) computed every 0.5 s | **Per-slice bandwidth enforced by `tc` HTB**, 2 s loop with real byte counters |
| Enforcement | None: shares are computed and visualised | **Kernel-level**: HTB classes, `iptables` marks, `tc` policer, DROP rules |
| State exchange | SQLite shared bus | Atomic JSON files plus a WebSocket push |
| Interface | Streamlit dashboard | React dashboard plus Streamlit legacy UI |
| LLM agent | none | **Local Ollama agent, 8 tools, explainable** |
| Evaluation | Offline model metrics | Accuracy, inference cost, allocator behaviour, throughput and loss on hardware |

**Start with v2.0.** v1.0 is kept as the origin of the classify-then-allocate loop and for the offline model training pipeline.

---

## 🚀 KAIROS v2.0: the tc-layer implementation

v2.0 moves the loop onto real hardware. A Raspberry Pi 4B is the edge router and Wi-Fi hotspot; every decision ends in a rule inside the Linux kernel.

### System architecture

```mermaid
flowchart LR
    CLI["Wi-Fi clients<br/>10.42.0.x"] -->|"packets"| CL
    subgraph PI["Raspberry Pi 4B - data plane"]
        CL["live_classifier.py<br/>Scapy + XGBoost, 2 s"] -->|"network_state.json"| AL
        AL["allocator.py<br/>tc HTB + iptables marks"] -->|"network_state_ui.json"| WS["ws_server.py<br/>WebSocket :8765"]
        AL --> KER["Linux kernel on wlan0<br/>HTB 1:10 / 1:20 / 1:30"]
    end
    subgraph PC["Windows laptop - control plane"]
        UI["React dashboard :5173"] -->|"POST /agent/chat"| CH["chat_server.py :8001"]
        CH --> AG["agent.py<br/>Ollama LLM, 8 tools"]
        AG -->|"HTTP tools"| API["api_server.py :8000"]
    end
    WS -->|"live state"| UI
    API -->|"SSH: iptables / tc"| KER
    API -->|"ollama.json override"| AL
    API -.->|"/api/rules"| UI
```

An interactive version of this map (click any node for details) is in [`docs/architecture`](v2.0_tc_layer_implementation/docs/architecture/Agentic%20Slicing_%20Architecture%20Map.html). Download it and open it in a browser, or use the [HTML preview](https://htmlpreview.github.io/?https://github.com/A-Deshan148/KAIROS/blob/main/v2.0_tc_layer_implementation/docs/architecture/Agentic%20Slicing_%20Architecture%20Map.html).

The closed loop, end to end:

1. **Sniff and classify** (every 2 s): flows on `wlan0` become 14 features and an XGBoost slice label per device.
2. **Allocate**: the allocator reads the real `tc` byte-counter delta of each slice and converts demand into weights with a 10% floor.
3. **Enforce**: HTB class rates are retuned and every device's packets are marked 10, 20 or 30 with `iptables`.
4. **Observe and act**: the dashboard shows the live state over WebSocket, and the agent changes the network on request.

### Layer by layer

#### 1. Perception: `live_classifier.py` (Pi)

| Aspect | Detail |
|---|---|
| Capture | Scapy `sniff` on `wlan0`, promiscuous, IP packets only |
| Flow key | 5-tuple: source IP, destination IP, source port, destination port, protocol |
| Window | 2.0 s; buffers are snapshotted and cleared each cycle |
| Eligibility | A flow needs 3 or more packets in the window to be classified |
| Features (14) | `num_packets`, `duration_s`, `total_bytes`, `throughput_mbps`, `packet_rate_pps`, packet size mean / std / min / max, inter-arrival time mean / std / min / max (ms), `protocol` |
| Inference | XGBoost model plus label encoder, loaded with `joblib` |
| Device mapping | The label is assigned to the flow's **destination IP** when it is in `10.42.0.x` (the downstream view of each client); if a device has several flows in a window, the last one processed wins |
| Tracking | A device is dropped after 4 consecutive empty windows (8 s) |
| Output | `network_state.json` (**json-1**), written atomically only when the state changes |

#### 2. Decision and enforcement: `allocator.py` (Pi)

On start-up the allocator measures real internet speed with a speed test (capped at 80 Mbps to protect the Pi's Wi-Fi, falling back to 50 Mbps if the test fails) and builds the kernel structure on `wlan0`:

| Kernel object | Setting |
|---|---|
| Root qdisc | `htb`, handle `1:`, `default 30`, `r2q 1` |
| Class `1:10` (eMBB) | Initial rate 70% of capacity, ceil = capacity, `quantum 30000` |
| Class `1:20` (uRLLC) | Initial rate 20% of capacity, ceil = capacity, `quantum 30000` |
| Class `1:30` (mMTC) | Initial rate 10% of capacity, ceil = capacity, `quantum 30000` (default class) |
| Filters | `fw` filters map packet marks 10, 20, 30 to classes `1:10`, `1:20`, `1:30` |

Every 2 seconds the loop then:

1. Reads `tc -s class show` and computes the **byte delta** of each class since the last round. The counters are cumulative, so using the delta is what lets bandwidth fall back when a slice goes idle.
2. Converts the deltas to weights: `max(10%, share of traffic)`, renormalised to sum to 1.
3. Applies the new rates with `tc class change` (rate = capacity × weight, ceil = capacity).
4. Chooses the flow source: the classifier output (**json-1**), or, for 10 rounds (about 20 s) after `ollama.json` (**json-2**) changes, the agent's override.
5. Writes `network_state_ui.json` (**json-3**: live rates plus active flows) atomically.
6. Flushes the `mangle` table and re-adds one `MARK` rule per device: `iptables -t mangle -A POSTROUTING -d <ip> -j MARK --set-mark 10|20|30`.

#### 3. Transport: `ws_server.py` (Pi)

Watches `network_state_ui.json` by modification time (1 s poll) and broadcasts changes to every connected client on port **8765**. A new client receives the current state immediately. This replaced SSH polling, which caused read time-outs.

#### 4. Control API: `api_server.py` (laptop)

A FastAPI service on port **8000** that never runs commands locally: every action is executed on the Pi over SSH (`BatchMode`, 5 s connect time-out, no `shell=True`). It also keeps the **applied-rules registry** (`rules_state.json`) that drives the dashboard's Status column.

<details>
<summary><b>API reference</b></summary>

| Method and path | Body | Effect on the Pi |
|---|---|---|
| `GET /api/state` | | Reads `network_state_ui.json` over SSH |
| `GET /api/rules` | | Applied rules per IP; expired forced slices are pruned |
| `POST /api/action/force_slice` | `{ip, slice_name}` | Replaces that device's `MARK` rule and writes the `ollama.json` override |
| `POST /api/action/block_ip` | `{ip}` | `DROP` in `INPUT` and `FORWARD` by source IP (idempotent) |
| `POST /api/action/unblock_ip` | `{ip}` | Deletes every matching IP `DROP` rule |
| `POST /api/action/block_device` | `{device}` (MAC or IP) | Resolves the MAC from the Pi's neighbour table, then `DROP` by `-m mac --mac-source` |
| `POST /api/action/unblock_device` | `{device}` (MAC or IP) | Deletes the MAC `DROP` rules; uses the stored MAC if the device is offline |
| `POST /api/action/cap_bandwidth` | `{ip, mbps}` (1 to 1000) | `clsact` egress hook plus a `u32` filter with `police rate <n>mbit burst 100k conform-exceed drop` |
| `POST /api/action/uncap_bandwidth` | `{ip}` | Deletes that device's policer filter |
| `POST /agent/chat` (`chat_server.py`, port 8001) | `{message, history}` | Returns `{reply, thinking}` |

</details>

#### 5. Agent: `agent.py` (laptop)

| Aspect | Detail |
|---|---|
| Model | Any Ollama model with tool calling; default `lfm2.5:latest` |
| Tool loop | Up to 5 tool rounds per message; each result is returned to the model as a `tool` message |
| Tools | 8, listed below |
| Tool-choice guard | Small models often pick an IP tool for a MAC or device request. `_route_device_intent` detects a MAC address or the words *mac* / *device* in the request and switches to `block_device` / `unblock_device`; the audit log records `[switched from ...]` |
| Low-VRAM operation | `num_ctx 4096`, `num_gpu 12` for a 6 GB GPU, `keep_alive 10m`, **automatic CPU fallback** on out-of-memory |

| Tool | Purpose |
|---|---|
| `get_network_state` | Read slice rates and active devices (always used before changes) |
| `force_slice` | Move a device to eMBB, uRLLC or mMTC (temporary override) |
| `block_malicious_ip` / `unblock_ip` | Drop or restore traffic by IP address |
| `block_device` / `unblock_device` | Drop or restore traffic by **MAC address**, which survives IP changes |
| `set_bandwidth_cap` / `remove_bandwidth_cap` | Limit or release one device's download speed |

#### 6. Dashboard: `dashboard/` (React 19 + Vite)

A single page built from three hooks and three component files. All shared state comes from the hooks in `hooks.js`, which `App.jsx` calls once and passes down as props; there is no router, context or store.

| Piece | Role |
|---|---|
| `usePiStream` | WebSocket to the Pi (`ws://<pi>:8765`), reconnects every 3 s |
| `useRules` | Polls `/api/rules` every 2 s, keeps the last good copy on error |
| `useNow` | 1 s clock that drives the forced-slice countdown |
| `Widgets.jsx` | Animated metric cards and the SVG slice donut |
| `DeviceTable.jsx` | Devices with status tags: `MAC BLOCKED`, `IP BLOCKED`, `CAPPED n Mbps`, `FORCED → SLICE (Ns left)` |
| `ChatPanel.jsx` | Agent chat with the 🧠 Thinking dropdown |
| Threat mode | A blocked device turns on a pulsing red frame, a hazard banner and an *ACCESS DENIED* stamp |
| Dev proxy | `vite.config.js` forwards `/api` to `:8000` and `/agent` to `:8001` |

### Intent translation: the 6G research core

Each row is one natural-language intent and the full chain it triggers:

| Operator intent | Tool call | API endpoint | Kernel action on the Pi |
|---|---|---|---|
| "What devices are connected?" | `get_network_state()` | `GET /api/state` | none (reads `network_state_ui.json`) |
| "Move 10.42.0.67 to eMBB" | `force_slice(ip, slice_name)` | `force_slice` | `iptables -t mangle ... -d IP -j MARK --set-mark 10`, plus a json-2 override the allocator holds for about 20 s |
| "Block 10.42.0.99" | `block_malicious_ip(ip)` | `block_ip` | `iptables -I INPUT/FORWARD -s IP -j DROP` |
| "Mac block 10.42.0.16" | `block_device(device)` | `block_device` | MAC lookup, then `iptables -I INPUT/FORWARD -m mac --mac-source MAC -j DROP` |
| "Cap 10.42.0.67 to 5 Mbps" | `set_bandwidth_cap(ip, mbps)` | `cap_bandwidth` | `tc filter add ... parent ffff:fff3 ... match ip dst IP/32 police rate 5mbit` |
| "Remove the cap on 10.42.0.67" | `remove_bandwidth_cap(ip)` | `uncap_bandwidth` | `tc filter del ...` for that device's priority |

```mermaid
sequenceDiagram
    participant Op as Operator
    participant UI as React dashboard
    participant AG as agent.py with Ollama
    participant API as api_server.py
    participant Pi as Pi kernel
    Op->>UI: "Cap 10.42.0.67 to 5 Mbps"
    UI->>AG: POST /agent/chat
    AG->>AG: pick tool, validate arguments, check routing guard
    AG->>API: POST /api/action/cap_bandwidth
    API->>Pi: SSH: tc filter add ... police rate 5mbit
    Pi-->>API: exit code 0
    API-->>AG: success, rules registry updated
    AG-->>UI: reply + reasoning + action trace
```

### Explainability and audit

- **Viewable reasoning.** The model's reasoning is separated from its answer (the Ollama `thinking` field or inline `<think>` blocks) and shown in the dashboard's **🧠 Thinking** dropdown. It is not fed back into the conversation history.
- **Action trace.** Every tool call is recorded with its arguments, for example `set_bandwidth_cap(ip=10.42.0.67, mbps=5)`, including any `[switched from ...]` correction.
- **Daily CSV audit log** in `pc_agent_codes/logs/` (not committed), one file per day, appended to and never overwritten:

  `date, time, user_command, ollama_action, ollama_response, action_result, status`

  `status` is `ok`, `tool_error` or `error`. If the CSV is open in Excel, rows are held in memory and written on the next message.

### Safeguards

- IPv4 and MAC validation on both the agent and API sides, with no shell injection through SSH.
- The Pi's own address and MACs, the computer running the API, and anything listed in `PROTECTED_MACS` cannot be blocked. Broadcast, multicast and all-zero MACs are rejected.
- Idempotent rules: repeated blocks do not stack, and re-capping replaces the old cap (one filter priority per IP).
- Destructive tools are described as "only if the user explicitly asks", and the code-level guard corrects wrong tool choices.
- Forced slices expire, so the allocator resumes control.

### Screenshots

<table>
<tr>
<td width="50%"><img src="v2.0_tc_layer_implementation/docs/images/agent_is_thinking.png" alt="Agent thinking while handling a bandwidth cap request"><br><sub><b>Intent received.</b> The agent is working on "Cap 10.42.0.67 to 5 Mbps".</sub></td>
<td width="50%"><img src="v2.0_tc_layer_implementation/docs/images/bandwidth_cap.png" alt="Device with a CAPPED status tag"><br><sub><b>Bandwidth cap applied.</b> The device shows a CAPPED tag.</sub></td>
</tr>
<tr>
<td><img src="v2.0_tc_layer_implementation/docs/images/force_slice.png" alt="Device forced into a slice with a countdown tag"><br><sub><b>Forced slice.</b> A FORCED tag counts down until the allocator resumes control.</sub></td>
<td><img src="v2.0_tc_layer_implementation/docs/images/block_ip.png" alt="Device blocked by IP address"><br><sub><b>Block by IP.</b> The row turns red and the threat banner appears.</sub></td>
</tr>
<tr>
<td colspan="2"><img src="v2.0_tc_layer_implementation/docs/images/block_device_by_mac.png" alt="Device blocked by MAC address with an ACCESS DENIED stamp"><br><sub><b>Block by MAC.</b> "Mac block 10.42.0.16": the agent resolves the device's MAC, drops its traffic at the Pi, and the row shows MAC BLOCKED with an ACCESS DENIED stamp.</sub></td>
</tr>
</table>

### Raspberry Pi services running

| Allocator | Classifier | WebSocket server |
|---|---|---|
| <img src="v2.0_tc_layer_implementation/docs/images/pi_1.png" alt="Allocator log showing per-slice rates every 2 seconds"> | <img src="v2.0_tc_layer_implementation/docs/images/pi_2.png" alt="Classifier log tracking local devices"> | <img src="v2.0_tc_layer_implementation/docs/images/pi_3.png" alt="WebSocket server pushing updates"> |
| Slice rates retuned each round | Devices tracked and dropped after 8 s | State pushed to the dashboard |

---

## 📊 Results: v2.0 on the Raspberry Pi testbed

The full write-up is in [`results/Test_Results.pdf`](v2.0_tc_layer_implementation/results/Test_Results.pdf); raw data is in [`results/`](v2.0_tc_layer_implementation/results/).

| Measure | Result | Notes |
|---|---|---|
| Classifier accuracy, held-out test set | **98.9%** (177 flows) | 2 errors, both eMBB ↔ uRLLC |
| Classifier accuracy, real captured flows | **97.18%**, macro F1 0.98 | 4 eMBB flows labelled uRLLC, 1 uRLLC labelled eMBB |
| Inference on the Pi | **0.0382 ms** per flow, 6.76 ms for 177 flows | Model RAM 2.18 MB |
| Allocator on the Pi | **11.65 MB** RAM, **123.9 ms** average loop | Targets change within 1 to 2 cycles |
| Throughput and loss on `wlan0` | Saturates at about **57 Mbps**, **0%** packet loss | One lab setup, few clients |
| End-to-end demo | Client moved from mMTC to eMBB by the agent: its speed test rose from about 1.5 to above 10 Mbps | |

### 1. Classifier (XGBoost)

Trained on flows extracted from captured traffic, grouped by application as a proxy for slice type: **eMBB** from YouTube 720p, Facebook, Instagram Reels, TikTok and other video; **uRLLC** from Zoom audio-only calls; **mMTC** from ESP device traffic. Split 80 / 10 / 10 (stratified), 200 trees, depth 5, balanced class weights (mMTC weight about 15.7).

<table>
<tr>
<td width="50%"><img src="v2.0_tc_layer_implementation/results/report_confusion_matrix.png" alt="Confusion matrix on real data, accuracy 97.18 percent"><br><sub>Confusion matrix on the real-capture validation set (97.18%)</sub></td>
<td width="50%"><img src="v2.0_tc_layer_implementation/results/report_feature_importance.png" alt="XGBoost feature importance"><br><sub>Feature importance: <code>pkt_size_min</code> dominates (about 0.51)</sub></td>
</tr>
</table>

`pkt_size_min` makes physical sense: voice-style uRLLC traffic uses small packets, streaming uses large ones. The errors lie between eMBB and uRLLC, whose behaviour overlaps most in interactive video. Throughput alone does not separate the classes:

<img src="v2.0_tc_layer_implementation/results/report_throughput_distribution.png" alt="Throughput distribution by slice on validation data" width="480">

The training-time figures (validation confusion matrix, test confusion matrix, per-class recall) are in [v1.0's `Figures/`](#training-figures).

### 2. Inference cost on the Pi

<img src="v2.0_tc_layer_implementation/results/performance_latency_chart.png" alt="XGBoost processing time per 50-flow batch on the Raspberry Pi" width="640">

A 50-flow batch takes roughly 3 to 8 ms, far below the 2 s classification window. Data: [`pi_performance_metrics.csv`](v2.0_tc_layer_implementation/results/pi_performance_metrics.csv).

### 3. Allocator

<img src="v2.0_tc_layer_implementation/results/allocation_accuracy_chart.png" alt="Target versus actual bandwidth allocation on the Raspberry Pi" width="760">

In the 40-second test the allocator reacted to a demand change at about 9 to 13 s: the eMBB target rose from about 5 to 12.5 Mbps while the mMTC target fell from about 5 to 1.25 Mbps, in line with the 10% floor on a 15 Mbps pool. Measured eMBB traffic stayed between about 0.5 and 1.2 Mbps. The offered load was not recorded, so the most likely reading is that the target acts as a ceiling the clients never reached. A saturating per-slice test is still needed. Data: [`allocator_performance_test.csv`](v2.0_tc_layer_implementation/results/allocator_performance_test.csv).

### 4. Throughput and packet loss on `wlan0`

<table>
<tr>
<td width="50%"><img src="v2.0_tc_layer_implementation/results/throughput_over_time.png" alt="Actual throughput over time with stepped load"><br><sub>Stepped offered load (about 10 to 100 Mbps) saturates near 57 Mbps</sub></td>
<td width="50%"><img src="v2.0_tc_layer_implementation/results/packet_loss_vs_throughput.png" alt="Packet loss versus throughput, zero loss at every level"><br><sub>0% packet loss at every load level, including the ceiling</sub></td>
</tr>
</table>

Data: [`throughput_packetloss_results.csv`](v2.0_tc_layer_implementation/results/throughput_packetloss_results.csv). Test scripts that generate the load and the charts are in [`raspberry_pi_codes/test/`](v2.0_tc_layer_implementation/raspberry_pi_codes/test/) (`traffic_gen.py`, `throughput_data_sender.py`, `ml_model_evaluator.py`, `plot_*.py`).

> ⚠️ **Read these results carefully.**
> - The mMTC class has only **4** test flows, so its 100% recall is statistically weak.
> - The held-out test set and the real-capture validation set have **identical class counts** (94 / 79 / 4) and may overlap in origin, so treat accuracy as an upper bound; an independent capture would give a more conservative number.
> - Slice labels are application-based proxies (video, Zoom audio, ESP), and the results come from one lab setup with a small number of clients.
> - Enforcement under a saturating per-slice load has not been verified yet.
> - The 57 Mbps ceiling is a Pi limit, but whether it comes from the Wi-Fi chip or the CPU (sniffing and shaping run together) has not been isolated.

---

## 🛠️ Getting started with v2.0

The complete walkthrough (Windows ICS, Pi OS and hotspot, SSH keys, Ollama, dashboard, troubleshooting) is in **[`docs/setup/setup.md`](v2.0_tc_layer_implementation/docs/setup/setup.md)**. The short version:

**Prerequisites**

- Raspberry Pi 4B (Debian 13) with `iproute2` and `iptables` installed, a Wi-Fi hotspot on `wlan0`, and IPv4 forwarding on
- Windows laptop sharing its internet to the Pi over Ethernet (ICS, `192.168.137.1`)
- Python 3.11 and Node.js 20+ on the laptop; passwordless SSH from the laptop to the Pi
- [Ollama](https://ollama.com) with a tool-calling model (`ollama pull lfm2.5`)

**1. Clone**

```bash
git clone https://github.com/A-Deshan148/KAIROS.git
cd KAIROS/v2.0_tc_layer_implementation
```

**2. Raspberry Pi** (copy `raspberry_pi_codes/` and `models/` to `/home/projectpi/`)

```bash
sudo pip3 install -r requirements.txt speedtest-cli --break-system-packages
# create the state files once, so the first forced slice is not ignored
echo '{"active_flows": []}' > /home/projectpi/network_state.json
echo '{"active_flows": []}' > /home/projectpi/ollama.json

sudo python3 classifier/live_classifier.py     # terminal 1
sudo python3 allocator/allocator.py            # terminal 2
python3 server/ws_server.py                    # terminal 3 (port 8765)
```

**3. Laptop backend** (from `pc_agent_codes/`)

```bash
pip install -r ../requirements.txt
uvicorn api_server:app --port 8000
uvicorn chat_server:app --port 8001
```

**4. Dashboard** (from `dashboard/`)

```bash
npm install
npm run dev          # open http://localhost:5173
```

Reset the Pi's shaping and marks at any time:

```bash
sudo tc qdisc del dev wlan0 root
sudo iptables -t mangle -F
```

<details>
<summary><b>Configuration</b></summary>

| Setting | Where | Default |
|---|---|---|
| Pi address and user | `PI_IP`, `PI_USER` in `pc_agent_codes/api_server.py` | `192.168.137.175`, `projectpi` |
| WebSocket address | `WS_URI` in `dashboard/src/hooks.js` and `pc_agent_codes/ui.py` | `ws://192.168.137.175:8765` |
| Pi state files | `UI_STATE_FILE`, `SRC_STATE_FILE`, `DST_STATE_FILE` in `api_server.py` | `/home/projectpi/...` |
| Hotspot interface | `TC_INTERFACE` in `api_server.py`; `INTERFACE` in the Pi scripts | `wlan0` |
| Forced-slice display time | `FORCE_SLICE_SECONDS` in `api_server.py` | 20 s |
| Ollama model | env `OLLAMA_MODEL` | `lfm2.5:latest` |
| Context size and GPU layers | env `OLLAMA_NUM_CTX`, `OLLAMA_NUM_GPU` | `4096`, `12` (set `0` for CPU only) |
| Agent to API URL | env `NETWORK_API_URL` | `http://localhost:8000` |
| Audit log folder | env `OLLAMA_LOG_DIR` | `pc_agent_codes/logs/` |
| Never-block MACs | env `PROTECTED_MACS` (comma separated) | empty |

Never commit the hotspot password, SSH keys or `.env` files.

</details>

**Shared state files** (all written atomically with a temp file and `os.replace`):

| File | Writer | Reader | Meaning |
|---|---|---|---|
| `network_state.json` (json-1) | `live_classifier.py` | `allocator.py`, `api_server.py` | Classifier output: `{active_flows: [{ip, slice}]}` |
| `ollama.json` (json-2) | `api_server.py` | `allocator.py` | Agent override; a change starts a 10-round override |
| `network_state_ui.json` (json-3) | `allocator.py` | `ws_server.py`, `api_server.py` | Live rates plus the flows actually applied |
| `rules_state.json` | `api_server.py` | dashboard via `/api/rules` | Blocks, caps and forced slices per IP |

---

## 🧪 KAIROS v1.0: the simulation stage

v1.0 proved the **classify-then-allocate** loop on a single laptop before any hardware was involved. It is built on top of **[Py5cheSim](https://github.com/ClaudinaRattaro/Py5cheSim)**, an open-source Python/SimPy simulator for 3GPP 5G network slicing, which supplies the cell, UE, slice and scheduler abstractions.

### What v1.0 does

```mermaid
flowchart LR
    SN["live_classifier.py<br/>Scapy + XGBoost"] -->|"predictions"| DB[("shared/live_bus.db<br/>SQLite shared bus")]
    DB --> AL["simulation.py<br/>PRB allocator"]
    AL -->|"allocation"| DB
    DB --> DASH["unified_dashboard.py<br/>Streamlit"]
```

| Stage | File | Detail |
|---|---|---|
| Feature extraction | `extract_features.py` | Reads `.pcapng` captures, groups packets by 5-tuple, computes the 14 statistical features |
| Dataset | `prepare_dataset.py` | Merges per-slice CSVs and splits 80 / 10 / 10 (stratified) |
| Training | `train_classifier.py`, `test_model.py` | XGBoost classifier, label encoder and feature list saved under `models/` |
| Live classification | `live_classifier.py` | 2 s windows on the laptop's interface; writes predictions to the shared bus |
| Allocation | `simulation.py` | Counts predicted slices, applies a 10% minimum weight and converts shares to **PRBs** (160 PRBs for a 30 MHz carrier at 15 kHz spacing), updating every 0.5 s |
| Shared bus | `shared_bus.py` | SQLite table of sections (`classifier`, `allocator`), chosen to avoid Windows file-lock problems |
| Dashboard | `unified_dashboard.py`, `dashboard.py` | Streamlit views of predictions and PRB shares |
| Simulator core | `Cell.py`, `UE.py`, `Slice.py`, `IntraSliceSch.py`, `InterSliceSch.py`, `Scheds_*.py`, `lib/`, `simulation_profiles/` | Py5cheSim modules, including DQN-based inter-slice schedulers (`apex.py`, `vanilla.py`) |

> v1.0 **computed and visualised** PRB shares; it did not shape real traffic, and the throughput shown in its dashboard was a visual placeholder. Enforcement on real traffic is what v2.0 adds.

### Running v1.0

From `v1.0_simulation/`, in three terminals (see [`running.txt`](v1.0_simulation/running.txt)):

```bash
streamlit run unified_dashboard.py     # conda env py5chesim
python live_classifier.py              # conda env ml_env, run as Administrator
python simulation.py                   # conda env py5chesim
```

v1.0 pins older libraries (TensorFlow 2.11 on Python 3.8, see [`requirements.txt`](v1.0_simulation/requirements.txt)), so use a separate Conda environment from v2.0.

### Training figures

<table>
<tr>
<td width="50%"><img src="v1.0_simulation/Figures/test_confusion_matrix.png" alt="Held-out test confusion matrix"><br><sub>Held-out test confusion matrix (98.9%)</sub></td>
<td width="50%"><img src="v1.0_simulation/Figures/test_per_class_accuracy.png" alt="Per-class recall on the test set"><br><sub>Per-class recall on the test set</sub></td>
</tr>
<tr>
<td><img src="v1.0_simulation/Figures/confusion_matrix.png" alt="Validation confusion matrix"><br><sub>Validation confusion matrix</sub></td>
<td><img src="v1.0_simulation/Figures/feature_importance.png" alt="Feature importance from training"><br><sub>Feature importance from training</sub></td>
</tr>
</table>

The same trained model files (`feature_cols.pkl`, `label_encoder.pkl`, `slice_classifier_xgb.pkl`) are used by v2.0, so the classifier carried over unchanged from simulation to hardware.

---

## 📁 Repository structure

```
KAIROS/
├── README.md                          this file
├── LICENSE                            MIT (v1.0_simulation/ keeps its own GPL-3.0 licence)
├── .gitignore
│
├── v1.0_simulation/                   Stage 1: laptop simulation (built on Py5cheSim)
│   ├── extract_features.py            pcap → 14 flow features
│   ├── prepare_dataset.py             merge + 80/10/10 split
│   ├── train_classifier.py            XGBoost training and figures
│   ├── test_model.py                  held-out test figures
│   ├── live_classifier.py             live Scapy + XGBoost on the laptop
│   ├── simulation.py                  live PRB allocator (160 PRBs)
│   ├── shared_bus.py                  SQLite shared bus
│   ├── unified_dashboard.py           Streamlit dashboard
│   ├── Cell.py, UE.py, Slice.py …     Py5cheSim core, schedulers, lib/, simulation_profiles/
│   ├── models/                        trained classifier
│   ├── Figures/                       training and test figures
│   └── requirements.txt, running.txt
│
└── v2.0_tc_layer_implementation/      Stage 2: Raspberry Pi + tc enforcement  ⭐
    ├── pc_agent_codes/                laptop control plane
    │   ├── agent.py                   Ollama agent: 8 tools, guard, reasoning, audit log
    │   ├── api_server.py              FastAPI :8000, SSH actions, rules registry
    │   ├── chat_server.py             FastAPI bridge :8001
    │   └── ui.py                      legacy Streamlit UI
    ├── raspberry_pi_codes/            data plane
    │   ├── classifier/live_classifier.py
    │   ├── allocator/allocator.py
    │   ├── server/ws_server.py
    │   ├── shared jsons/ollama.json
    │   ├── test/                      load generators, evaluators, plotting scripts
    │   └── requirements.txt
    ├── dashboard/                     React + Vite live dashboard
    ├── models/                        trained XGBoost classifier
    ├── results/                       charts, CSVs and Test_Results.pdf
    ├── docs/
    │   ├── architecture/              interactive architecture map (HTML)
    │   ├── images/                    screenshots and Pi terminal captures
    │   └── setup/setup.md             full setup guide
    └── requirements.txt               laptop Python packages
```

---

## 🚧 Known limitations

- Only 4 mMTC flows in the evaluation set; the accuracy figures are an upper bound (see the notes under [Results](#-results-v20-on-the-raspberry-pi-testbed)).
- Throughput tops out at about 57 Mbps, and the classifier and shaper compete for the Pi's CPU under heavy load.
- The decision loop is 2 seconds, so "near-real-time" here means seconds, not milliseconds.
- Slicing is emulated with `tc` on one Wi-Fi hop. There is no real RAN, core network or radio scheduling.
- The agent reacts to operator requests; it does not decide on its own yet.
- The allocator flushes the whole `mangle` table every round, so a forced slice is held by the json-2 override (about 20 s) rather than persisting. Forcing only affects devices currently present in the classifier's flow list.
- If a device has several flows of different types in one window, only the last one processed labels it.
- MAC blocking can be bypassed by MAC spoofing, and phones with private Wi-Fi addresses may change their MAC.
- The Pi address and file paths are constants in the code; they must be edited for a different setup.
- The API has no authentication, so keep ports 8000 and 8001 on `localhost`.
- The LLM runs on a 6 GB laptop GPU, so replies are slow.
- `raspberry_pi_codes/requirements.txt` does not yet list `speedtest-cli`, which `allocator.py` imports; install it separately.

## 🗺️ Roadmap

- [x] v1.0: classify, then allocate (SQLite bus, PRB allocator, Streamlit)
- [x] v2.0: slicing on the Pi with `tc` HTB and `iptables`
- [x] Tool-calling agent, React dashboard, IP and MAC blocking
- [x] Daily CSV audit log and viewable agent reasoning
- [ ] Autonomous agent: act on signals such as `tc` overlimits, rising uRLLC latency or flood detection
- [ ] Larger, more balanced dataset (especially mMTC) and an independent test capture
- [ ] Per-slice `iperf` tests with latency and jitter under saturating load
- [ ] API authentication and confirmation prompts for destructive actions
- [ ] Pi services as `systemd` units behind one start script

---

## 👥 Team

| Name | Role |
|---|---|
| W P H G Dharmapala | *add role* |
| B G A D Priyanga | *add role* |
| H P A Silva | *add role* |

## 🙏 Acknowledgements

- **[Py5cheSim](https://github.com/ClaudinaRattaro/Py5cheSim)** by Gabriela Pereyra and Lucas Inglés, supervised by Claudina Rattaro and Pablo Belzarena (Facultad de Ingeniería, UdelaR), forms the base of v1.0.
- [Ollama](https://ollama.com), [XGBoost](https://xgboost.ai), [Scapy](https://scapy.net), [FastAPI](https://fastapi.tiangolo.com), [React](https://react.dev) and [Vite](https://vitejs.dev).

## 📄 License

The repository is released under the **MIT License** (see [`LICENSE`](LICENSE)). `v1.0_simulation/` is derived from Py5cheSim and keeps its own **GPL-3.0** licence ([`v1.0_simulation/LICENSE`](v1.0_simulation/LICENSE)).

## 📎 Cite this project

```bibtex
@misc{kairos2026,
  title  = {KAIROS: Kernel-Level AI Intent Resource Orchestration System},
  author = {Dharmapala, W P H G and Priyanga, B G A D and Silva, H P A},
  year   = {2026},
  url    = {https://github.com/A-Deshan148/KAIROS}
}
```
