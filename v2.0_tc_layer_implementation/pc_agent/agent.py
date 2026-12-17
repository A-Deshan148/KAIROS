import csv
import ipaddress
import os
import re
import threading
from datetime import datetime

import ollama
import requests

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
API_URL = os.getenv("NETWORK_API_URL", "http://localhost:8000")
MODEL = os.getenv("OLLAMA_MODEL", "lfm2.5:latest")
HTTP_TIMEOUT = 10        # seconds, for calls to the network API
MAX_TOOL_ROUNDS = 5      # safety limit on tool-call loops per user message

# Low-VRAM settings for the RTX 3050 6GB laptop GPU.
#   num_ctx : smaller context = smaller KV cache/compute buffers (4096 is plenty here)
#   num_gpu : number of layers offloaded to the GPU. Lower it if you still hit OOM.
#             Set to 0 for CPU-only. Override with:  set OLLAMA_NUM_GPU=10
OLLAMA_OPTIONS = {
    "num_ctx": int(os.getenv("OLLAMA_NUM_CTX", "4096")),
    "num_gpu": int(os.getenv("OLLAMA_NUM_GPU", "12")),
}
KEEP_ALIVE = "10m"       # keep the model loaded between messages (avoids reload/OOM churn)

VALID_SLICES = {"embb", "urllc", "mmtc"}
DEVICE_TIMEOUT = 30       # seconds; MAC block/unblock make several SSH calls to the Pi

# One CSV per day is written here (ollama_log_YYYY-MM-DD.csv). Override with the OLLAMA_LOG_DIR env var.
LOG_DIR = os.getenv("OLLAMA_LOG_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs"))

# ---------------------------------------------------------------------------
# Tool definitions
# ---------------------------------------------------------------------------
tools = [
    {
        "type": "function",
        "function": {
            "name": "get_network_state",
            "description": (
                "Use this tool to observe the current state of the network and support retrieving the specific network slice (e.g., eMBB, uRLLC, mMTC) for an individual IP address like 10.42.0.16 "
                "It retrieves the total bandwidth capacity, the live bandwidth allocated to each slice (eMBB, uRLLC, mMTC), along with per ip details "
                "and a list of all active connected devices (individual IP addresses) along with their currently allocated,assigned slice  (eMBB, uRLLC, mMTC). "
                "ALWAYS use this tool first to understand the network before making any changes."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "force_slice",
            "description": (
                "Use this tool to manually override a device's network slice. "
                "You must provide the exact IP address of the device and the target slice ('embb', 'urllc', or 'mmtc'). "
                "This tool will instantly apply iptables rules on the Raspberry Pi to shape the traffic. "
                "Only use this if the user explicitly asks to change a device's slice."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ip": {"type": "string", "description": "The IP address to move (e.g., '10.42.0.50')"},
                    "slice_name": {"type": "string", "enum": ["embb", "urllc", "mmtc"], "description": "The target slice"},
                },
                "required": ["ip", "slice_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "block_malicious_ip",
            "description": (
                "Use this tool to completely block a IP address from accessing the network. "
                "This applies an iptables DROP rule to all incoming and forwarded traffic from that IP. "
                "ONLY use this if the user explicitly says an IP needs to be blocked. "
                "Do NOT use this if the user says 'mac' or 'device' or gives a MAC address; use block_device instead."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ip": {"type": "string", "description": "The IP address to block (e.g., '10.42.0.99')"},
                },
                "required": ["ip"],
            },
        },
    },


        {
        "type": "function",
        "function": {
            "name": "unblock_ip",
            "description": (
                "Use this tool to remove a previous block on an IP address so it can access the network again. "
                "This deletes the iptables DROP rules created by block_malicious_ip. "
                "ONLY use this if the user explicitly asks to unblock or allow an IP."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ip": {"type": "string", "description": "The IP address to unblock (e.g., '10.42.0.99')"},
                },
                "required": ["ip"],
            },
        },
    },


    {
        "type": "function",
        "function": {
            "name": "block_device",
            "description": (
                "Use this tool to block a physical device from the network by its MAC address, so it stays blocked "
                "even if its IP address changes. Provide the MAC address (e.g., 'AA:BB:CC:DD:EE:FF'). "
                "An IP address is also accepted; its MAC address is then looked up on the Raspberry Pi automatically. "
                "This applies iptables DROP rules by MAC on the Raspberry Pi. "
                "Use this whenever the user says 'mac block', 'block device' or gives a MAC address, even if they also give an IP. "
                "ONLY use this if the user explicitly asks to block a device or a MAC address."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "device": {"type": "string", "description": "The device's MAC address (e.g., 'AA:BB:CC:DD:EE:FF') or its IP address"},
                },
                "required": ["device"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "unblock_device",
            "description": (
                "Use this tool to unblock a device that was blocked with block_device, so it can use the network again. "
                "Provide its MAC address (e.g., 'AA:BB:CC:DD:EE:FF'), or the IP address it was blocked under. "
                "Use this whenever the user says 'unblock device', 'mac unblock' or gives a MAC address. "
                "ONLY use this if the user explicitly asks to unblock or allow a device or a MAC address."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "device": {"type": "string", "description": "The device's MAC address (e.g., 'AA:BB:CC:DD:EE:FF') or its IP address"},
                },
                "required": ["device"],
            },
        },
    },

    {
        "type": "function",
        "function": {
            "name": "set_bandwidth_cap",
            "description": (
                "Use this tool to limit (cap) the maximum download bandwidth for a specific IP address. "
                "This is useful if a single user is consuming too much bandwidth but you don't want to disconnect them entirely. "
                "Provide the IP and the maximum speed in Mbps (e.g., 5, 10, 20)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ip": {"type": "string", "description": "The IP address to throttle"},
                    "mbps": {"type": "integer", "description": "The maximum download speed in Mbps (e.g., 5, 10, 20)"},
                },
                "required": ["ip", "mbps"],
            },
        },
    },
    
    {
        "type": "function",
        "function": {
            "name": "remove_bandwidth_cap",
            "description": (
                "Use this tool to remove a previously set bandwidth limit (cap) from an IP address, "
                "so the device can use its full speed again. "
                "ONLY use this if the user explicitly asks to remove, lift or reset a bandwidth cap or limit."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ip": {"type": "string", "description": "The IP address to uncap (e.g., '10.42.0.16')"},
                },
                "required": ["ip"],
            },
        },
    },


]

