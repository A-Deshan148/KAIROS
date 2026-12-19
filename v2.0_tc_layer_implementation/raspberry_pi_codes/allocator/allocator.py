import json
import subprocess
import time
import re
import os
import speedtest

INPUT_JSON = "/home/projectpi/network_state.json"          # json-1
PRIORITY_JSON = "/home/projectpi/ollama.json"              # json-2
UI_JSON = "/home/projectpi/network_state_ui.json"          # json-3

INTERFACE = "wlan0"
MIN_WEIGHT = 0.10

# How many allocation rounds a json-2 change stays in effect
OVERRIDE_ROUNDS = 10

# 1. FUNCTION TO GET REAL INTERNET SPEED
def get_real_internet_speed():
    print("[Allocator] Testing real internet speed... (this takes 10s)")
    try:
        st = speedtest.Speedtest()
        st.get_best_server()
        # Get download speed in Mbps
        download_mbps = st.download() / 1_000_000 
        
        # The Pi's Wi-Fi chip cannot handle more than ~100Mbps.
        # We will cap the test result at 80 Mbps to protect the Pi.
        if download_mbps > 80:
            print(f"[Allocator] Raw speed: {download_mbps:.2f} Mbps. Capping at 80 Mbps for Pi Wi-Fi stability.")
            return 80.0
        
        print(f"[Allocator] Real internet speed detected: {download_mbps:.2f} Mbps")
        return float(download_mbps)
    except Exception as e:
        print(f"[Allocator] Speed test failed: {e}. Defaulting to 50 Mbps.")
        return 50.0

last_bytes = {"embb": 0, "urllc": 0, "mmtc": 0}

# Memory of the previous version of json-2 (None = not loaded yet)
last_priority_flows = None

# Active json-2 override: the flows to use and how many rounds remain
override_flows = []
override_rounds_left = 0

def get_tc_stats():
    global last_bytes
    try:
        result = subprocess.run(["sudo", "tc", "-s", "class", "show", "dev", INTERFACE], 
                                capture_output=True, text=True, check=True)
        output = result.stdout
        current_bytes = {"embb": 0, "urllc": 0, "mmtc": 0}
        matches = re.findall(r"class htb 1:(\d+).*?Sent (\d+) bytes", output, re.DOTALL)
        for class_id, sent_bytes in matches:
            val = int(sent_bytes)
            if class_id == "10": current_bytes["embb"] = val
            elif class_id == "20": current_bytes["urllc"] = val
            elif class_id == "30": current_bytes["mmtc"] = val
        deltas = {}
        for slice_name in current_bytes:
            if current_bytes[slice_name] >= last_bytes[slice_name]:
                deltas[slice_name] = current_bytes[slice_name] - last_bytes[slice_name]
            else:
                deltas[slice_name] = current_bytes[slice_name]
        last_bytes = current_bytes.copy()
        return deltas
    except Exception:
        return {"embb": 0, "urllc": 0, "mmtc": 0}

def calculate_weights(deltas):
    total_delta = sum(deltas.values())
    weights = {"embb": MIN_WEIGHT, "urllc": MIN_WEIGHT, "mmtc": MIN_WEIGHT}
    if total_delta > 0:
        for slice_name in weights:
            ratio = deltas[slice_name] / total_delta
            weights[slice_name] = max(MIN_WEIGHT, ratio)
    total_weight = sum(weights.values())
    for slice_name in weights:
        weights[slice_name] = weights[slice_name] / total_weight
    return weights

# --- JSON-2 (PRIORITY) HANDLING ---
def _normalize_flows(flows):
    """Order-insensitive canonical form so reordering alone isn't treated as a change."""
    return sorted(
        ({"ip": f.get("ip"), "slice": f.get("slice")} for f in flows),
        key=lambda x: (str(x["ip"]), str(x["slice"]))
    )

def load_priority_flows():
    """Returns the flow list from json-2, or None if unreadable/invalid."""
    try:
        with open(PRIORITY_JSON, "r") as f:
            data = json.load(f)
        flows = data.get("active_flows")
        if not isinstance(flows, list):
            return None
        return flows
    except Exception:
        return None

def read_json2_if_changed():
    """
    Compares json-2 with the remembered previous version.
    Returns the new flow list if it changed, otherwise None.
    Memory is only updated when json-2 is readable.
    """
    global last_priority_flows
    flows = load_priority_flows()
    if flows is None:
        return None  # unreadable -> treat as unchanged, keep old memory

    current = _normalize_flows(flows)
    if last_priority_flows is None:
        # First time we see json-2 (startup): just remember it, no change event
        last_priority_flows = current
        return None

    if current != last_priority_flows:
        last_priority_flows = current
        return flows
    return None

