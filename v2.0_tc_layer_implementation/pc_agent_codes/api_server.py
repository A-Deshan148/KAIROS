import ipaddress
import json
import os
import re
import subprocess
import threading
import time
from typing import Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="5G Network API")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
PI_IP = "192.168.137.175"
PI_USER = "projectpi"
PI_TARGET = f"{PI_USER}@{PI_IP}"

UI_STATE_FILE = "/home/projectpi/network_state_ui.json"   # read by /api/state
SRC_STATE_FILE = "/home/projectpi/network_state.json"     # read when forcing a slice
DST_STATE_FILE = "/home/projectpi/ollama.json"            # written when forcing a slice (kept from your original code)
TC_INTERFACE = "wlan0"                                    # interface where the hotspot clients live

SLICE_MARKS = {"embb": "10", "urllc": "20", "mmtc": "30"}
FORCE_SLICE_SECONDS = 20                                  # how long a forced slice shows as active in the dashboard


class ActionRequest(BaseModel):
    ip: str
    slice_name: str


class IPRequest(BaseModel):
    ip: str


class BandwidthRequest(BaseModel):
    ip: str
    mbps: int


class DeviceRequest(BaseModel):
    device: str   # a MAC address (AA:BB:CC:DD:EE:FF) or an IPv4 address


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def validate_ip(value: str) -> str:
    """Return a normalised IPv4 string or raise 400. Also makes shell injection impossible."""
    try:
        return str(ipaddress.IPv4Address(value.strip()))
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid IPv4 address: {value!r}")


def normalize_mac(value: str) -> Optional[str]:
    """'AA-BB-CC-DD-EE-FF', 'aabb.ccdd.eeff', 'aabbccddeeff' -> 'aa:bb:cc:dd:ee:ff'. None if not a MAC."""
    digits = re.sub(r"[:\-.\s]", "", str(value)).lower()
    if not re.fullmatch(r"[0-9a-f]{12}", digits):
        return None
    return ":".join(digits[i:i + 2] for i in range(0, 12, 2))


def check_unicast_mac(mac: str) -> str:
    """A client device has a unicast MAC. Refuse broadcast, multicast and all-zero addresses."""
    if mac == "00:00:00:00:00:00" or int(mac[:2], 16) & 1:
        raise HTTPException(status_code=400, detail=f"{mac} is not a valid device MAC address")
    return mac


def parse_device(value: str):
    """Return (ip, mac) with exactly one of them set. Accepts an IPv4 address or a MAC address."""
    text = str(value).strip()
    try:
        return str(ipaddress.IPv4Address(text)), None   # tried first: '192.168.137.175' also looks like 12 hex digits
    except ValueError:
        pass
    mac = normalize_mac(text)
    if mac is None:
        raise HTTPException(status_code=400, detail=f"Invalid device {value!r}: expected an IPv4 or MAC address")
    return None, check_unicast_mac(mac)


# MACs that must never be blocked (comma-separated env var). Example, in PowerShell:
#   $env:PROTECTED_MACS = "aa:bb:cc:dd:ee:ff,11:22:33:44:55:66"
# The Pi's own interfaces and the computer running this API are protected automatically.
PROTECTED_MACS = {m for m in (normalize_mac(x) for x in os.getenv("PROTECTED_MACS", "").split(",")) if m}


# ---------------------------------------------------------------------------
# Applied-rules registry (what the dashboard's "Status" column shows)
# ---------------------------------------------------------------------------
# Stored per IP, e.g.:
#   {"10.42.0.16": {"blocked": true, "cap_mbps": 5, "slice": "urllc", "slice_since": 1765400000.0}}
# Saved to a file next to this script so it survives an API restart.
RULES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rules_state.json")
_rules_lock = threading.Lock()


def _load_rules() -> dict:
    try:
        with open(RULES_FILE) as fh:
            rules = json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    # Older files only had "blocked" (an IP block). Tag those so IP and MAC blocks stay independent.
    for entry in rules.values():
        if entry.get("blocked") and not entry.get("blocked_ip") and not entry.get("blocked_mac"):
            entry["blocked_ip"] = True
    return rules


def _get_rules() -> dict:
    with _rules_lock:
        return _load_rules()


