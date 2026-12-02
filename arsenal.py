import json
import requests
from typing import Dict, Any, List
from langchain_core.tools import Tool

class APIArsenal:
    def __init__(self, skill_card_url: str, base_api_url: str):
        self.skill_card_url = skill_card_url
        self.base_api_url = base_api_url
        self.skills = []
        self.tools = []
        self.load_skills()

    def load_skills(self):
        try:
            resp = requests.get(self.skill_card_url)
            resp.raise_for_status()
            data = resp.json()
            self.skills = data.get("skills", [])
            self.build_tools()
        except Exception as e:
            print(f"[!] Failed to load skill card: {e}")

    def execute_api_call(self, path: str, method: str = "GET", params: dict = None):
        url = f"{self.base_api_url}{path}"
        try:
            if method.upper() == "GET":
                resp = requests.get(url, params=params)
            elif method.upper() == "POST":
                resp = requests.post(url, json=params)
            else:
                return {"error": f"Unsupported method {method}"}
            return resp.json()
        except Exception as e:
            return {"error": str(e)}

    def build_tools(self) -> List[Tool]:
        tools = []
        for skill in self.skills:
            path = skill["path"]
            method = skill.get("method", "GET")
            summary = skill.get("summary", "API call")
            description = skill.get("description", summary)

            # Create a closure for execution
            def make_func(p=path, m=method):
                return lambda query_params="{}": self.execute_api_call(p, m, json.loads(query_params) if isinstance(query_params, str) else query_params)

            tool = Tool(
                name=f"api_{method.lower()}_{path.replace('/', '_').strip('_')}",
                description=f"{description}. Pass arguments as a JSON string or dict.",
                func=make_func()
            )
            tools.append(tool)
        self.tools = tools
        return tools

if __name__ == "__main__":
    arsenal = APIArsenal("http://127.0.0.1:8000/.skill-card", "http://127.0.0.1:8000")
    print(f"[+] Built {len(arsenal.tools)} tools from skill card:")
    for t in arsenal.tools:
        print(f"  - {t.name}: {t.description}")