def main():
    global override_flows, override_rounds_left

    print("[Allocator] Starting Loop...")
    
    # --- DYNAMIC TOTAL MBPS ---
    TOTAL_MBPS = get_real_internet_speed()
    
    # Initialize slices with the dynamic total
    subprocess.run(f"sudo tc qdisc del dev {INTERFACE} root", shell=True, stderr=subprocess.DEVNULL)
    
    # ADDED r2q 1 here to force the kernel to calculate smaller quantums globally
    subprocess.run(f"sudo tc qdisc add dev {INTERFACE} root handle 1: htb default 30 r2q 1", shell=True)
    
    # Initial split based on the dynamic total (70/20/10)
    # ADDED quantum 30000 to each class
    subprocess.run(f"sudo tc class add dev {INTERFACE} parent 1: classid 1:10 htb rate {TOTAL_MBPS * 0.7}mbit ceil {TOTAL_MBPS}mbit quantum 30000", shell=True)
    subprocess.run(f"sudo tc class add dev {INTERFACE} parent 1: classid 1:20 htb rate {TOTAL_MBPS * 0.2}mbit ceil {TOTAL_MBPS}mbit quantum 30000", shell=True)
    subprocess.run(f"sudo tc class add dev {INTERFACE} parent 1: classid 1:30 htb rate {TOTAL_MBPS * 0.1}mbit ceil {TOTAL_MBPS}mbit quantum 30000", shell=True)
    
    subprocess.run(f"sudo tc filter add dev {INTERFACE} protocol ip parent 1:0 prio 1 handle 10 fw flowid 1:10", shell=True)
    subprocess.run(f"sudo tc filter add dev {INTERFACE} protocol ip parent 1:0 prio 1 handle 20 fw flowid 1:20", shell=True)
    subprocess.run(f"sudo tc filter add dev {INTERFACE} protocol ip parent 1:0 prio 1 handle 30 fw flowid 1:30", shell=True)

    # Load json-2 once so the "previous version" memory exists from the start
    read_json2_if_changed()

    while True:
        deltas = get_tc_stats()
        weights = calculate_weights(deltas)
        
        # Use the dynamic TOTAL_MBPS here
        embb_rate = round(TOTAL_MBPS * weights["embb"], 2)
        urllc_rate = round(TOTAL_MBPS * weights["urllc"], 2)
        mmtc_rate = round(TOTAL_MBPS * weights["mmtc"], 2)
        
        # 1. Update TC
        # ADDED quantum 30000 to the change commands as well
        subprocess.run(f"sudo tc class change dev {INTERFACE} parent 1: classid 1:10 htb rate {embb_rate}mbit ceil {TOTAL_MBPS}mbit quantum 30000", shell=True)
        subprocess.run(f"sudo tc class change dev {INTERFACE} parent 1: classid 1:20 htb rate {urllc_rate}mbit ceil {TOTAL_MBPS}mbit quantum 30000", shell=True)
        subprocess.run(f"sudo tc class change dev {INTERFACE} parent 1: classid 1:30 htb rate {mmtc_rate}mbit ceil {TOTAL_MBPS}mbit quantum 30000", shell=True)

        print(f"[Allocator] Rates -> eMBB: {embb_rate}M, uRLLC: {urllc_rate}M, mMTC: {mmtc_rate}M")

        # 2. Decide the source of active_flows
        #    - If json-2 changed: start (or restart) a 10-round override with its data.
        #    - While an override is active: keep using the stored json-2 data.
        #    - Otherwise: use json-1 as normal.
        new_priority_flows = read_json2_if_changed()
        if new_priority_flows is not None:
            override_flows = new_priority_flows
            override_rounds_left = OVERRIDE_ROUNDS
            print(f"[Allocator] json-2 slice change detected -> override started for {OVERRIDE_ROUNDS} rounds")

        if override_rounds_left > 0:
            active_flows = override_flows
            override_rounds_left -= 1
            print(f"[Allocator] Using json-2 override ({override_rounds_left} rounds remaining after this one)")
            if override_rounds_left == 0:
                print("[Allocator] Override finished -> returning to json-1 next round")
        else:
            try:
                with open(INPUT_JSON, "r") as f:
                    input_data = json.load(f)
            except Exception:
                input_data = {"active_flows": []}
            active_flows = input_data.get("active_flows", [])

        # 3. Create the Output JSON for the UI (format unchanged)
        ui_data = {
            "live_rates": {
                "embb_mbps": embb_rate,
                "urllc_mbps": urllc_rate,
                "mmtc_mbps": mmtc_rate,
                "total_mbps": round(TOTAL_MBPS, 2)  # UI will now show the dynamic total
            },
            "active_flows": active_flows
        }

        # 4. Write to the UI JSON Atomically
        try:
            temp_file = UI_JSON + ".tmp"
            with open(temp_file, "w") as f:
                json.dump(ui_data, f, indent=4)
            os.replace(temp_file, UI_JSON)
        except Exception as e:
            print(f"[Allocator] Error writing UI JSON: {e}")

        # 5. Apply iptables marks
        subprocess.run("sudo iptables -t mangle -F", shell=True)
        for flow in ui_data["active_flows"]:
            ip = flow.get("ip")
            slice_name = flow.get("slice")
            marks = {"embb": "10", "urllc": "20", "mmtc": "30"}
            if slice_name in marks and ip:
                mark = marks[slice_name]
                subprocess.run(f"sudo iptables -t mangle -A POSTROUTING -d {ip} -j MARK --set-mark {mark}", shell=True)

        time.sleep(2)

if __name__ == "__main__":
    main()