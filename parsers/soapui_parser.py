"""SoapUI project XML parser."""
import xml.etree.ElementTree as ET
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field


@dataclass
class SoapUIParameter:
    """Represents a SoapUI parameter."""
    name: str
    value: str
    style: str  # QUERY, TEMPLATE, HEADER
    description: str = ""
    default: str = ""


@dataclass
class SoapUIMethod:
    """Represents a SoapUI method (endpoint)."""
    name: str
    method: str  # GET, POST, etc.
    path: str
    description: str = ""
    parameters: List[SoapUIParameter] = field(default_factory=list)
    request_body: Optional[str] = None
    request_media_type: str = "application/json"
    endpoint: str = ""


@dataclass
class SoapUIResource:
    """Represents a SoapUI resource (path)."""
    name: str
    path: str
    parameters: List[SoapUIParameter] = field(default_factory=list)
    methods: List[SoapUIMethod] = field(default_factory=list)


class SoapUIParser:
    """Parse SoapUI project XML files."""

    def __init__(self, content: str):
        """Initialize parser with SoapUI XML content."""
        self.raw_content = content
        self.root = ET.fromstring(content)
        self.ns = {"con": "http://eviware.com/soapui/config"}

    def get_interface(self) -> Optional[ET.Element]:
        """Get the REST service interface."""
        for interface in self.root.findall(".//con:interface", self.ns):
            if interface.get("{http://www.w3.org/2001/XMLSchema-instance}type") == "con:RestService":
                return interface
        return None

    def get_base_url(self) -> Optional[str]:
        """Extract base URL from endpoints."""
        interface = self.get_interface()
        if interface is not None:
            endpoints = interface.find("con:endpoints", self.ns)
            if endpoints is not None:
                for endpoint in endpoints.findall("con:endpoint", self.ns):
                    if endpoint.text:
                        return endpoint.text
        return None

    def get_interface_name(self) -> str:
        """Get interface name."""
        interface = self.get_interface()
        if interface is not None:
            return interface.get("name", "")
        return ""

    def get_interface_description(self) -> str:
        """Get interface description."""
        interface = self.get_interface()
        if interface is not None:
            desc = interface.find("con:description", self.ns)
            if desc is not None and desc.text:
                return desc.text
        return ""

    def parse_parameter(self, param_elem: ET.Element) -> SoapUIParameter:
        """Parse a parameter element."""
        name_elem = param_elem.find("con:name", self.ns)
        value_elem = param_elem.find("con:value", self.ns)
        style_elem = param_elem.find("con:style", self.ns)
        default_elem = param_elem.find("con:default", self.ns)
        desc_elem = param_elem.find("con:description", self.ns)

        return SoapUIParameter(
            name=name_elem.text if name_elem is not None else "",
            value=value_elem.text if value_elem is not None else "",
            style=style_elem.text if style_elem is not None else "QUERY",
            default=default_elem.text if default_elem is not None else "",
            description=desc_elem.text if desc_elem is not None else "",
        )

    def parse_method(self, method_elem: ET.Element, resource_path: str, resource_params: List[SoapUIParameter]) -> SoapUIMethod:
        """Parse a method element."""
        method_name = method_elem.get("name", "")
        http_method = method_elem.get("method", "GET")

        desc_elem = method_elem.find("con:description", self.ns)
        description = desc_elem.text if desc_elem is not None else ""

        # Parse parameters
        params = list(resource_params)  # Copy resource-level params
        params_elem = method_elem.find("con:parameters", self.ns)
        if params_elem is not None:
            for param in params_elem.findall("con:parameter", self.ns):
                params.append(self.parse_parameter(param))

        # Parse request body
        request_body = None
        request_media_type = "application/json"
        for repr_elem in method_elem.findall("con:representation", self.ns):
            if repr_elem.get("type") == "REQUEST":
                media_type_elem = repr_elem.find("con:mediaType", self.ns)
                if media_type_elem is not None:
                    request_media_type = media_type_elem.text or "application/json"

                request_elem = method_elem.find(".//con:request", self.ns)
                if request_elem is not None and request_elem.text:
                    request_body = request_elem.text.strip()

        # Get endpoint
        endpoint = ""
        for request in method_elem.findall("con:request", self.ns):
            endpoint_elem = request.find("con:endpoint", self.ns)
            if endpoint_elem is not None and endpoint_elem.text:
                endpoint = endpoint_elem.text
                break

        return SoapUIMethod(
            name=method_name,
            method=http_method,
            path=resource_path,
            description=description,
            parameters=params,
            request_body=request_body,
            request_media_type=request_media_type,
            endpoint=endpoint,
        )

    def parse_resource(self, resource_elem: ET.Element) -> SoapUIResource:
        """Parse a resource element."""
        name = resource_elem.get("name", "")
        path = resource_elem.get("path", "")

        # Parse resource-level parameters
        resource_params = []
        params_elem = resource_elem.find("con:parameters", self.ns)
        if params_elem is not None:
            for param in params_elem.findall("con:parameter", self.ns):
                resource_params.append(self.parse_parameter(param))

        # Parse methods
        methods = []
        for method_elem in resource_elem.findall("con:method", self.ns):
            methods.append(self.parse_method(method_elem, path, resource_params))

        return SoapUIResource(
            name=name,
            path=path,
            parameters=resource_params,
            methods=methods,
        )

    def parse_resources(self) -> List[SoapUIResource]:
        """Parse all resources from the interface."""
        resources = []
        interface = self.get_interface()
        if interface is None:
            return resources

        for resource_elem in interface.findall("con:resource", self.ns):
            resources.append(self.parse_resource(resource_elem))

        return resources

    def to_dict(self) -> Dict[str, Any]:
        """Convert parsed SoapUI project to dictionary representation."""
        resources = self.parse_resources()

        operations = []
        for resource in resources:
            for method in resource.methods:
                # Convert parameters to OpenAPI-like format
                parameters = []
                for p in method.parameters:
                    param = {
                        "name": p.name,
                        "in": "query" if p.style == "QUERY" else "path" if p.style == "TEMPLATE" else "header",
                        "required": p.style == "TEMPLATE",  # Path params are required
                        "schema": {"type": "string"},  # Default
                        "description": p.description,
                        "example": p.value if p.value else p.default,
                    }
                    parameters.append(param)

                # Parse request body schema if available
                request_body = None
                if method.request_body:
                    try:
                        import json
                        request_body = {
                            "description": "",
                            "required": True,
                            "schema": json.loads(method.request_body),
                        }
                    except:
                        request_body = {
                            "description": method.request_body or "",
                            "required": True,
                            "schema": {"type": "object"},
                        }

                operation = {
                    "path": method.path,
                    "method": method.method,
                    "operation_id": method.name,
                    "summary": "",
                    "description": method.description,
                    "parameters": parameters,
                    "request_body": request_body,
                    "responses": {
                        "200": {"description": "Success", "schema": {}},
                        "400": {"description": "Bad Request", "schema": {}},
                        "404": {"description": "Not Found", "schema": {}},
                    },
                    "tags": [],
                }
                operations.append(operation)

        return {
            "info": {
                "title": self.get_interface_name(),
                "description": self.get_interface_description(),
                "version": "1.0.0",
            },
            "base_url": self.get_base_url(),
            "operations": operations,
            "schemas": [],
        }