# ---------------------------------------------------------------------------
# Tool execution
# ---------------------------------------------------------------------------
def _valid_ip(value):
    try:
        ipaddress.ip_address(str(value))
        return True
    except ValueError:
        return False


def _valid_mac(value):
    digits = re.sub(r"[:\-.\s]", "", str(value))
    return bool(re.fullmatch(r"[0-9A-Fa-f]{12}", digits))


def _valid_device(value):
    """A device can be named by IP or by MAC address."""
    return _valid_ip(value) or _valid_mac(value)


_MAC_IN_TEXT = re.compile(r"(?<![0-9A-Fa-f:-])(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:-])")
_DEVICE_WORDS = re.compile(r"\b(?:mac|device)s?\b", re.IGNORECASE)


def _route_device_intent(name, args, user_message):
    """
    Small models often pick block_malicious_ip / unblock_ip even when the user asked for a MAC / device block.
    If the user's message (or the tool argument) is about a MAC or a device, switch to the device tool.
    Returns (tool_name, args), unchanged when no switch is needed.
    """
    if name not in ("block_malicious_ip", "unblock_ip"):
        return name, args
    args = args or {}
    arg = str(args.get("ip") or args.get("device") or args.get("mac") or "").strip()
    mac_in_arg = None if _valid_ip(arg) else _MAC_IN_TEXT.search(arg)      # '192.168.1.1' also looks like 12 hex digits
    mac_in_text = _MAC_IN_TEXT.search(user_message or "")
    if not (mac_in_arg or mac_in_text or _DEVICE_WORDS.search(user_message or "")):
        return name, args                                                   # a plain IP block, as asked
    mac = mac_in_text or mac_in_arg
    target = mac.group(0) if mac else arg
    if not target or not _valid_device(target):
        return name, args
    return ("block_device" if name == "block_malicious_ip" else "unblock_device"), {"device": target}