def _clear_mac_block(key: str) -> None:
    """Forget a MAC block in the registry. The device still shows BLOCKED if an IP block remains."""
    still_ip_blocked = bool(_get_rules().get(key, {}).get("blocked_ip"))
    _update_rule(key, blocked_mac=None, blocked=True if still_ip_blocked else None)


def _update_rule(ip: str, **changes) -> None:
    """Set fields on an IP's rule entry. A value of None removes that field; an empty entry is dropped."""
    with _rules_lock:
        rules = _load_rules()
        entry = rules.get(ip, {})
        for key, value in changes.items():
            if value is None:
                entry.pop(key, None)
            else:
                entry[key] = value
        if entry:
            rules[ip] = entry
        else:
            rules.pop(ip, None)
        tmp = RULES_FILE + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(rules, fh)
        os.replace(tmp, RULES_FILE)


def _prune_expired_slices() -> None:
    """Drop forced-slice entries whose time is up (also cleans old entries that have no expiry)."""
    now = time.time()
    for ip, rule in list(_load_rules().items()):
        if "slice" in rule and rule.get("slice_until", 0) <= now:
            _update_rule(ip, slice=None, slice_until=None, slice_since=None)


def ssh_run(remote_cmd: str, stdin: Optional[str] = None, timeout: int = 15) -> subprocess.CompletedProcess:
    """
    Run one command on the Pi over SSH.

    - No shell=True: the laptop runs Windows, so cmd.exe would otherwise interpret
      '&&' and single quotes locally instead of on the Pi.
    - BatchMode/ConnectTimeout: fail fast instead of hanging on a password prompt.
    """
    try:
        return subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", PI_TARGET, remote_cmd],
            input=stdin,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="SSH command to the Pi timed out")
    except FileNotFoundError:
        raise HTTPException(status_code=500, detail="ssh executable not found on the laptop")


def ssh_run_checked(remote_cmd: str, stdin: Optional[str] = None) -> str:
    """Like ssh_run, but raises HTTP 500 with the real stderr if the command fails."""
    result = ssh_run(remote_cmd, stdin=stdin)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "no output").strip()
        raise HTTPException(status_code=500, detail=f"Command failed (exit {result.returncode}): {detail}")
    return result.stdout


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/api/state")
def get_state():
    result = ssh_run(f"cat {UI_STATE_FILE}")
    if result.returncode != 0:
        return {"active_flows": [], "live_rates": {}, "error": (result.stderr or "ssh failed").strip()}
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return {"active_flows": [], "live_rates": {}, "error": "State file on the Pi is not valid JSON"}


@app.get("/api/rules")
def get_rules():
    """Rules currently applied per IP (blocked / bandwidth cap / forced slice), for the dashboard."""
    _prune_expired_slices()  # must run before taking the lock (_update_rule takes it too)
    with _rules_lock:
        return _load_rules()


# Runs on the Pi (sent over stdin, so no nested quoting is needed).
_UPDATE_JSON_SCRIPT = """
import json, os, sys
ip, slice_name, src, dst = sys.argv[1:5]
with open(src) as fh:
    data = json.load(fh)
changed = 0
for flow in data.get("active_flows", []):
    if flow.get("ip") == ip:
        flow["slice"] = slice_name
        changed += 1
tmp = dst + ".tmp"
with open(tmp, "w") as fh:
    json.dump(data, fh)
os.replace(tmp, dst)
print(changed)
"""


@app.post("/api/action/force_slice")
def force_slice(action: ActionRequest):
    ip = validate_ip(action.ip)
    slice_name = action.slice_name.strip().lower()
    if slice_name not in SLICE_MARKS:
        raise HTTPException(status_code=400, detail="Invalid slice name")
    mark = SLICE_MARKS[slice_name]

    # Remove only THIS device's old slice marks (the original `iptables -t mangle -F`
    # wiped the marks of every other device too), then add the new one.
    remote = (
        f"for m in {' '.join(SLICE_MARKS.values())}; do "
        f"while sudo -n iptables -t mangle -C POSTROUTING -d {ip} -j MARK --set-mark $m 2>/dev/null; do "
        f"sudo -n iptables -t mangle -D POSTROUTING -d {ip} -j MARK --set-mark $m; "
        f"done; done; "
        f"sudo -n iptables -t mangle -A POSTROUTING -d {ip} -j MARK --set-mark {mark}"
    )
    ssh_run_checked(remote)
    _update_rule(ip, slice=slice_name, slice_until=time.time() + FORCE_SLICE_SECONDS)

    # Update the JSON state file on the Pi. A failure here shouldn't undo the iptables change.
    warning = None
    json_result = ssh_run(
        f"python3 - {ip} {slice_name} {SRC_STATE_FILE} {DST_STATE_FILE}",
        stdin=_UPDATE_JSON_SCRIPT,
    )
    if json_result.returncode != 0:
        warning = f"Slice rule applied, but updating the state file failed: {json_result.stderr.strip()}"

    response = {"status": "success", "message": f"Force-moved {ip} to {slice_name}"}
    if warning:
        response["warning"] = warning
    return response


