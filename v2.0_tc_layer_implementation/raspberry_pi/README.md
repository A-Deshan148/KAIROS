# 🍓 raspberry_pi

Everything that runs **on the Raspberry Pi 4B**. Copy it from the Pi with `scp` (see the Git guide, section 2.3).

- `classifier/live_classifier.py`: Scapy flow sniffer + XGBoost, writes `network_state.json`
- `allocator/allocator.py`: reads demand from `tc` byte deltas, sets HTB rates and `iptables` marks, writes `network_state_ui.json`
- `ws_server.py`: pushes `network_state_ui.json` to the dashboard on port 8765
- `requirements.txt`: install as root, because the services run with sudo

Generated at runtime and **not** committed: `network_state.json`, `network_state_ui.json`.
If you move where these are written, update the paths in `pc_agent/api_server.py`.

Document here how to start the services in order (classifier, allocator, WebSocket server).