def _parse(r):
    """Return the JSON body, or a dict with the server's error detail on HTTP errors."""
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text}
    if not r.ok:
        detail = body.get("detail", body) if isinstance(body, dict) else body
        return {"error": f"HTTP {r.status_code}", "detail": detail}
    return body


def _get(path):
    return _parse(requests.get(f"{API_URL}{path}", timeout=HTTP_TIMEOUT))


def _post(path, payload, timeout=HTTP_TIMEOUT):
    return _parse(requests.post(f"{API_URL}{path}", json=payload, timeout=timeout))


def run_tool(name, args):
    """Execute a tool call against the Raspberry Pi API. Always returns a dict."""
    args = args or {}
    try:
        if name == "get_network_state":
            return _get("/api/state")

        if name == "force_slice":
            if not _valid_ip(args.get("ip")):
                return {"error": f"Invalid IP address: {args.get('ip')!r}"}
            slice_name = str(args.get("slice_name", "")).lower()
            if slice_name not in VALID_SLICES:
                return {"error": f"Invalid slice {slice_name!r}. Use one of {sorted(VALID_SLICES)}"}
            return _post("/api/action/force_slice", {"ip": args["ip"], "slice_name": slice_name})

        if name == "block_malicious_ip":
            if not _valid_ip(args.get("ip")):
                return {"error": f"Invalid IP address: {args.get('ip')!r}"}
            return _post("/api/action/block_ip", {"ip": args["ip"]})

        if name == "unblock_ip":
            if not _valid_ip(args.get("ip")):
                return {"error": f"Invalid IP address: {args.get('ip')!r}"}
            return _post("/api/action/unblock_ip", {"ip": args["ip"]})


        if name in ("block_device", "unblock_device"):
            # Small models sometimes name the argument differently, so accept a few spellings.
            device = next((str(args[k]).strip() for k in ("device", "mac", "mac_address", "ip") if args.get(k)), "")
            if not _valid_device(device):
                return {"error": f"Invalid device {device!r}. Give a MAC address like AA:BB:CC:DD:EE:FF or an IP address"}
            return _post(f"/api/action/{name}", {"device": device}, timeout=DEVICE_TIMEOUT)

        if name == "set_bandwidth_cap":
            if not _valid_ip(args.get("ip")):
                return {"error": f"Invalid IP address: {args.get('ip')!r}"}
            try:
                mbps = int(args.get("mbps"))
            except (TypeError, ValueError):
                return {"error": f"Invalid bandwidth value: {args.get('mbps')!r}"}
            if mbps <= 0:
                return {"error": "mbps must be greater than 0"}
            return _post("/api/action/cap_bandwidth", {"ip": args["ip"], "mbps": mbps})

        if name == "remove_bandwidth_cap":
            if not _valid_ip(args.get("ip")):
                return {"error": f"Invalid IP address: {args.get('ip')!r}"}
            return _post("/api/action/uncap_bandwidth", {"ip": args["ip"]})

    except Exception as e:
        return {"error": str(e)}

    return {"error": f"Unknown tool: {name}"}

# ---------------------------------------------------------------------------
# Ollama call with out-of-memory fallback
# ---------------------------------------------------------------------------
def _is_oom(err):
    text = str(err).lower()
    return "out of memory" in text or "cudamalloc" in text or "unable to allocate" in text


def ollama_chat(messages):
    """Call Ollama; if the GPU load fails with OOM, retry on CPU only."""
    try:
        return ollama.chat(
            model=MODEL,
            messages=messages,
            tools=tools,
            options=OLLAMA_OPTIONS,
            keep_alive=KEEP_ALIVE,
        )
    except ollama.ResponseError as e:
        if not _is_oom(e) or OLLAMA_OPTIONS.get("num_gpu") == 0:
            raise
        print("[Ollama] GPU out of memory, retrying on CPU only (num_gpu=0)...")
        cpu_options = {**OLLAMA_OPTIONS, "num_gpu": 0}
        return ollama.chat(
            model=MODEL,
            messages=messages,
            tools=tools,
            options=cpu_options,
            keep_alive=KEEP_ALIVE,
        )

