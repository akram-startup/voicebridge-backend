import sys
import os
import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Optional, Dict, Any, List
import requests
import yaml
import json

app = FastAPI(title="VoiceBridge Dynamic API Ingestion Hub", version="1.0.0")

INGESTED_APIS: Dict[str, Dict[str, Any]] = {}

class IngestRequest(BaseModel):
    api_id: str
    base_url: str
    skill_card_url: Optional[str] = None
    openapi_yaml_path: Optional[str] = None
    soapui_xml_path: Optional[str] = None


def fetch_skill_card(base_url: str, skill_card_url: Optional[str] = None) -> Optional[Dict]:
    """Try to fetch skill card from /.skill-card endpoint."""
    sc_url = skill_card_url or f"{base_url.rstrip('/')}/.skill-card"
    try:
        resp = requests.get(sc_url, timeout=5)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        print(f"[!] Failed to fetch skill card from {sc_url}: {e}")
        return None


def discover_skills_via_dummy_calls(base_url: str, paths: Optional[List[str]] = None) -> Optional[Dict]:
    """
    Discover skills by calling each endpoint with X-Skill-Discover header.
    If paths not provided, try common patterns.
    """
    # Default paths to try if not specified
    if paths is None:
        paths = [
            "/api/v1/procurement/expenses",
            "/api/v1/procurement/expenses/search-by-item",
            "/api/v1/procurement/expenses/{id}",
            "/api/v1/reports/category-summary",
        ]

    skills = []

    for path in paths:
        # Try GET with X-Skill-Discover
        try:
            test_path = path
            # Handle path parameters - use a dummy ID for {id} patterns
            if "{id}" in test_path:
                test_path = test_path.replace("{id}", "1")

            resp = requests.get(
                f"{base_url.rstrip('/')}{test_path}",
                headers={"X-Skill-Discover": "true"},
                timeout=5
            )
            if resp.status_code == 200:
                data = resp.json()
                # Check if response contains skill info (dict with skill fields)
                if isinstance(data, dict) and ("summary" in data or "description" in data):
                    skills.append(data)
                    continue
        except Exception as e:
            print(f"[!] Skill discovery GET failed for {path}: {e}")

        # Try POST with X-Skill-Discover for endpoints that might support it
        try:
            test_path = path
            if "{id}" in test_path:
                test_path = test_path.replace("{id}", "1")

            resp = requests.post(
                f"{base_url.rstrip('/')}{test_path}",
                headers={"X-Skill-Discover": "true", "Content-Type": "application/json"},
                json={},
                timeout=5
            )
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, dict) and ("summary" in data or "description" in data):
                    skills.append(data)
                    continue
        except Exception as e:
            print(f"[!] Skill discovery POST failed for {path}: {e}")

    if skills:
        return {
            "api_name": "Discovered API",
            "version": "1.0.0",
            "description": "Skills discovered via dummy call trigger (X-Skill-Discover header)",
            "skills": skills
        }
    return None


def generate_skills_from_openapi(yaml_path: str) -> Optional[Dict]:
    """Generate skill card from OpenAPI YAML spec."""
    try:
        with open(yaml_path, "r", encoding="utf-8") as f:
            spec = yaml.safe_load(f)

        skills = []
        paths = spec.get("paths", {})

        for path, path_item in paths.items():
            http_methods = ["get", "post", "put", "delete", "patch", "head", "options", "trace"]

            for method in http_methods:
                if method not in path_item:
                    continue

                op = path_item[method]

                # Parse parameters
                parameters = []
                all_params = path_item.get("parameters", []) + op.get("parameters", [])
                for p in all_params:
                    if "$ref" in p:
                        # Skip refs for now - would need full resolution
                        continue
                    parameters.append({
                        "name": p.get("name", ""),
                        "in": p.get("in", "query"),
                        "required": p.get("required", False),
                        "schema": p.get("schema", {}),
                        "description": p.get("description", ""),
                        "example": p.get("example"),
                    })

                # Parse request body
                request_body = None
                if "requestBody" in op:
                    content = op["requestBody"].get("content", {})
                    json_content = content.get("application/json", {})
                    schema = json_content.get("schema", {})
                    request_body = {
                        "description": op["requestBody"].get("description", ""),
                        "required": op["requestBody"].get("required", False),
                        "schema": schema,
                    }

                skills.append({
                    "path": path,
                    "method": method.upper(),
                    "operation_id": op.get("operationId"),
                    "summary": op.get("summary", ""),
                    "description": op.get("description", ""),
                    "parameters": parameters,
                    "request_body": request_body,
                    "responses": op.get("responses", {}),
                    "tags": op.get("tags", []),
                })

        if skills:
            info = spec.get("info", {})
            servers = spec.get("servers", [])
            base_url = servers[0].get("url") if servers else ""

            return {
                "api_name": info.get("title", "OpenAPI Imported API"),
                "version": info.get("version", "1.0.0"),
                "description": info.get("description", "Imported from OpenAPI specification"),
                "base_url": base_url,
                "skills": skills
            }
    except Exception as e:
        print(f"[!] Failed to generate skills from OpenAPI: {e}")

    return None