@app.post("/api/action/block_ip")
def block_ip(request: IPRequest):
    """Blocks an IP address entirely using iptables DROP rules (INPUT and FORWARD)."""
    ip = validate_ip(request.ip)
    if ip == PI_IP:
        raise HTTPException(status_code=400, detail="Refusing to block the Raspberry Pi's own address")

    # Each rule is only added if it doesn't already exist, so repeated calls don't stack duplicates.
    # Both rules are chained on the Pi itself. The original '&&' sat outside the quotes, so the
    # second `sudo iptables` ran on the Windows laptop, failed, and caused the HTTP 500.
    remote = (
        f"(sudo -n iptables -C INPUT -s {ip} -j DROP 2>/dev/null || sudo -n iptables -I INPUT -s {ip} -j DROP) && "
        f"(sudo -n iptables -C FORWARD -s {ip} -j DROP 2>/dev/null || sudo -n iptables -I FORWARD -s {ip} -j DROP)"
    )
    ssh_run_checked(remote)
    _update_rule(ip, blocked=True, blocked_ip=True)
    return {"status": "success", "message": f"Blocked all traffic from {ip}"}

#Unblock IP address
@app.post("/api/action/unblock_ip")
def unblock_ip(request: IPRequest):
    """Removes the DROP rules added by block_ip (INPUT and FORWARD)."""
    ip = validate_ip(request.ip)

    # The first command fails loudly (with stderr) if sudo/iptables isn't usable.
    # The loops delete every matching rule, so duplicates from earlier blocks are cleaned up too.
    remote = (
        "sudo -n iptables -L -n >/dev/null && "
        f"for chain in INPUT FORWARD; do "
        f"while sudo -n iptables -C $chain -s {ip} -j DROP 2>/dev/null; do "
        f"sudo -n iptables -D $chain -s {ip} -j DROP || exit 1; "
        f"done; done"
    )
    ssh_run_checked(remote)
    still_mac_blocked = bool(_get_rules().get(ip, {}).get("blocked_mac"))
    _update_rule(ip, blocked_ip=None, blocked=True if still_mac_blocked else None)
    response = {"status": "success", "message": f"Unblocked {ip}; its DROP rules were removed"}
    if still_mac_blocked:
        response["note"] = "This device is also blocked by MAC address. Use unblock_device to lift that block."
    return response

@app.post("/api/action/cap_bandwidth")
def cap_bandwidth(request: BandwidthRequest):
    """Limits a specific IP to a maximum download speed using a tc policer on the egress hook."""
    ip = validate_ip(request.ip)
    if not 1 <= request.mbps <= 1000:
        raise HTTPException(status_code=400, detail="mbps must be between 1 and 1000")

    # One filter priority per IP, so re-capping the same IP replaces its old cap
    # instead of stacking duplicates.
    prio = min((int(ipaddress.IPv4Address(ip)) & 0xFFFF) + 1, 65535)

    # 'clsact' adds an egress hook next to any existing qdisc, so it works even if wlan0 has no
    # "1:" root qdisc and doesn't disturb your slice shaping. ffff:fff3 is that egress hook.
    remote = (
        f"(sudo -n tc qdisc show dev {TC_INTERFACE} | grep -q clsact || "
        f"sudo -n tc qdisc add dev {TC_INTERFACE} clsact) && "
        f"(sudo -n tc filter del dev {TC_INTERFACE} parent ffff:fff3 prio {prio} 2>/dev/null; true) && "
        f"sudo -n tc filter add dev {TC_INTERFACE} parent ffff:fff3 protocol ip prio {prio} u32 "
        f"match ip dst {ip}/32 police rate {request.mbps}mbit burst 100k conform-exceed drop"
    )
    ssh_run_checked(remote)
    _update_rule(ip, cap_mbps=request.mbps)
    return {"status": "success", "message": f"Capped {ip} to {request.mbps} Mbps"}

