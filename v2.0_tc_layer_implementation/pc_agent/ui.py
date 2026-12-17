import streamlit as st
import streamlit.components.v1 as components
import plotly.express as px
import pandas as pd
import re
import json
import threading
import asyncio
import websockets
from concurrent.futures import ThreadPoolExecutor
from agent import chat

st.set_page_config(layout="wide", page_title="5G Agentic AI Dashboard")

WS_URI = "ws://192.168.137.175:8765"
PANEL_HEIGHT = 620  # px height of each scrollable panel; tune to your screen

# --- STYLING ---
st.markdown(
    """
    <style>
    .block-container { padding-top: 2.5rem; padding-bottom: 0.5rem; }
    h1 { padding-bottom: 0.25rem; }
    h3 { padding-top: 0.25rem; }
    [data-testid="stMetric"] {
        background: rgba(255,255,255,0.04);
        border: 1px solid rgba(255,255,255,0.08);
        padding: 10px 14px;
        border-radius: 10px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- TITLE BAR (stays on top) ---
st.title("📡 5G Agentic AI - Network Orchestrator")
st.divider()


# --- PERSISTENT RESOURCES (survive Streamlit reruns) ---
@st.cache_resource
def start_ws_listener():
    shared = {
        "data": {"active_flows": [], "live_rates": {}},
        "connected": False,
    }

    def run():
        async def listen():
            while True:
                try:
                    async with websockets.connect(WS_URI) as ws:
                        print("[WS Client] Connected to Pi successfully!")
                        shared["connected"] = True
                        async for message in ws:
                            shared["data"] = json.loads(message)
                except Exception as e:
                    shared["connected"] = False
                    print(f"[WS Client] Connection failed: {e}. Retrying in 3s...")
                    await asyncio.sleep(3)

        asyncio.run(listen())

    threading.Thread(target=run, daemon=True).start()
    return shared


@st.cache_resource
def get_executor():
    return ThreadPoolExecutor(max_workers=2)


ws_state = start_ws_listener()
executor = get_executor()

# --- SESSION STATE ---
if "messages" not in st.session_state:
    st.session_state.messages = []
if "pending" not in st.session_state:
    st.session_state.pending = None


# --- FRAGMENTS ---
@st.fragment(run_every=1.0)
def live_dashboard():
    state = ws_state["data"]

    rates = state.get("live_rates") or {}
    total = rates.get("total_mbps", 15)
    embb = rates.get("embb_mbps", 0)
    urllc = rates.get("urllc_mbps", 0)
    mmtc = rates.get("mmtc_mbps", 0)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total Capacity (Mbps)", f"{total} ")
    m2.metric("eMBB (Mbps)", f"{embb} ")
    m3.metric("uRLLC (Mbps)", f"{urllc} ")
    m4.metric("mMTC (Mbps)", f"{mmtc} ")

    chart_data = pd.DataFrame({
        "Slice": ["eMBB", "uRLLC", "mMTC"],
        "Bandwidth (Mbps)": [embb, urllc, mmtc],
    })
    fig = px.pie(
        chart_data, values="Bandwidth (Mbps)", names="Slice", hole=0.5,
        color="Slice",
        color_discrete_map={"eMBB": "#00CC96", "uRLLC": "#EF553B", "mMTC": "#636EFA"},
    )
    fig.update_layout(margin=dict(t=10, b=10, l=0, r=0), height=280,
                      paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, use_container_width=True)

    st.markdown("#### Active Connected Devices")
    flows = state.get("active_flows", [])
    if flows:
        df = pd.DataFrame(flows)
        df.rename(columns={"ip": "Device IP", "slice": "Assigned Slice"}, inplace=True)
        st.dataframe(df, use_container_width=True, hide_index=True)
    elif ws_state["connected"]:
        st.info("Connected. No active devices yet.")
    else:
        st.info("Waiting for data from Raspberry Pi...")


@st.fragment(run_every=1.0)
def agent_status():
    fut = st.session_state.pending
    if fut is None:
        return
    if fut.done():
        try:
            answer = fut.result()
            answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.DOTALL).strip()
        except Exception as e:
            answer = f"⚠️ Ollama Error: {e}"
        st.session_state.messages.append({"role": "assistant", "content": answer})
        st.session_state.pending = None
        st.rerun()
    else:
        with st.chat_message("assistant"):
            st.write("⏳ Agent is triangulating...")


def scroll_chat_to_bottom():
    # Zero-height iframe that scrolls the chat panel to the end marker
    components.html(
        """
        <script>
        setTimeout(() => {
            const el = window.parent.document.getElementById("chat-end");
            if (el) el.scrollIntoView({behavior: "auto", block: "end"});
        }, 150);
        </script>
        """,
        height=0,
    )


# --- LAYOUT ---
col1, col2 = st.columns([1.2, 1], gap="large")

# LEFT: independently scrollable
with col1:
    st.subheader("Live Network State")
    with st.container(height=PANEL_HEIGHT, border=True):
        live_dashboard()

# RIGHT: independently scrollable chat history + input pinned below it
with col2:
    st.subheader("Agent Copilot")
    chat_box = st.container(height=PANEL_HEIGHT - 70, border=True)
    with chat_box:
        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                st.write(msg["content"])
        agent_status()
        st.markdown('<div id="chat-end"></div>', unsafe_allow_html=True)

    busy = st.session_state.pending is not None
    if prompt := st.chat_input("Ask the agent...", disabled=busy):
        history = list(st.session_state.messages)
        st.session_state.messages.append({"role": "user", "content": prompt})
        st.session_state.pending = executor.submit(chat, prompt, history)
        st.rerun()

scroll_chat_to_bottom()