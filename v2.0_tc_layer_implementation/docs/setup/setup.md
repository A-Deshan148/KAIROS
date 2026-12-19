# KAIROS setup guide

**KAIROS: Kernel-Level AI Intent Resource Orchestration System.** This guide takes a new user from `git clone` to a working system: a Raspberry Pi 4B that classifies and shapes Wi-Fi traffic, and a Windows laptop that runs the Ollama agent, the API and the dashboard.

## What you are building

```
 Phone / client ──Wi-Fi──► Raspberry Pi 4B (wlan0 hotspot 10.42.0.1)
                              │  live_classifier.py  → network_state.json
                              │  allocator.py        → tc HTB + iptables marks
                              │  ws_server.py :8765  → live state push
                              │
                          Ethernet (192.168.137.x)
                              │
 Windows 11 laptop (ICS 192.168.137.1) ── internet
    api_server.py :8000  ── SSH ──► Pi (iptables / tc)
    chat_server.py :8001 ── agent.py ── Ollama (local LLM)
    React dashboard :5173
```

| Part | Section | Original file |
|---|---|
| 1 | Get the code | 
| 2 | Windows Internet Connection Sharing | 
| 3 | Raspberry Pi setup |
| 4 | Passwordless SSH |
| 5 | Deploy the Pi software | 
| 6 | Ollama | 
| 7 | Laptop services and dashboard | 
| 8 | Run order and verification | 
| 9 | Git guide | 
| 10 | Troubleshooting and reset | 

## Prerequisites

Hardware:
- Raspberry Pi 4B (4 GB), microSD card, power supply, Ethernet cable
- Windows 11 laptop with an Ethernet port (use an adapter if needed). A GPU is recommended for Ollama; the project was tuned for an RTX 3050 with 6 GB VRAM.
- A phone or second laptop to act as a Wi-Fi client