# ---------------------------------------------------------------------------
# Chat loop
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = (
    "If the user says hello, say hi. "
    "You are an expert 5G Network Copilot AI managing a Raspberry Pi edge router brought into this world by Premal, Anuja and Hiran. "
    "You have tools to observe the network state, move devices between slices, block malicious IPs, unblock IPs, "
    "block and unblock whole devices by MAC address, set bandwidth caps and remove bandwidth caps. "
    "Use block_device / unblock_device when the user talks about a device or gives a MAC address; "
    "use block_malicious_ip / unblock_ip only for plain IP blocks. "
    "Always think step-by-step. If a user asks a question about the network, use get_network_state first. "
    "If a user asks you to change something, explain what you are about to do, use the appropriate tool, and then confirm it was successful."
)


# ---------------------------------------------------------------------------
# Activity log: one CSV per day, appended to, never overwritten
# ---------------------------------------------------------------------------
LOG_COLUMNS = ["date", "time", "user_command", "ollama_action", "ollama_response", "action_result", "status"]
_log_lock = threading.Lock()
_unsaved_rows = []        # (day, row) pairs that could not be written yet, e.g. the CSV is open in Excel


def _now():
    return datetime.now()


def _short(value, limit=300):
    text = str(value).replace("\r", " ").replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + "…"


def _write_unsaved_rows():
    while _unsaved_rows:
        day, row = _unsaved_rows[0]
        path = os.path.join(LOG_DIR, f"ollama_log_{day}.csv")
        new_file = not os.path.exists(path) or os.path.getsize(path) == 0
        # utf-8-sig so Excel shows → and emoji correctly (Python writes the BOM only when the file is new)
        with open(path, "a", newline="", encoding="utf-8-sig") as fh:
            writer = csv.writer(fh)
            if new_file:
                writer.writerow(LOG_COLUMNS)
            writer.writerow(row)
        _unsaved_rows.pop(0)


def log_activity(started, user_command, actions, response, results, status):
    """Append one row to today's CSV. Never raises: logging must not break the chat."""
    row = [
        started.strftime("%Y-%m-%d"),
        started.strftime("%H:%M:%S"),
        user_command,
        " ; ".join(actions) if actions else "none (text reply)",
        response,
        " ; ".join(results),
        status,
    ]
    with _log_lock:
        _unsaved_rows.append((row[0], row))
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            _write_unsaved_rows()
        except Exception as e:
            print(f"[Log] Could not write the activity log yet ({e}). If the CSV is open in Excel, "
                  f"close it or open a copy. The row will be saved on the next message.")


# ---------------------------------------------------------------------------
# Thinking: separate the model's reasoning from its answer
# ---------------------------------------------------------------------------
_THINK_BLOCK = re.compile(r"<think>(.*?)(?:</think>|$)", re.DOTALL | re.IGNORECASE)


def _split_thinking(message):
    """
    Return (answer, thinking) for one Ollama message. Handles both ways models expose reasoning:
    the separate `thinking` field, and <think>...</think> written inline in the content.
    """
    content = message.get("content") or ""
    thoughts = []
    own = message.get("thinking")
    if own:
        thoughts.append(str(own).strip())
    if re.search(r"</think>", content, re.I) and not re.search(r"<think>", content, re.I):
        head, content = re.split(r"</think>", content, maxsplit=1, flags=re.I)   # opening tag was swallowed
        thoughts.append(head.strip())
    thoughts += [m.group(1).strip() for m in _THINK_BLOCK.finditer(content)]
    answer = _THINK_BLOCK.sub("", content).strip()
    return answer, "\n\n".join(t for t in thoughts if t)


def _fmt_call(name, args):
    inner = ", ".join(f"{k}={v}" for k, v in args.items()) if hasattr(args, "items") else str(args or "")
    return f"{name}({inner})"


