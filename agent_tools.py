"""Agent Tools - Convert validated skill cards into executable tools for LangGraph agent."""
from typing import Dict, List, Any, Optional, Type
from dataclasses import dataclass
import json
import httpx
from pydantic import BaseModel, create_model
from langchain_core.tools import BaseTool, StructuredTool
from langchain_core.callbacks import CallbackManagerForToolRun

from models import SkillCard, AgentTool, APISpec, ValidationStatus
from database import get_db_session
from config import settings


@dataclass
class ToolExecutionResult:
    """Result of tool execution."""
    success: bool
    data: Any = None
    error: Optional[str] = None
    status_code: Optional[int] = None


class APIWrapper:
    """Wrapper for executing API calls based on skill card definitions."""

    def __init__(self, base_url: str):
        """Initialize with base URL."""
        self.base_url = base_url.rstrip('/')
        self.client = httpx.AsyncClient(timeout=60.0, follow_redirects=True)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.client.aclose()

    async def execute(
        self,
        path: str,
        method: str,
        parameters: Dict[str, Any],
        request_body: Optional[Dict[str, Any]] = None,
    ) -> ToolExecutionResult:
        """Execute an API call."""
        url = f"{self.base_url}{path}"
        method = method.upper()

        # Separate path, query, and header parameters
        path_params = {}
        query_params = {}
        header_params = {}

        for key, value in parameters.items():
            # This is a simplification - in reality we'd use the parameter definitions
            # For now, assume path params are in the path template
            if "{" + key + "}" in path:
                path_params[key] = value
            else:
                query_params[key] = value

        # Replace path parameters
        for key, value in path_params.items():
            path = path.replace("{" + key + "}", str(value))

        url = f"{self.base_url}{path}"

        try:
            if method == "GET":
                response = await self.client.get(url, params=query_params, headers=header_params)
            elif method == "POST":
                response = await self.client.post(url, params=query_params, json=request_body, headers=header_params)
            elif method == "PUT":
                response = await self.client.put(url, params=query_params, json=request_body, headers=header_params)
            elif method == "PATCH":
                response = await self.client.patch(url, params=query_params, json=request_body, headers=header_params)
            elif method == "DELETE":
                response = await self.client.delete(url, params=query_params, headers=header_params)
            else:
                return ToolExecutionResult(
                    success=False,
                    error=f"Unsupported HTTP method: {method}",
                )

            if response.status_code >= 400:
                return ToolExecutionResult(
                    success=False,
                    error=f"API error: {response.status_code} - {response.text}",
                    status_code=response.status_code,
                )

            try:
                data = response.json()
            except:
                data = response.text

            return ToolExecutionResult(
                success=True,
                data=data,
                status_code=response.status_code,
            )

        except httpx.TimeoutException:
            return ToolExecutionResult(
                success=False,
                error="Request timeout",
            )
        except httpx.ConnectError:
            return ToolExecutionResult(
                success=False,
                error=f"Cannot connect to {self.base_url}",
            )
        except Exception as e:
            return ToolExecutionResult(
                success=False,
                error=f"Execution error: {str(e)}",
            )


def create_parameter_model(parameters: List[Dict[str, Any]]) -> Type[BaseModel]:
    """Create a Pydantic model for tool parameters from parameter definitions."""
    fields = {}

    for param in parameters:
        name = param.get("name", "")
        param_in = param.get("in", "query")
        required = param.get("required", False)
        schema = param.get("schema", {})
        description = param.get("description", "")

        if not name:
            continue

        # Convert JSON schema to Python type
        field_type = _schema_to_type(schema)

        if not required:
            field_type = Optional[field_type]
            default = None
        else:
            default = ...

        fields[name] = (field_type, default)

    # Also add request_body field if needed
    return create_model("ToolParameters", **fields)


def _schema_to_type(schema: Dict[str, Any]) -> Any:
    """Convert JSON schema to Python type."""
    schema_type = schema.get("type", "string")
    format_ = schema.get("format", "")

    if schema_type == "string":
        if format_ == "date":
            from datetime import date
            return date
        elif format_ == "date-time":
            from datetime import datetime
            return datetime
        elif format_ == "email":
            return str
        return str
    elif schema_type == "integer":
        return int
    elif schema_type == "number":
        return float
    elif schema_type == "boolean":
        return bool
    elif schema_type == "array":
        items = schema.get("items", {})
        item_type = _schema_to_type(items)
        return List[item_type]
    elif schema_type == "object":
        return Dict[str, Any]
    else:
        return Any