Software on the laptop: [Git](https://git-scm.com), [Miniconda](https://docs.conda.io/en/latest/miniconda.html) (Python 3.11), [Node.js](https://nodejs.org) 18 or newer, and the Windows OpenSSH client (installed by default on Windows 11).

Values used throughout this guide. Change them if yours differ, and see Part 7 for the files to edit.

| Item | Value |
|---|---|
| Pi username | `projectpi` |
| Pi address on the Ethernet link | `192.168.137.175` (assigned by Windows ICS, yours may differ) |
| Hotspot SSID | `rpicorenw` |
| Hotspot subnet | `10.42.0.0/24`, Pi at `10.42.0.1` |

## 1. Get the code

On the laptop:

``clone the git code
```

You should see the laptop files (`agent.py`, `api_server.py`, `chat_server.py`, `ui.py`, `dashboard/`) and the Pi files (`live_classifier.py`, `allocator.py`, `ws_server.py`, plus the trained model files if the repo includes them). `mark_traffic (TESTING ONLY).py` is a manual test script and is not needed for normal use.

## 2. Windows Internet Connection Sharing (`windows-ics.md`)

The Pi has one Wi-Fi chip, and it serves the hotspot. Its internet therefore comes over Ethernet through the laptop, using ICS.

1. Plug the Ethernet cable from the laptop to the Pi. The Ethernet adapter must be connected, or it will not appear in the sharing list.
2. Press `Win + R`, run `ncpa.cpl`.
3. Right-click the adapter that has internet access (normally your Wi-Fi) and choose **Properties → Sharing**.
4. Tick **Allow other network users to connect through this computer's Internet connection**.
5. In **Home networking connection**, choose the **physical Ethernet adapter**. Do not pick `vEthernet`, VirtualBox, VPN or WSL adapters. Picking the wrong one is the most common failure, and the Pi then receives no IP address.
6. Click OK, then verify in PowerShell:

```powershell
ipconfig
```

The Ethernet adapter should now show **192.168.137.1**. The Pi will receive an address in `192.168.137.x`.

If sharing is greyed out or fails, make sure the services *Internet Connection Sharing (ICS)* and *Windows Defender Firewall* are running. ICS can reset after a reboot or a network change, so untick and re-tick sharing if the Pi loses internet later.

## 3. Raspberry Pi setup (`raspberry-pi-setup.md`)

Order matters here. Get **Ethernet and SSH working first**, and only then touch Wi-Fi. If you switch Wi-Fi off while managing the Pi over that same Wi-Fi, you lock yourself out and have to reflash the card.

### 3.1 Install the OS

1. Open **Raspberry Pi Imager** and choose **Raspberry Pi OS (64-bit)** (Debian 13 Trixie).
2. In the OS settings, set hostname (for example `kairos-pi`), username `projectpi` and a password, and **enable SSH**. Do **not** configure Wi-Fi.
3. Flash the card, insert it in the Pi and power on with the Ethernet cable connected to the laptop.

### 3.2 Find the Pi and connect

Wait about a minute, then from the laptop:

```powershell
arp -a | findstr 192.168.137
ssh projectpi@192.168.137.175
```

ICS also resolves host names, so `ssh projectpi@kairos-pi.mshome.net` works if the IP is unknown. Accept the host key when asked. Once connected:

```bash
ip -4 addr show eth0        # confirm the 192.168.137.x address
ping -c 3 8.8.8.8           # confirm internet through the laptop
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y python3-pip iptables iproute2 network-manager
```

Debian 13 uses nftables by default, so `iptables` must be installed explicitly. The project's commands depend on it.

### 3.3 Create the Wi-Fi hotspot with nmcli

Set your Wi-Fi country first (`<CC>` is your two-letter country code), then create the access point:

```bash
sudo rfkill unblock wifi
sudo raspi-config nonint do_wifi_country <CC>

sudo nmcli connection add type wifi ifname wlan0 con-name kairos-hotspot autoconnect yes ssid rpicorenw
sudo nmcli connection modify kairos-hotspot \
  802-11-wireless.mode ap 802-11-wireless.band bg \
  ipv4.method shared ipv4.addresses 10.42.0.1/24 \
  wifi-sec.key-mgmt wpa-psk wifi-sec.psk "CHOOSE_A_PASSWORD_8+_CHARS"
sudo nmcli connection up kairos-hotspot
```

`ipv4.method shared` makes NetworkManager run DHCP for clients on `10.42.0.0/24` and NAT their traffic out of `eth0`.

### 3.4 Enable IPv4 forwarding

```bash
echo "net.ipv4.ip_forward=1" | sudo tee /etc/sysctl.d/99-kairos.conf
sudo sysctl --system
sysctl net.ipv4.ip_forward     # must print 1
```

Connect a phone to `rpicorenw`. It should get a `10.42.0.x` address and reach the internet. Do not continue until it does.

## 4. Passwordless SSH from the laptop (`ssh-keys.md`)

`api_server.py` runs every action with `ssh -o BatchMode=yes`, which cannot answer password or passphrase prompts. Key login must work first.

On the laptop (PowerShell):

```powershell
ssh-keygen -t ed25519 -f $env:USERPROFILE\.ssh\id_ed25519
```

Press Enter for an empty passphrase, or load the key into `ssh-agent` if you set one. Then install the public key on the Pi (Windows has no `ssh-copy-id`):

```powershell
type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh projectpi@192.168.137.175 "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
```

Test it. This must print `ok` with no prompts:

```powershell
ssh -o BatchMode=yes projectpi@192.168.137.175 "echo ok"
```

The API also needs sudo without a password on the Pi (`sudo -n`). Raspberry Pi OS usually grants this to the first user already. Check:

```powershell
ssh projectpi@192.168.137.175 "sudo -n true && echo sudo-ok"
```

If it fails, allow only the two commands the project uses:

```bash
command -v iptables tc          # confirm paths, usually /usr/sbin
echo 'projectpi ALL=(root) NOPASSWD: /usr/sbin/iptables, /usr/sbin/tc' | sudo tee /etc/sudoers.d/kairos
sudo chmod 440 /etc/sudoers.d/kairos && sudo visudo -c
```

## 5. Deploy the Pi software

Do this on the Pi (over SSH). The scripts use absolute paths under `/home/projectpi/`.

### 5.1 Install Python packages

The scripts that sniff packets and run `tc` need root, so install system-wide (this is the `--break-system-packages` step from the original notes):

```bash
sudo pip3 install scapy xgboost scikit-learn joblib numpy websockets speedtest-cli --break-system-packages
```

Installing only for your user causes `ModuleNotFoundError` when the script later runs under `sudo`. The `scikit-learn` and `xgboost` versions should match the versions used to train the model, or the `.pkl` files may fail to load or warn.

### 5.2 Copy the project files

Either clone the repository on the Pi (it has internet through ICS):

```bash
git clone https://github.com/<your-username>/<repo-name>.git ~/kairos
```

or copy from the laptop:

```powershell
scp live_classifier.py allocator.py ws_server.py projectpi@192.168.137.175:/home/projectpi/
```

### 5.3 Model files

The classifier loads two files from fixed paths:

```bash
mkdir -p /home/projectpi/models
# place both files here:
#   /home/projectpi/models/slice_classifier_xgb.pkl
#   /home/projectpi/models/label_encoder.pkl
```

If the repository does not contain them, train them yourself: 14 flow features, XGBoost with 200 trees and max depth 5, balanced class weights, saved with `joblib`.

### 5.4 Create the initial state files

Do not skip this step. The allocator ignores the first version of `ollama.json` it sees, so if the file does not exist at startup, your first forced slice is silently ignored.

```bash
echo '{"active_flows": []}' > /home/projectpi/network_state.json
echo '{"active_flows": []}' > /home/projectpi/ollama.json
echo '{"live_rates": {}, "active_flows": []}' > /home/projectpi/network_state_ui.json
```

## 6. Ollama (`ollama-setup.md`)

On the laptop:

1. Install Ollama from [ollama.com](https://ollama.com/download), or `winget install Ollama.Ollama`. It runs in the background on `localhost:11434`.
2. Pull the model the code expects by default:

```powershell
ollama pull lfm2.5:latest
ollama run lfm2.5:latest "hello"
```

3. To use another model, set the variable before starting the services. Pick one that supports tool calling.

```powershell
$env:OLLAMA_MODEL = "your-model:tag"
```

GPU memory settings (defaults tuned for 6 GB VRAM). Lower `OLLAMA_NUM_GPU`, or set it to `0` for CPU only, if you see out-of-memory errors:

```powershell
$env:OLLAMA_NUM_CTX = "4096"
$env:OLLAMA_NUM_GPU = "12"
```

`agent.py` also retries on CPU automatically if the GPU load fails.

## 7. Laptop services and dashboard

### 7.1 Python environment

From the repository folder:

```powershell
conda create -n agent_ui python=3.11 -y
conda activate agent_ui
pip install fastapi uvicorn pydantic requests ollama streamlit plotly pandas websockets
```

### 7.2 Set your Pi address

The Pi address is hard-coded in three places. Update all three if your Pi is not `192.168.137.175`:

| File | Setting |
|---|---|
| `api_server.py` | `PI_IP` (and `PI_USER` if you changed the username) |
| `ui.py` | `WS_URI` (only for the Streamlit dashboard) |
| `dashboard/src/hooks.js` | `WS_URI` |

### 7.3 React dashboard

```powershell
cd dashboard
npm install
```

The dashboard calls relative URLs (`/api/rules` and `/agent/chat`), so the Vite dev server must forward them to the two Python services. Make sure `dashboard/vite.config.js` contains a proxy like this (add it if it is missing):

```js
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
      '/agent': 'http://localhost:8001',
    },
  },
})
```

## 8. Run order and verification

Start things in this order. Use a separate terminal for each, or `tmux` on the Pi.

### 8.1 On the Pi

The hotspot must be up first, because the allocator builds its `tc` classes on `wlan0`.

```bash
sudo python3 live_classifier.py     # terminal 1: sniffs wlan0, writes network_state.json
sudo python3 allocator.py           # terminal 2: runs a speed test (about 10 s), then loops every 2 s
python3 ws_server.py                # terminal 3: WebSocket on :8765
```

### 8.2 On the laptop (each in the `agent_ui` environment, from the repo folder)

```powershell
uvicorn api_server:app --port 8000          # control API
uvicorn chat_server:app --port 8001         # chat bridge to the agent
cd dashboard; npm run dev                   # dashboard on http://localhost:5173
```

The older Streamlit dashboard still works if you prefer it: `streamlit run ui.py`.

### 8.3 Verify end to end

1. `curl http://localhost:8000/api/state` returns JSON with `live_rates` and `active_flows`.
2. On the Pi, `sudo tc -s class show dev wlan0` lists classes `1:10`, `1:20` and `1:30`.
3. Join the hotspot with a phone and stream a video. Open http://localhost:5173. The top badge should read **PI LINK ONLINE**, and the phone's `10.42.0.x` address should appear in the device table with a slice.
4. In the chat panel try: `show the network state`, then `move 10.42.0.x to eMBB`. The Status column should show **FORCED** with a countdown, and the speed on the phone should rise.
5. Try `block 10.42.0.x`. The row turns red with BLOCKED. Then `unblock 10.42.0.x`.
6. Try `limit 10.42.0.x to 5 Mbps`, then remove the cap.