@app.post("/api/action/uncap_bandwidth")
def uncap_bandwidth(request: IPRequest):
    """Removes the bandwidth cap that cap_bandwidth set for this IP."""
    ip = validate_ip(request.ip)

    # Must use the same priority formula as cap_bandwidth, since the priority identifies this IP's filter.
    prio = min((int(ipaddress.IPv4Address(ip)) & 0xFFFF) + 1, 65535)

    # The first command fails loudly (with stderr) if sudo/tc isn't usable.
    # The delete itself is allowed to fail quietly, so uncapping an IP that isn't capped is harmless.
    remote = (
        f"sudo -n tc qdisc show dev {TC_INTERFACE} >/dev/null && "
        f"(sudo -n tc filter del dev {TC_INTERFACE} parent ffff:fff3 prio {prio} 2>/dev/null; true)"
    )
    ssh_run_checked(remote)
    _update_rule(ip, cap_mbps=None)
    return {"status": "success", "message": f"Removed the bandwidth cap for {ip}"}


# ---------------------------------------------------------------------------
# Block / unblock a DEVICE by MAC address
# ---------------------------------------------------------------------------
# An IP block stops working the moment the device gets a new DHCP address. A MAC block follows the
# physical device. iptables matches the source MAC (`-m mac --mac-source`) in INPUT and FORWARD.
#
# The Pi-side work is done by a small Python script sent over SSH stdin (like _UPDATE_JSON_SCRIPT),
# so there is no shell quoting to get wrong on Windows. It prints one JSON line.
_DEVICE_SCRIPT = r"""
import glob, json, os, re, subprocess, sys

action, target = sys.argv[1], sys.argv[2].lower()
CHAINS = ("INPUT", "FORWARD")


def out(**data):
    print(json.dumps(data))
    sys.exit(0)


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def ipt(*args):
    return run(["sudo", "-n", "iptables"] + list(args))


def rule(chain, mac):
    return [chain, "-m", "mac", "--mac-source", mac, "-j", "DROP"]


def neigh_entries():
    # [(ip, mac)] from the Pi's ARP/neighbour table. Entries without a MAC (FAILED) are skipped.
    found = []
    for line in run(["ip", "-4", "neigh", "show"]).stdout.splitlines():
        m = re.match(r"(\d+\.\d+\.\d+\.\d+)\s.*?lladdr\s+([0-9a-f:]{17})", line, re.I)
        if m:
            found.append((m.group(1), m.group(2).lower()))
    return found


def own_macs():
    macs = set()
    for path in glob.glob("/sys/class/net/*/address"):
        try:
            with open(path) as fh:
                macs.add(fh.read().strip().lower())
        except OSError:
            pass
    return macs


if action == "resolve":                      # target = IP address -> its MAC
    run(["ping", "-c", "1", "-W", "1", target])      # makes sure the ARP entry exists
    for ip, mac in neigh_entries():
        if ip == target:
            out(ok=True, mac=mac)
    out(ok=False, code="no_mac", error="No MAC address known for " + target + " (is the device connected?)")

pre = ipt("-L", "-n")                        # fail loudly if sudo/iptables is not usable
if pre.returncode != 0:
    out(ok=False, code="iptables", error=(pre.stderr or pre.stdout).strip() or "sudo/iptables not usable")

if action == "block":                        # target = MAC
    if target in own_macs():
        out(ok=False, code="protected", error="That MAC belongs to the Raspberry Pi itself")
    client_ip = os.environ.get("SSH_CLIENT", "").split(" ")[0]      # the computer running the API
    if client_ip and any(i == client_ip and m == target for i, m in neigh_entries()):
        out(ok=False, code="protected",
            error="That MAC belongs to the computer running the agent. Blocking it would cut off control of the Pi")
    for chain in CHAINS:
        if ipt("-C", *rule(chain, target)).returncode != 0:         # only add if missing (no duplicates)
            res = ipt("-I", *rule(chain, target))
            if res.returncode != 0:
                out(ok=False, code="iptables", error=res.stderr.strip() or "iptables failed")
    out(ok=True, ip=next((i for i, m in neigh_entries() if m == target), None))

if action == "unblock":                      # target = MAC
    removed = 0
    for chain in CHAINS:
        while removed < 100 and ipt("-C", *rule(chain, target)).returncode == 0:
            res = ipt("-D", *rule(chain, target))
            if res.returncode != 0:
                out(ok=False, code="iptables", error=res.stderr.strip() or "iptables failed")
            removed += 1
    out(ok=True, removed=removed)

out(ok=False, code="bad_action", error="Unknown action " + action)
"""


