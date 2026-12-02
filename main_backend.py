import sys
import os
import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from backend.agent_core import VoiceBridgeAgent

app = FastAPI(title="VoiceBridge Backend Gateway", version="1.0.0")

class ChatRequest(BaseModel):
    message: str

class ChatResponse(BaseModel):
    response: str

@app.get("/arsenal")
def get_arsenal():
    try:
        agent = VoiceBridgeAgent()
        return [{"name": f"api_{t['method'].lower()}_{t['path'].replace('/', '_').strip('_')}", "description": t['description']} for t in agent.arsenal.tools]
    except Exception as e:
        return [{"name": "error_loading_arsenal", "description": str(e)}]

@app.post("/chat", response_model=ChatResponse)
def chat_endpoint(req: ChatRequest):
    try:
        agent = VoiceBridgeAgent()
        ans = agent.chat(req.message)
        return {"response": ans}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    print("[+] Backend Gateway starting on port 8001...", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=8001)
