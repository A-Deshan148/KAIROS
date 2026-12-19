# This code applies mangle marks to ongoing packets to test the tc layer htb 
# run in raspberry pi

import subprocess
import json

# The interface going to the clients
INTERFACE = "wlan0"
STATE_FILE = "/home/projectpi/network_state.json"

def mark_ip(ip_address, slice_type):
    """
    Marks an IP address so its traffic goes into the correct slice.
    slice_type can be 'embb', 'urllc', or 'mmtc'
    """
    marks = {"embb": "10", "urllc": "20", "mmtc": "30"}
    if slice_type not in marks:
        return False
    
    mark = marks[slice_type]
    
    # 1. Clear any old rules for this IP (so it doesn't get mixed up)
    subprocess.run(f"sudo iptables -t mangle -D POSTROUTING -d {ip_address} -j MARK --set-mark {mark}", shell=True, stderr=subprocess.DEVNULL)
    subprocess.run(f"sudo iptables -t mangle -D POSTROUTING -d {ip_address} -j MARK --set-mark 10", shell=True, stderr=subprocess.DEVNULL)
    subprocess.run(f"sudo iptables -t mangle -D POSTROUTING -d {ip_address} -j MARK --set-mark 20", shell=True, stderr=subprocess.DEVNULL)
    subprocess.run(f"sudo iptables -t mangle -D POSTROUTING -d {ip_address} -j MARK --set-mark 30", shell=True, stderr=subprocess.DEVNULL)

    # 2. Add the new mark
    cmd = f"sudo iptables -t mangle -A POSTROUTING -d {ip_address} -j MARK --set-mark {mark}"
    subprocess.run(cmd, shell=True)
    
    print(f"[Allocator] Marked {ip_address} as {slice_type.upper()} (Mark: {mark})")
    return True

def update_shared_file():
    """
    Updates the JSON file that the AI agent will read later.
    """
    # For now, we just write a simple status. Later, the AI will read this.
    data = {
        "interface": INTERFACE,
        "active_marks": "Running",
        "slices": {
            "embb": {"rate": "70mbit", "mark": 10},
            "urllc": {"rate": "20mbit", "mark": 20},
            "mmtc": {"rate": "10mbit", "mark": 30}
        }
    }
    with open(STATE_FILE, "w") as f:
        json.dump(data, f, indent=4)

if __name__ == "__main__":
    # Test it out! (Replace with Laptop 2's IP address)
    # You can find Laptop 2's IP by running 'ip neigh show dev wlan0' on the Pi
    test_ip = "10.42.0.67" 
    mark_ip(test_ip, "embb")
    update_shared_file()
