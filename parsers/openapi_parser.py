"""OpenAPI/YAML specification parser."""
import yaml
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field


@dataclass
class ParsedParameter:
    """Represents an API parameter."""
    name: str
    in_: str  # query, path, header, cookie
    required: bool
    schema: Dict[str, Any]
    description: str = ""
    example: Any = None


@dataclass
class ParsedOperation:
    """Represents an API operation (method + path)."""
    path: str
    method: str
    operation_id: Optional[str] = None
    summary: str = ""
    description: str = ""
    parameters: List[ParsedParameter] = field(default_factory=list)
    request_body: Optional[Dict[str, Any]] = None
    responses: Dict[str, Any] = field(default_factory=dict)
    tags: List[str] = field(default_factory=list)
    security: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class ParsedSchema:
    """Represents a parsed schema component."""
    name: str
    schema: Dict[str, Any]


class OpenAPIParser:
    """Parse OpenAPI 3.x specifications (YAML/JSON)."""

    def __init__(self, content: str):
        """Initialize parser with OpenAPI content."""
        self.raw_content = content
        self.spec = yaml.safe_load(content)
        self._validate_spec()

    def _validate_spec(self) -> None:
        """Validate that the spec is a valid OpenAPI document."""
        if not self.spec:
            raise ValueError("Empty specification")
        if "openapi" not in self.spec and "swagger" not in self.spec:
            raise ValueError("Not a valid OpenAPI/Swagger specification")

    def get_base_url(self) -> Optional[str]:
        """Extract base URL from servers section."""
        servers = self.spec.get("servers", [])
        if servers:
            return servers[0].get("url")
        return None

    def get_info(self) -> Dict[str, Any]:
        """Get API info section."""
        return self.spec.get("info", {})

    def get_components(self) -> Dict[str, Any]:
        """Get components/schemas section."""
        return self.spec.get("components", {})

    def resolve_ref(self, ref: str) -> Any:
        """Resolve a $ref reference in the spec."""
        if not ref.startswith("#/"):
            return None

        parts = ref.split("/")[1:]  # Remove leading #
        current = self.spec
        for part in parts:
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                return None
        return current

    def parse_parameter(self, param: Dict[str, Any]) -> ParsedParameter:
        """Parse a parameter object."""
        schema = param.get("schema", {})
        if "$ref" in schema:
            schema = self.resolve_ref(schema["$ref"]) or {}

        return ParsedParameter(
            name=param.get("name", ""),
            in_=param.get("in", "query"),
            required=param.get("required", False),
            schema=schema,
            description=param.get("description", ""),
            example=param.get("example"),
        )

    def parse_request_body(self, request_body: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Parse request body object."""
        content = request_body.get("content", {})
        json_content = content.get("application/json", {})
        schema = json_content.get("schema", {})

        if "$ref" in schema:
            schema = self.resolve_ref(schema["$ref"]) or {}

        return {
            "description": request_body.get("description", ""),
            "required": request_body.get("required", False),
            "schema": schema,
        }

    def parse_responses(self, responses: Dict[str, Any]) -> Dict[str, Any]:
        """Parse responses object."""
        parsed = {}
        for status_code, response in responses.items():
            content = response.get("content", {})
            json_content = content.get("application/json", {})
            schema = json_content.get("schema", {})

            if "$ref" in schema:
                schema = self.resolve_ref(schema["$ref"]) or {}

            parsed[status_code] = {
                "description": response.get("description", ""),
                "schema": schema,
            }
        return parsed

    def parse_operations(self) -> List[ParsedOperation]:
        """Parse all operations from paths."""
        operations = []
        paths = self.spec.get("paths", {})

        for path, path_item in paths.items():
            # Skip non-HTTP method keys (like parameters, servers)
            http_methods = ["get", "post", "put", "delete", "patch", "head", "options", "trace"]

            for method in http_methods:
                if method not in path_item:
                    continue

                op = path_item[method]

                # Parse parameters (path-level + operation-level)
                all_params = []
                path_params = path_item.get("parameters", [])
                for p in path_params:
                    if "$ref" in p:
                        p = self.resolve_ref(p["$ref"]) or {}
                    all_params.append(self.parse_parameter(p))

                op_params = op.get("parameters", [])
                for p in op_params:
                    if "$ref" in p:
                        p = self.resolve_ref(p["$ref"]) or {}
                    all_params.append(self.parse_parameter(p))

                # Parse request body
                request_body = None
                if "requestBody" in op:
                    request_body = self.parse_request_body(op["requestBody"])

                # Parse responses
                responses = self.parse_responses(op.get("responses", {}))

                operation = ParsedOperation(
                    path=path,
                    method=method.upper(),
                    operation_id=op.get("operationId"),
                    summary=op.get("summary", ""),
                    description=op.get("description", ""),
                    parameters=all_params,
                    request_body=request_body,
                    responses=responses,
                    tags=op.get("tags", []),
                    security=op.get("security", []),
                )
                operations.append(operation)

        return operations

    def parse_schemas(self) -> List[ParsedSchema]:
        """Parse all schema components."""
        schemas = []
        components = self.get_components()
        for name, schema in components.get("schemas", {}).items():
            if "$ref" in schema:
                schema = self.resolve_ref(schema["$ref"]) or schema
            schemas.append(ParsedSchema(name=name, schema=schema))
        return schemas

    def to_dict(self) -> Dict[str, Any]:
        """Convert parsed spec to dictionary representation."""
        return {
            "info": self.get_info(),
            "base_url": self.get_base_url(),
            "operations": [
                {
                    "path": op.path,
                    "method": op.method,
                    "operation_id": op.operation_id,
                    "summary": op.summary,
                    "description": op.description,
                    "parameters": [
                        {
                            "name": p.name,
                            "in": p.in_,
                            "required": p.required,
                            "schema": p.schema,
                            "description": p.description,
                            "example": p.example,
                        }
                        for p in op.parameters
                    ],
                    "request_body": op.request_body,
                    "responses": op.responses,
                    "tags": op.tags,
                }
                for op in self.parse_operations()
            ],
            "schemas": [
                {"name": s.name, "schema": s.schema}
                for s in self.parse_schemas()
            ],
        }