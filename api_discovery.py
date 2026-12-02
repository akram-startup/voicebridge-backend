"""Autonomous API Discovery - Zero-cooperation capability detection."""
import asyncio
import httpx
from typing import Dict, List, Any, Optional, Set
from dataclasses import dataclass, field
from datetime import datetime
import json
import re
from urllib.parse import urljoin, urlparse


@dataclass
class DiscoveredEndpoint:
    """Represents a discovered API endpoint."""
    path: str
    method: str
    status_code: int
    response_sample: Any = None
    inferred_params: List[Dict[str, Any]] = field(default_factory=list)
    inferred_response_schema: Dict[str, Any] = field(default_factory=dict)
    description: str = ""
    summary: str = ""
    confidence: float = 0.0  # 0-1 confidence in discovery


@dataclass
class DiscoveredAPI:
    """Complete discovered API specification."""
    base_url: str
    title: str = "Discovered API"
    version: str = "1.0.0"
    description: str = "Auto-discovered API specification"
    endpoints: List[DiscoveredEndpoint] = field(default_factory=list)
    discovered_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    discovery_method: str = "autonomous"


class AutonomousAPIDiscovery:
    """Discover API capabilities with zero provider cooperation."""

    # Standard OpenAPI/Swagger spec locations
    SPEC_PATHS = [
        "/.well-known/openapi.json",
        "/openapi.json",
        "/swagger.json",
        "/api-docs",
        "/api/swagger.json",
        "/v1/openapi.json",
        "/v2/openapi.json",
        "/docs",
        "/api/docs",
        "/swagger",
        "/redoc",
    ]

    # Common REST resource patterns
    COMMON_RESOURCES = [
        "users", "items", "products", "orders", "expenses", "reports",
        "search", "customers", "invoices", "payments", "inventory",
        "accounts", "transactions", "categories", "tags", "files",
        "uploads", "downloads", "notifications", "settings", "config",
        "health", "status", "metrics", "logs", "events", "audit",
    ]

    # HTTP methods to test
    HTTP_METHODS = ["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"]

    # Safe methods that won't modify data
    SAFE_METHODS = ["GET", "HEAD", "OPTIONS"]

    def __init__(
        self,
        base_url: str,
        timeout: float = 10.0,
        max_concurrent: int = 10,
        auth_headers: Optional[Dict[str, str]] = None,
        llm_client=None,  # Optional LLM for description generation
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_concurrent = max_concurrent
        self.auth_headers = auth_headers or {}
        self.llm_client = llm_client
        self.client = httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            headers={**self.auth_headers, "User-Agent": "VoiceBridge-Discovery/1.0"},
        )
        self.discovered_endpoints: List[DiscoveredEndpoint] = []
        self.visited_paths: Set[str] = set()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.client.aclose()

    async def discover(self) -> DiscoveredAPI:
        """Run full autonomous discovery pipeline."""
        api = DiscoveredAPI(base_url=self.base_url)

        # Phase 1: Check for OpenAPI spec
        spec = await self._try_fetch_spec()
        if spec:
            return self._parse_openapi_spec(spec, api)

        # Phase 2: Crawl and probe
        await self._crawl_and_probe()

        # Phase 3: Analyze responses and infer schemas
        await self._analyze_responses()

        # Phase 4: Generate descriptions (with LLM if available)
        if self.llm_client:
            await self._generate_descriptions()

        api.endpoints = self.discovered_endpoints
        return api

    async def _try_fetch_spec(self) -> Optional[Dict]:
        """Try to fetch OpenAPI/Swagger spec from standard locations."""
        for path in self.SPEC_PATHS:
            try:
                url = urljoin(self.base_url + "/", path.lstrip("/"))
                resp = await self.client.get(url)
                if resp.status_code == 200:
                    content_type = resp.headers.get("content-type", "")
                    if "json" in content_type or "yaml" in content_type:
                        return resp.json() if "json" in content_type else self._parse_yaml(resp.text)
            except Exception:
                continue
        return None

    def _parse_yaml(self, content: str) -> Dict:
        import yaml
        return yaml.safe_load(content)

    def _parse_openapi_spec(self, spec: Dict, api: DiscoveredAPI) -> DiscoveredAPI:
        """Convert OpenAPI spec to DiscoveredAPI."""
        info = spec.get("info", {})
        api.title = info.get("title", "Discovered API")
        api.version = info.get("version", "1.0.0")
        api.description = info.get("description", "From OpenAPI spec")
        api.discovery_method = "openapi_spec"

        paths = spec.get("paths", {})
        for path, path_item in paths.items():
            for method in self.HTTP_METHODS:
                if method.lower() in path_item:
                    op = path_item[method.lower()]
                    endpoint = DiscoveredEndpoint(
                        path=path,
                        method=method.upper(),
                        status_code=200,
                        summary=op.get("summary", ""),
                        description=op.get("description", ""),
                        confidence=1.0,
                    )
                    # Parse parameters
                    for param in op.get("parameters", []):
                        endpoint.inferred_params.append({
                            "name": param.get("name"),
                            "in": param.get("in", "query"),
                            "required": param.get("required", False),
                            "schema": param.get("schema", {}),
                            "description": param.get("description", ""),
                        })
                    # Parse request body
                    if "requestBody" in op:
                        endpoint.inferred_params.append({
                            "name": "request_body",
                            "in": "body",
                            "required": op["requestBody"].get("required", False),
                            "schema": op["requestBody"].get("content", {}).get("application/json", {}).get("schema", {}),
                        })
                    # Parse responses
                    for status, resp in op.get("responses", {}).items():
                        if status.startswith("2"):
                            content = resp.get("content", {}).get("application/json", {})
                            if "schema" in content:
                                endpoint.inferred_response_schema = content["schema"]
                                break
                    self.discovered_endpoints.append(endpoint)
        return api

    async def _crawl_and_probe(self):
        """Crawl API and probe endpoints."""
        # Start with root and common paths
        seed_paths = ["/"] + [f"/{r}" for r in self.COMMON_RESOURCES]
        seed_paths += [f"/api/{r}" for r in self.COMMON_RESOURCES]
        seed_paths += [f"/v1/{r}" for r in self.COMMON_RESOURCES]

        semaphore = asyncio.Semaphore(self.max_concurrent)

        async def probe_path(path: str):
            async with semaphore:
                await self._probe_single_path(path)

        # Initial probe
        tasks = [probe_path(p) for p in seed_paths if p not in self.visited_paths]
        await asyncio.gather(*tasks, return_exceptions=True)

        # Follow links from successful responses (HATEOAS)
        await self._follow_links()

    async def _probe_single_path(self, path: str):
        """Probe a single path with all HTTP methods."""
        if path in self.visited_paths:
            return
        self.visited_paths.add(path)

        url = urljoin(self.base_url + "/", path.lstrip("/"))

        for method in self.HTTP_METHODS:
            try:
                if method in self.SAFE_METHODS:
                    resp = await self.client.request(method, url)
                else:
                    # For unsafe methods, try OPTIONS first
                    options_resp = await self.client.options(url)
                    allowed = options_resp.headers.get("Allow", "").upper()
                    if method not in allowed and "*" not in allowed:
                        continue
                    # Try with minimal body for POST/PUT/PATCH
                    resp = await self.client.request(method, url, json={})

                if resp.status_code < 500:  # Not a server error
                    endpoint = DiscoveredEndpoint(
                        path=path,
                        method=method,
                        status_code=resp.status_code,
                        confidence=0.7 if resp.status_code < 400 else 0.4,
                    )

                    # Capture response sample
                    try:
                        endpoint.response_sample = resp.json()
                    except Exception:
                        endpoint.response_sample = resp.text[:500]

                    # Infer query parameters from URL
                    endpoint.inferred_params = self._infer_query_params(url)

                    self.discovered_endpoints.append(endpoint)

            except httpx.TimeoutException:
                pass
            except Exception:
                pass

    def _infer_query_params(self, url: str) -> List[Dict]:
        """Extract query parameters from URL."""
        parsed = urlparse(url)
        params = []
        if parsed.query:
            for pair in parsed.query.split("&"):
                if "=" in pair:
                    name, value = pair.split("=", 1)
                    params.append({
                        "name": name,
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "example": value},
                        "description": f"Query parameter: {name}",
                    })
        return params

    async def _follow_links(self):
        """Follow HATEOAS links in responses."""
        for endpoint in self.discovered_endpoints:
            if not endpoint.response_sample:
                continue

            links = self._extract_links(endpoint.response_sample)
            for link in links:
                if link not in self.visited_paths and link.startswith("/"):
                    try:
                        await self._probe_single_path(link)
                    except Exception:
                        pass

    def _extract_links(self, data: Any, base_path: str = "") -> List[str]:
        """Extract URLs from JSON response (HATEOAS)."""
        links = []
        if isinstance(data, dict):
            for key, value in data.items():
                if key in ("href", "url", "link", "self", "next", "prev", "first", "last"):
                    if isinstance(value, str) and value.startswith("/"):
                        links.append(value)
                elif isinstance(value, (dict, list)):
                    links.extend(self._extract_links(value))
        elif isinstance(data, list):
            for item in data:
                links.extend(self._extract_links(item))
        return links

    async def _analyze_responses(self):
        """Analyze response samples to infer schemas."""
        for endpoint in self.discovered_endpoints:
            if endpoint.response_sample:
                endpoint.inferred_response_schema = self._infer_schema(endpoint.response_sample)

    def _infer_schema(self, sample: Any) -> Dict[str, Any]:
        """Infer JSON schema from example value."""
        if sample is None:
            return {"type": "null"}
        elif isinstance(sample, bool):
            return {"type": "boolean"}
        elif isinstance(sample, int):
            return {"type": "integer"}
        elif isinstance(sample, float):
            return {"type": "number"}
        elif isinstance(sample, str):
            fmt = self._detect_string_format(sample)
            return {"type": "string", "format": fmt} if fmt else {"type": "string"}
        elif isinstance(sample, list):
            if sample:
                return {"type": "array", "items": self._infer_schema(sample[0])}
            return {"type": "array", "items": {}}
        elif isinstance(sample, dict):
            properties = {}
            required = []
            for k, v in sample.items():
                properties[k] = self._infer_schema(v)
                # Heuristic: non-null values are likely required
                if v is not None:
                    required.append(k)
            schema = {"type": "object", "properties": properties}
            if required:
                schema["required"] = required
            return schema
        return {}

    def _detect_string_format(self, value: str) -> Optional[str]:
        """Detect common string formats."""
        patterns = {
            "date": r"^\d{4}-\d{2}-\d{2}$",
            "date-time": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}",
            "email": r"^[^@]+@[^@]+\.[^@]+$",
            "uuid": r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
            "uri": r"^https?://",
        }
        for fmt, pattern in patterns.items():
            if re.match(pattern, value):
                return fmt
        return None

    async def _generate_descriptions(self):
        """Use LLM to generate human-readable descriptions."""
        if not self.llm_client:
            return

        for endpoint in self.discovered_endpoints:
            try:
                prompt = f"""
                Analyze this API endpoint and generate a summary and description:

                Method: {endpoint.method}
                Path: {endpoint.path}
                Status: {endpoint.status_code}
                Parameters: {json.dumps(endpoint.inferred_params, indent=2)}
                Response Schema: {json.dumps(endpoint.inferred_response_schema, indent=2)}
                Response Sample: {json.dumps(endpoint.response_sample, indent=2)[:1000]}

                Return JSON with: summary (one line), description (2-3 sentences)
                """
                # This would call your LLM client
                # response = await self.llm_client.generate(prompt)
                # endpoint.summary = response.get("summary", "")
                # endpoint.description = response.get("description", "")
            except Exception:
                pass

    def to_skill_card(self) -> Dict[str, Any]:
        """Convert discovered API to skill card format."""
        skills = []
        for ep in self.discovered_endpoints:
            if ep.confidence >= 0.4:  # Only include reasonably confident discoveries
                skills.append({
                    "path": ep.path,
                    "method": ep.method,
                    "summary": ep.summary or f"{ep.method} {ep.path}",
                    "description": ep.description or f"Auto-discovered endpoint",
                    "parameters": [
                        p["name"] for p in ep.inferred_params
                        if p["in"] in ("query", "path")
                    ],
                    "request_body": any(p["in"] == "body" for p in ep.inferred_params),
                    "confidence": ep.confidence,
                    "status_code": ep.status_code,
                })

        return {
            "api_name": f"Discovered API ({self.base_url})",
            "version": "1.0.0",
            "description": "Auto-discovered via autonomous probing",
            "skills": skills,
            "_discovery_method": "autonomous",
            "_discovered_endpoints": len(skills),
        }


# Convenience function
async def discover_api(
    base_url: str,
    timeout: float = 10.0,
    auth_headers: Optional[Dict[str, str]] = None,
    llm_client=None,
) -> DiscoveredAPI:
    """High-level function to discover API capabilities."""
    async with AutonomousAPIDiscovery(base_url, timeout, auth_headers=auth_headers, llm_client=llm_client) as discoverer:
        return await discoverer.discover()