# ---------------------------------------------------------------------------
# Chat loop
# ---------------------------------------------------------------------------
def _run_chat(user_message, caller_history, trace):
    # Drop any "thinking" the UI stored next to old messages; the model does not need it again.
    history = [{k: v for k, v in m.items() if k != "thinking"} if isinstance(m, dict) else m
               for m in caller_history]

    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history + [
        {"role": "user", "content": user_message}
    ]

    response = ollama_chat(messages)
    reply, thought = _split_thinking(response["message"])
    if thought:
        trace["thinking"].append(thought)

    # Allow several rounds of tool calls (e.g. read state, then change a slice).
    for _ in range(MAX_TOOL_ROUNDS):
        tool_calls = response["message"].get("tool_calls")
        if not tool_calls:
            break

        # Fix wrong tool choices (IP tool chosen for a MAC / device request) before anything is run.
        rerouted = {}
        for i, tool in enumerate(tool_calls):
            old_name, old_args = tool["function"]["name"], tool["function"]["arguments"]
            new_name, new_args = _route_device_intent(old_name, old_args, user_message)
            if new_name != old_name:
                print(f"[Router] User asked for a device/MAC action: {old_name}({old_args}) -> {new_name}({new_args})")
                rerouted[i] = old_name
                try:  # keep the conversation history consistent with what was really run
                    tool["function"]["name"] = new_name
                    tool["function"]["arguments"] = new_args
                except Exception:
                    pass

        # Append the assistant message once, then one tool result per call.
        messages.append(response["message"])
        for i, tool in enumerate(tool_calls):
            fn_name = tool["function"]["name"]
            fn_args = tool["function"]["arguments"]
            fn_name, fn_args = _route_device_intent(fn_name, fn_args, user_message)   # no-op if already fixed
            print(f"[Ollama] Calling tool: {fn_name} with {fn_args}")
            result = run_tool(fn_name, fn_args)
            print(f"[Ollama] Tool result: {result}")
            messages.append({"role": "tool", "tool_name": fn_name, "content": str(result)})

            label = _fmt_call(fn_name, fn_args)
            if i in rerouted:
                label += f" [switched from {rerouted[i]}]"
            trace["actions"].append(label)
            trace["results"].append(_short(result))
            if isinstance(result, dict) and result.get("error"):
                trace["tool_error"] = True

        # Let the model react to the results (summarise or call another tool).
        response = ollama_chat(messages)
        reply, thought = _split_thinking(response["message"])
        if thought:
            trace["thinking"].append(thought)

    # Persist everything after the system prompt back into the caller's history.
    caller_history[:] = messages[1:] + [{"role": "assistant", "content": reply}]
    return reply


def chat_full(user_message, history=None):
    """
    Send a message to the copilot. Returns {"reply": str, "thinking": str, "actions": [str]}.
    Every call is also written to today's CSV log (date, time, command, action, response, ...).

    If you pass a `history` list, it is updated in place with this exchange
    (user message, tool calls/results, final answer) so the conversation continues.
    """
    if history is None:
        history = []
    started = _now()
    trace = {"thinking": [], "actions": [], "results": [], "tool_error": False}
    reply, status = "", "ok"
    try:
        reply = _run_chat(user_message, history, trace)
        if trace["tool_error"]:
            status = "tool_error"
    except Exception as e:
        reply, status = f"⚠️ {type(e).__name__}: {e}", "error"
        raise
    finally:
        log_activity(started, user_message, trace["actions"], reply, trace["results"], status)
    return {"reply": reply, "thinking": "\n\n".join(trace["thinking"]), "actions": list(trace["actions"])}


def chat(user_message, history=None):
    """Same as before: returns just the reply text (the full details come from chat_full)."""
    return chat_full(user_message, history)["reply"]


if __name__ == "__main__":
    print(f"5G Network Copilot ({MODEL}). Type 'exit' to quit.")
    convo = []
    while True:
        try:
            text = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text.lower() in {"exit", "quit"}:
            break
        if not text:
            continue
        try:
            print(f"\nCopilot: {chat(text, convo)}")
        except Exception as e:
            print(f"[Error] {e}")
