# 🧠 pc_agent

Runs on the **laptop** (control plane).

- `agent.py`: LLM agent with 8 tools, tool-choice guard, CSV audit log and reasoning capture
- `api_server.py`: FastAPI on port 8000; runs actions on the Pi over SSH and keeps the rules registry
- `chat_server.py`: FastAPI bridge on port 8001 between the dashboard and the agent
- `ui.py`: legacy Streamlit UI (keep it here, since it imports `agent.py`)