## 9. Git guide (`git-guide.md`)

### 9.1 Everyday workflow

```bash
git clone https://github.com/<your-username>/<repo-name>.git kairos
cd kairos
git checkout -b feature/short-description      # never work directly on main
# edit files
git status
git add <files>                                # stage specific files, avoid "git add ."
git commit -m "api: block devices by MAC"
git push -u origin feature/short-description   # then open a pull request on GitHub
```

Update an existing checkout (laptop or Pi) and redeploy:

```bash
git checkout main && git pull
# restart the affected services (Pi scripts do not auto-reload)
```

### 9.2 Commit messages

Use a short prefix that names the component: `classifier:`, `allocator:`, `api:`, `agent:`, `dashboard:`, `docs:`. Write the message in the imperative, for example `allocator: keep 10% floor per slice`.

### 9.3 What must not be committed

Create a `.gitignore` at the repo root:

```gitignore
__pycache__/
*.pyc
.env
node_modules/
dashboard/dist/
logs/
rules_state.json
*.pcapng
*.tmp
```

- Never commit SSH private keys, the hotspot password or any API keys. If one is committed by mistake, rotate it, because deleting the commit does not remove it from history.
- Model files (`*.pkl`) can be large. Use Git LFS or attach them to a GitHub Release instead of committing them repeatedly.
- `rules_state.json` is runtime state created by the API, so it should not be tracked.

