from typing import Dict, List

from fastapi import FastAPI
from pydantic import BaseModel

from agent import chat_full

app = FastAPI(title="Agent Chat Bridge")


class ChatRequest(BaseModel):
    message: str
    history: List[Dict[str, str]] = []


@app.post("/agent/chat")
def agent_chat(req: ChatRequest):
    try:
        out = chat_full(req.message, list(req.history))
    except Exception as e:
        return {"reply": f"⚠️ Ollama Error: {e}", "thinking": ""}
    # `reply` is already free of <think> blocks; `thinking` is shown in the dashboard's dropdown.
    return {"reply": out["reply"], "thinking": out["thinking"]}