def generate_skills_from_soapui(xml_path: str) -> Optional[Dict]:
    """Generate skill card from SoapUI XML."""
    try:
        import xml.etree.ElementTree as ET

        tree = ET.parse(xml_path)
        root = tree.getroot()
        ns = {"con": "http://eviware.com/soapui/config"}

        # Find REST interface
        interface = None
        for intf in root.findall(".//con:interface", ns):
            if intf.get("{http://www.w3.org/2001/XMLSchema-instance}type") == "con:RestService":
                interface = intf
                break

        if interface is None:
            return None

        # Get base URL
        base_url = ""
        endpoints = interface.find("con:endpoints", ns)
        if endpoints is not None:
            for endpoint in endpoints.findall("con:endpoint", ns):
                if endpoint.text:
                    base_url = endpoint.text
                    break

        # Get interface name and description
        name = interface.get("name", "SoapUI Imported API")
        desc_elem = interface.find("con:description", ns)
        description = desc_elem.text if desc_elem is not None else "Imported from SoapUI project"

        skills = []

        for resource_elem in interface.findall("con:resource", ns):
            resource_path = resource_elem.get("path", "")

            # Resource-level parameters
            resource_params = []
            params_elem = resource_elem.find("con:parameters", ns)
            if params_elem is not None:
                for param in params_elem.findall("con:parameter", ns):
                    name_elem = param.find("con:name", ns)
                    style_elem = param.find("con:style", ns)
                    desc_elem = param.find("con:description", ns)
                    resource_params.append({
                        "name": name_elem.text if name_elem is not None else "",
                        "in": "query" if (style_elem.text if style_elem is not None else "QUERY") == "QUERY" else "path",
                        "required": (style_elem.text if style_elem is not None else "QUERY") == "TEMPLATE",
                        "schema": {"type": "string"},
                        "description": desc_elem.text if desc_elem is not None else "",
                    })

            for method_elem in resource_elem.findall("con:method", ns):
                method_name = method_elem.get("name", "")
                http_method = method_elem.get("method", "GET")

                desc_elem = method_elem.find("con:description", ns)
                description = desc_elem.text if desc_elem is not None else ""

                # Method-level parameters
                params = list(resource_params)
                m_params_elem = method_elem.find("con:parameters", ns)
                if m_params_elem is not None:
                    for param in m_params_elem.findall("con:parameter", ns):
                        name_elem = param.find("con:name", ns)
                        style_elem = param.find("con:style", ns)
                        desc_elem = param.find("con:description", ns)
                        params.append({
                            "name": name_elem.text if name_elem is not None else "",
                            "in": "query" if (style_elem.text if style_elem is not None else "QUERY") == "QUERY" else "path",
                            "required": (style_elem.text if style_elem is not None else "QUERY") == "TEMPLATE",
                            "schema": {"type": "string"},
                            "description": desc_elem.text if desc_elem is not None else "",
                        })

                skills.append({
                    "path": resource_path,
                    "method": http_method,
                    "operation_id": method_name,
                    "summary": "",
                    "description": description,
                    "parameters": params,
                    "request_body": None,
                    "responses": {
                        "200": {"description": "Success", "schema": {}},
                        "400": {"description": "Bad Request", "schema": {}},
                        "404": {"description": "Not Found", "schema": {}},
                    },
                    "tags": [],
                })

        if skills:
            return {
                "api_name": name,
                "version": "1.0.0",
                "description": description,
                "base_url": base_url,
                "skills": skills
            }
    except Exception as e:
        print(f"[!] Failed to generate skills from SoapUI: {e}")

    return None


def create_dummy_skill_card(base_url: str) -> Dict:
    """Create a minimal dummy skill card with generic placeholders."""
    # This is the last resort - generic placeholders
    return {
        "api_name": "Unknown API (Dummy Data)",
        "version": "1.0.0",
        "description": "No skill card, spec, or discovery available. Using generic placeholders.",
        "base_url": base_url,
        "skills": [
            {
                "path": "/api/unknown",
                "method": "GET",
                "summary": "Unknown endpoint",
                "description": "Endpoint for /api/unknown - no description available",
                "parameters": []
            }
        ]
    }