### 9.4 Keeping your local settings

`PI_IP` and `WS_URI` are plain constants, so each user edits them locally. Avoid committing your personal values. Use `git update-index --skip-worktree api_server.py` for a local-only tweak, or move these values into environment variables in a later change.

## 10. Troubleshooting and reset

| Symptom | Likely cause and fix |
|---|---|
| Pi gets no IP on Ethernet | ICS bound to the wrong adapter. Redo Part 2 and choose the physical Ethernet adapter. |
| `iptables: command not found` | Install the package: `sudo apt install iptables`. Debian 13 defaults to nftables. |
| `ModuleNotFoundError` under `sudo` | Packages were installed for the user only. Re-run the `sudo pip3 install ... --break-system-packages` command in 5.1. |
| API returns 500 with `a password is required` | Passwordless sudo is missing. Use the sudoers rule in Part 4. |
| API returns 504 or `Permission denied` | SSH key not set up, or host key not accepted. Run the `BatchMode` test in Part 4 manually once. |
| Dashboard shows 0 Mbps or `SEARCHING FOR PI` | `ws_server.py` not running, wrong `WS_URI`, or `network_state_ui.json` empty because the allocator has not run yet. |
| Dashboard chat shows `HTTP 500` or `404` | The Vite proxy is missing, or `chat_server.py` is not running on port 8001. |
| First forced slice does nothing | `ollama.json` did not exist when the allocator started. Create it (5.4) and restart `allocator.py`. |
| Ollama CUDA out-of-memory | Lower `OLLAMA_NUM_GPU`, or set it to `0`. |
| Phone joins the hotspot but has no internet | Forwarding is off (3.4), or ICS stopped. Check `ping 8.8.8.8` on the Pi. |

Reset the shaping and marks on the Pi without rebooting:

```bash
sudo tc qdisc del dev wlan0 root
sudo iptables -t mangle -F
```

Remove block rules created by the API with `sudo iptables -S`, then delete matching entries with `-D`, or restart the Pi. The allocator rebuilds its slice marks every 2 seconds.

## Security notes

This is a lab prototype. The API has no authentication and can block devices and change traffic rules, so keep it on `localhost` and do not expose ports 8000 or 8001 to other networks. Run the project only on a network you own.
