import os
import json
from groq import Groq
import requests

api_key = os.environ.get("API_KEY")
if not api_key:
    try:
        with open(r"C:\Users\skakr\Downloads\VoiceBridge\.env", "r") as f:
            for line in f:
                if line.startswith("API_KEY="):
                    api_key = line.strip().split("=", 1)[1]
    except Exception:
        pass

groq_client = Groq(api_key=api_key)

class DynamicAPIArsenal:
    def __init__(self, ingestion_hub_url="http://127.0.0.1:8002"):
        self.ingestion_hub_url = ingestion_hub_url
        self.tools = []
        self.load_tools()

    def load_tools(self):
        try:
            resp = requests.get(f"{self.ingestion_hub_url}/api/unified-arsenal")
            resp.raise_for_status()
            self.tools = resp.json()
        except Exception as e:
            print(f"[!] Failed to fetch unified arsenal: {e}")
            self.tools = []

    def execute_tool(self, tool_name: str, args: dict):
        # Match tool name to ingested API tool
        for t in self.tools:
            t_name = f"api_{t['method'].lower()}_{t['path'].replace('/', '_').strip('_')}"
            if t_name == tool_name:
                url = f"{t['base_url']}{t['path']}"
                try:
                    if t['method'].upper() == "GET":
                        r = requests.get(url, params=args)
                    elif t['method'].upper() == "POST":
                        r = requests.post(url, json=args)
                    else:
                        return {"error": f"Method {t['method']} not supported"}
                    return r.json()
                except Exception as ex:
                    return {"error": str(ex)}
        return {"error": f"Tool {tool_name} not found"}

class VoiceBridgeAgent:
    def __init__(self):
        self.arsenal = DynamicAPIArsenal()

    def chat(self, user_query: str) -> str:
        tool_descriptions = "\n".join([
            f"- Name: api_{t['method'].lower()}_{t['path'].replace('/', '_').strip('_')}\n  Description: {t['description']}\n  Base URL: {t['base_url']}{t['path']}"
            for t in self.arsenal.tools
        ])

        system_prompt = f"""You are VoiceBridge Agent, an enterprise AI assistant with dynamically ingested API tools.
You have access to the following API tools:
{tool_descriptions}

When a user asks a question, determine if you need to call any of the API tools.
To call a tool, respond with a JSON block in this exact format:
{{
  "tool": "tool_name",
  "args": {{ ... }}
}}
If no tool is needed, just answer directly in natural language."""

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_query}
        ]

        try:
            response = groq_client.chat.completions.create(
                messages=messages,
                model="openai/gpt-oss-120b",
                temperature=0.0
            )
            content = response.choices[0].message.content.strip()

            if content.startswith("{") and "tool" in content:
                try:
                    tool_call = json.loads(content)
                    t_name = tool_call.get("tool")
                    t_args = tool_call.get("args", {})
                    print(f"[*] Executing dynamic tool {t_name} with args {t_args}")
                    tool_result = self.arsenal.execute_tool(t_name, t_args)

                    follow_up_messages = [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_query},
                        {"role": "assistant", "content": content},
                        {"role": "user", "content": f"Tool Execution Result: {json.dumps(tool_result)}. Now answer the user's question clearly."}
                    ]
                    final_resp = groq_client.chat.completions.create(
                        messages=follow_up_messages,
                        model="openai/gpt-oss-120b",
                        temperature=0.0
                    )
                    return final_resp.choices[0].message.content.strip()
                except Exception as ex:
                    print(f"[!] Error parsing tool call: {ex}")

            return content
        except Exception as e:
            return f"Error communicating with Groq: {e}"
