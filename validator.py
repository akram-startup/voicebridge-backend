import os
import json
import yaml
import requests
from typing import Dict, Any, List

SPEC_PATH = r"C:\Users\skakr\Downloads\VoiceBridge\resources\Bob-Fruitlet-Expense.yml"
MOCK_API_BASE = "http://127.0.0.1:8000"

def load_openapi_spec(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

def fetch_skill_card(base_url: str) -> Dict[str, Any]:
    resp = requests.get(f"{base_url}/.skill-card")
    resp.raise_for_status()
    return resp.json()

def cross_validate(spec: Dict[str, Any], skill_card: Dict[str, Any]) -> Dict[str, Any]:
    spec_paths = spec.get("paths", {})
    card_skills = skill_card.get("skills", [])

    success_points = []
    failure_points = []

    # Map spec paths and methods
    spec_endpoints = set()
    for path, methods in spec_paths.items():
        for method in methods.keys():
            if method.lower() in ["get", "post", "put", "delete", "patch"]:
                spec_endpoints.add((path, method.upper()))

    card_endpoints = set()
    for skill in card_skills:
        path = skill.get("path")
        method = skill.get("method", "GET").upper()
        card_endpoints.add((path, method))

    # Check matching
    for ep in card_endpoints:
        if ep in spec_endpoints:
            success_points.append(f"Endpoint {ep[1]} {ep[0]} correctly documented in .skill-card.")
        else:
            failure_points.append(f"Endpoint {ep[1]} {ep[0]} present in skill card but missing or mismatched in OpenAPI spec.")

    for ep in spec_endpoints:
        if ep not in card_endpoints:
            failure_points.append(f"Endpoint {ep[1]} {ep[0]} present in OpenAPI spec but missing from .skill-card.")

    status = "SUCCESS" if not failure_points else "WARNING"
    return {
        "status": status,
        "success_points": success_points,
        "failure_points": failure_points,
        "validated_tools": card_skills
    }

if __name__ == "__main__":
    print("[*] Loading OpenAPI Spec...")
    spec = load_openapi_spec(SPEC_PATH)
    print(f"[*] Loaded spec: {spec.get('info', {}).get('title')}")

    print("[*] Fetching /.skill-card from live mock API...")
    try:
        skill_card = fetch_skill_card(MOCK_API_BASE)
        report = cross_validate(spec, skill_card)
        print("\n=== CROSS-VALIDATION REPORT ===")
        print(json.dumps(report, indent=2))

        # Save ledger report
        os.makedirs("backend/ledger", exist_ok=True)
        with open("backend/ledger/validation_report.json", "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
        print("\n[+] Report saved to backend/ledger/validation_report.json")
    except Exception as e:
        print(f"[!] Could not connect to API or validate: {e}")
        print("[*] Ensure mock_api.py is running on port 8000.")