def resolve_skill_card_cascading(
    base_url: str,
    skill_card_url: Optional[str] = None,
    openapi_yaml_path: Optional[str] = None,
    soapui_xml_path: Optional[str] = None,
) -> Dict:
    """
    Cascading skill card resolution:
    1. Try /.skill-card endpoint
    2. Try skill discovery via X-Skill-Discover header on endpoints
    3. Try generating from OpenAPI YAML
    4. Try generating from SoapUI XML
    5. Fall back to dummy data
    """
    # Layer 1: Try /.skill-card
    print("[*] Layer 1: Trying /.skill-card endpoint...")
    skill_card = fetch_skill_card(base_url, skill_card_url)
    if skill_card:
        print("[+] Success: Got skill card from /.skill-card")
        skill_card["_source"] = "skill_card_endpoint"
        return skill_card

    # Layer 2: Try skill discovery via dummy calls
    print("[*] Layer 2: Trying skill discovery via X-Skill-Discover header...")
    # First, try to get paths from OpenAPI/SoapUI if available
    paths_to_try = None
    if openapi_yaml_path and os.path.exists(openapi_yaml_path):
        try:
            with open(openapi_yaml_path, "r") as f:
                spec = yaml.safe_load(f)
            paths_to_try = list(spec.get("paths", {}).keys())
        except:
            pass
    elif soapui_xml_path and os.path.exists(soapui_xml_path):
        try:
            import xml.etree.ElementTree as ET
            tree = ET.parse(soapui_xml_path)
            root = tree.getroot()
            ns = {"con": "http://eviware.com/soapui/config"}
            interface = None
            for intf in root.findall(".//con:interface", ns):
                if intf.get("{http://www.w3.org/2001/XMLSchema-instance}type") == "con:RestService":
                    interface = intf
                    break
            if interface is not None:
                paths_to_try = []
                for resource in interface.findall("con:resource", ns):
                    path = resource.get("path", "")
                    if path:
                        paths_to_try.append(path)
        except:
            pass

    skill_card = discover_skills_via_dummy_calls(base_url, paths_to_try)
    if skill_card:
        print("[+] Success: Discovered skills via dummy calls")
        skill_card["_source"] = "dummy_call_discovery"
        return skill_card

    # Layer 3: Try OpenAPI YAML
    if openapi_yaml_path and os.path.exists(openapi_yaml_path):
        print("[*] Layer 3: Trying OpenAPI YAML generation...")
        skill_card = generate_skills_from_openapi(openapi_yaml_path)
        if skill_card:
            print("[+] Success: Generated skills from OpenAPI")
            skill_card["_source"] = "openapi_yaml"
            return skill_card

    # Layer 4: Try SoapUI XML
    if soapui_xml_path and os.path.exists(soapui_xml_path):
        print("[*] Layer 4: Trying SoapUI XML generation...")
        skill_card = generate_skills_from_soapui(soapui_xml_path)
        if skill_card:
            print("[+] Success: Generated skills from SoapUI")
            skill_card["_source"] = "soapui_xml"
            return skill_card

    # Layer 5: Dummy data fallback
    print("[*] Layer 5: Falling back to dummy data...")
    skill_card = create_dummy_skill_card(base_url)
    skill_card["_source"] = "dummy_fallback"
    return skill_card


@app.post("/api/ingest")
def ingest_api(req: IngestRequest):
    try:
        skill_card = resolve_skill_card_cascading(
            base_url=req.base_url,
            skill_card_url=req.skill_card_url,
            openapi_yaml_path=req.openapi_yaml_path,
            soapui_xml_path=req.soapui_xml_path,
        )

        spec = {}
        if req.openapi_yaml_path and os.path.exists(req.openapi_yaml_path):
            with open(req.openapi_yaml_path, "r", encoding="utf-8") as f:
                spec = yaml.safe_load(f)
        elif req.soapui_xml_path and os.path.exists(req.soapui_xml_path):
            # Could parse SoapUI here too
            pass

        INGESTED_APIS[req.api_id] = {
            "api_id": req.api_id,
            "base_url": req.base_url,
            "skill_card_url": req.skill_card_url or f"{req.base_url.rstrip('/')}/.skill-card",
            "skill_card": skill_card,
            "spec": spec,
            "skill_source": skill_card.get("_source", "unknown")
        }

        return {
            "status": "success",
            "message": f"Successfully ingested API '{req.api_id}' into VoiceBridge arsenal!",
            "skills_absorbed": len(skill_card.get("skills", [])),
            "skill_source": skill_card.get("_source", "unknown")
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/ingested")
def list_ingested_apis():
    return list(INGESTED_APIS.values())


@app.get("/api/unified-arsenal")
def get_unified_arsenal():
    all_tools = []
    for api_id, data in INGESTED_APIS.items():
        card = data.get("skill_card", {})
        for skill in card.get("skills", []):
            all_tools.append({
                "api_id": api_id,
                "base_url": data["base_url"],
                "path": skill.get("path"),
                "method": skill.get("method", "GET"),
                "summary": skill.get("summary"),
                "description": skill.get("description"),
                "parameters": skill.get("parameters", []),
                "skill_source": data.get("skill_source", "unknown")
            })
    return all_tools


@app.get("/api/health")
async def health_check():
    return {"status": "healthy", "service": "VoiceBridge Ingestion Hub"}


if __name__ == "__main__":
    print("[+] Ingestion Hub starting on port 8002...", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=8002)