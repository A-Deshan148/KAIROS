import os
import time
import threading
import joblib
import numpy as np
import json
from collections import defaultdict
from scapy.all import sniff, IP, TCP, UDP, get_if_list, conf

MODEL_PATH = "/home/projectpi/models/slice_classifier_xgb.pkl"
ENCODER_PATH = "/home/projectpi/models/label_encoder.pkl"
JSON_FILE = "/home/projectpi/network_state.json"

# --- INTERFACE CONFIG ---
INTERFACE = "wlan0"
WINDOW_SECONDS = 2.0
MAX_MISSED_WINDOWS = 4   # forget an IP after this many consecutive empty windows (4 x 2s = 8s)

FEATURE_COLS = [
    "num_packets", "duration_s", "total_bytes", "throughput_mbps",
    "packet_rate_pps", "pkt_size_mean", "pkt_size_std",
    "pkt_size_min", "pkt_size_max",
    "iat_mean_ms", "iat_std_ms", "iat_min_ms", "iat_max_ms",
    "protocol",
]

print("[ML] Loading model...")
model = joblib.load(MODEL_PATH)
le = joblib.load(ENCODER_PATH)

flow_buffers = defaultdict(list)
lock = threading.Lock()

def packet_handler(pkt):
    if IP not in pkt:
        return
    try:
        src, dst, proto = pkt[IP].src, pkt[IP].dst, pkt[IP].proto
        sport = dport = 0
        if TCP in pkt:
            sport, dport = pkt[TCP].sport, pkt[TCP].dport
        elif UDP in pkt:
            sport, dport = pkt[UDP].sport, pkt[UDP].dport
    except Exception:
        return

    key = (src, dst, sport, dport, proto)
    with lock:
        flow_buffers[key].append((float(pkt.time), len(pkt)))

def extract_features(pkts, protocol):
    sizes = np.array([p[1] for p in pkts], dtype=float)
    times = np.array(sorted(p[0] for p in pkts))
    iats = np.diff(times) * 1000.0
    duration = times[-1] - times[0] if len(times) > 1 else 0.0
    return {
        "num_packets": len(pkts),
        "duration_s": round(duration, 3),
        "total_bytes": int(sizes.sum()),
        "throughput_mbps": round((sizes.sum() * 8 / 1e6 / duration) if duration > 0 else 0, 4),
        "packet_rate_pps": round(len(pkts) / duration if duration > 0 else 0, 3),
        "pkt_size_mean": round(sizes.mean(), 2),
        "pkt_size_std": round(sizes.std(), 2),
        "pkt_size_min": int(sizes.min()),
        "pkt_size_max": int(sizes.max()),
        "iat_mean_ms": round(iats.mean(), 3) if len(iats) > 0 else 0.0,
        "iat_std_ms": round(iats.std(), 3) if len(iats) > 0 else 0.0,
        "iat_min_ms": round(iats.min(), 3) if len(iats) > 0 else 0.0,
        "iat_max_ms": round(iats.max(), 3) if len(iats) > 0 else 0.0,
        "protocol": int(protocol),
    }

def write_json(active_flows):
    """Write atomically so readers never see a half-written file."""
    tmp_path = JSON_FILE + ".tmp"
    try:
        with open(tmp_path, "w") as f:
            json.dump({"active_flows": active_flows}, f, indent=4)
        os.replace(tmp_path, JSON_FILE)
    except Exception as e:
        print(f"[ML] Error writing to JSON: {e}")

def classifier_loop():
    # Persistent state across windows:
    # { ip: {"slice": last_known_slice, "missed": consecutive_windows_without_traffic} }
    tracked = {}
    last_written = None

    while True:
        time.sleep(WINDOW_SECONDS)
        with lock:
            snapshot = dict(flow_buffers)
            flow_buffers.clear()

        # Classify this window
        seen_this_window = {}
        for key, pkts in snapshot.items():
            if len(pkts) < 3:
                continue
            feats = extract_features(pkts, key[4])
            X = np.array([[feats[c] for c in FEATURE_COLS]])
            pred_enc = model.predict(X)[0]
            pred_label = le.inverse_transform([pred_enc])[0]

            dst_ip = key[1]
            if dst_ip.startswith("10.42.0."):
                seen_this_window[dst_ip] = pred_label

        # Update tracked devices: refresh the seen ones
        for ip, slice_name in seen_this_window.items():
            tracked[ip] = {"slice": slice_name, "missed": 0}

        # Age the ones not seen; drop after MAX_MISSED_WINDOWS consecutive misses
        for ip in list(tracked.keys()):
            if ip in seen_this_window:
                continue
            tracked[ip]["missed"] += 1
            if tracked[ip]["missed"] >= MAX_MISSED_WINDOWS:
                print(f"[ML] {ip} absent for {MAX_MISSED_WINDOWS} windows, removing.")
                del tracked[ip]

        active_flows = [
            {"ip": ip, "slice": info["slice"]} for ip, info in tracked.items()
        ]

        # Write whenever the state changes (including when it becomes empty)
        if active_flows != last_written:
            write_json(active_flows)
            last_written = active_flows
            print(f"[ML] Tracking {len(active_flows)} local devices. Updated JSON.")

def start_sniffing(iface):
    print(f"[ML] Sniffing on interface: {iface}")
    try:
        sniff(iface=iface, prn=packet_handler, store=False, promisc=True)
    except Exception as e:
        print(f"[ML] Sniff error: {e}")

if __name__ == "__main__":
    print(f"[ML] Using interface: {INTERFACE}")
    t = threading.Thread(target=start_sniffing, args=(INTERFACE,), daemon=True)
    t.start()

    try:
        classifier_loop()
    except KeyboardInterrupt:
        print("\n[ML] Stopped.")