def pi_device(action: str, target: str) -> dict:
    """Run _DEVICE_SCRIPT on the Pi. `target` is already validated (an IPv4 or a normalised MAC)."""
    result = ssh_run(f"python3 - {action} {target}", stdin=_DEVICE_SCRIPT, timeout=25)
    lines = result.stdout.strip().splitlines()
    if result.returncode != 0 or not lines:
        detail = (result.stderr or result.stdout or "no output").strip()
        raise HTTPException(status_code=500, detail=f"Pi helper failed (exit {result.returncode}): {detail}")
    try:
        return json.loads(lines[-1])
    except json.JSONDecodeError:
        raise HTTPException(status_code=500, detail=f"Unexpected reply from the Pi: {lines[-1]!r}")


def _raise_if_failed(data: dict) -> dict:
    if not data.get("ok"):
        status = {"protected": 400, "no_mac": 404}.get(data.get("code"), 500)
        raise HTTPException(status_code=status, detail=data.get("error", "unknown error"))
    return data


@app.post("/api/action/block_device")
def block_device(request: DeviceRequest):
    """Blocks a device by MAC address (INPUT + FORWARD). Accepts a MAC, or an IP whose MAC is looked up."""
    ip, mac = parse_device(request.device)
    if ip:
        if ip == PI_IP:
            raise HTTPException(status_code=400, detail="Refusing to block the Raspberry Pi's own address")
        mac = check_unicast_mac(_raise_if_failed(pi_device("resolve", ip))["mac"])
    if mac in PROTECTED_MACS:
        raise HTTPException(status_code=400, detail=f"{mac} is in PROTECTED_MACS and cannot be blocked")

    data = _raise_if_failed(pi_device("block", mac))

    key = ip or data.get("ip") or mac          # the dashboard lists the device by IP when we know it
    for other in _keys_for_mac(mac):
        if other != key:
            _clear_mac_block(other)            # avoid a duplicate row (e.g. an old entry keyed by the MAC)
    _update_rule(key, blocked=True, blocked_mac=mac)

    who = f"{key} ({mac})" if key != mac else mac
    return {"status": "success", "message": f"Blocked device {who} by MAC address", "mac": mac}


@app.post("/api/action/unblock_device")
def unblock_device(request: DeviceRequest):
    """Removes the MAC DROP rules added by block_device. Accepts a MAC, or an IP of a blocked device."""
    ip, mac = parse_device(request.device)
    if ip:
        # A blocked device may be offline, so prefer the MAC we stored when we blocked it.
        mac = _get_rules().get(ip, {}).get("blocked_mac")
        if not mac:
            data = pi_device("resolve", ip)
            if data.get("code") == "no_mac":
                raise HTTPException(status_code=404, detail=f"No MAC known for {ip}. Unblock using the MAC address instead")
            mac = _raise_if_failed(data)["mac"]

    data = _raise_if_failed(pi_device("unblock", mac))
    for key in _keys_for_mac(mac):
        _clear_mac_block(key)

    if data.get("removed"):
        message = f"Unblocked device {mac}; its MAC DROP rules were removed"
    else:
        message = f"No MAC block rules were found for {mac}, so there was nothing to remove"
    response = {"status": "success", "message": message, "mac": mac}
    if ip and _get_rules().get(ip, {}).get("blocked_ip"):
        response["note"] = "This IP is also blocked by IP address. Use unblock_ip to lift that block."
    return response


def _keys_for_mac(mac: str) -> list:
    return [key for key, rule in _get_rules().items() if rule.get("blocked_mac") == mac]