class APITool(BaseTool):
    """LangChain tool for executing API calls."""

    def __init__(
        self,
        skill_card: SkillCard,
        agent_tool: AgentTool,
        api_wrapper: APIWrapper,
    ):
        """Initialize tool with skill card and API wrapper."""
        self.skill_card = skill_card
        self.agent_tool = agent_tool
        self.api_wrapper = api_wrapper

        # Create parameter model
        params = skill_card.parameters or []
        self.args_schema = create_parameter_model(params)

        super().__init__(
            name=agent_tool.tool_name,
            description=agent_tool.tool_description,
            args_schema=self.args_schema,
        )

    def _run(
        self,
        *args,
        run_manager: Optional[CallbackManagerForToolRun] = None,
        **kwargs,
    ) -> str:
        """Synchronous run - not implemented, use async."""
        raise NotImplementedError("Use async version")

    async def _arun(
        self,
        *args,
        run_manager: Optional[CallbackManagerForToolRun] = None,
        **kwargs,
    ) -> str:
        """Async run - execute the API call."""
        # Separate request body from parameters
        request_body = kwargs.pop("request_body", None)

        result = await self.api_wrapper.execute(
            path=self.skill_card.path,
            method=self.skill_card.method,
            parameters=kwargs,
            request_body=request_body,
        )

        if result.success:
            return json.dumps(result.data, indent=2)
        else:
            return f"Error: {result.error}"


def create_tools_from_agent_tools(agent_tools: List[AgentTool], base_url: str) -> List[BaseTool]:
    """Create LangChain tools from agent tools."""
    tools = []
    api_wrapper = APIWrapper(base_url)

    db = next(get_db_session())
    try:
        for agent_tool in agent_tools:
            skill_card = db.query(SkillCard).filter(SkillCard.id == agent_tool.skill_card_id).first()
            if skill_card and skill_card.validation_status.value == "success":
                tool = APITool(skill_card, agent_tool, api_wrapper)
                tools.append(tool)
        return tools
    finally:
        db.close()


def register_validated_tools(api_spec_id: int, base_url: Optional[str] = None) -> List[AgentTool]:
    """Register all validated skill cards as agent tools."""
    db = next(get_db_session())
    try:
        api_spec = db.query(APISpec).filter(APISpec.id == api_spec_id).first()
        if not api_spec:
            raise ValueError(f"API spec {api_spec_id} not found")

        # Use provided base_url or fall back to spec's base_url
        final_base_url = base_url or api_spec.base_url or "http://localhost:8000"

        # Get all validated skill cards
        skill_cards = db.query(SkillCard).filter(
            SkillCard.api_spec_id == api_spec_id,
            SkillCard.validation_status == ValidationStatus.SUCCESS
        ).all()

        registered_tools = []
        tool_name_counter = {}
        for sc in skill_cards:
            # Create tool name from operation_id or path+method
            base_tool_name = sc.operation_id or f"{sc.method.lower()}_{sc.path.replace('/', '_').replace('{', '').replace('}', '')}"
            base_tool_name = base_tool_name.replace("-", "_").replace(".", "_")

            # Handle duplicate tool names by adding a suffix
            if base_tool_name in tool_name_counter:
                tool_name_counter[base_tool_name] += 1
                tool_name = f"{base_tool_name}_{tool_name_counter[base_tool_name]}"
            else:
                tool_name_counter[base_tool_name] = 0
                tool_name = base_tool_name

            # Check if already registered by skill_card_id
            existing = db.query(AgentTool).filter(AgentTool.skill_card_id == sc.id).first()
            if existing:
                continue

            # Create description
            tool_description = sc.summary or sc.description[:200] if sc.description else f"{sc.method} {sc.path}"

            agent_tool = AgentTool(
                skill_card_id=sc.id,
                tool_name=tool_name,
                tool_description=tool_description,
                endpoint_path=sc.path,
                http_method=sc.method,
                base_url=final_base_url,
                parameters_schema=sc.parameters,
                request_schema=sc.request_body,
                response_schema=sc.responses,
            )

            db.add(agent_tool)
            registered_tools.append(agent_tool)

        db.commit()
        for tool in registered_tools:
            db.refresh(tool)

        return registered_tools
    finally:
        db.close()