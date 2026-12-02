"""LangGraph Agent - Main agent that uses API tools for natural language queries."""
from typing import Dict, List, Any, Optional, Literal
from dataclasses import dataclass
import json

from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langchain_groq import ChatGroq
from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode
from langgraph.checkpoint.memory import MemorySaver

from config import settings
from agent_tools import create_tools_from_agent_tools, register_validated_tools, AgentTool
from models import AgentTool as AgentToolModel
from database import get_db_session


from typing import TypedDict

class AgentState(TypedDict):
    """State for the LangGraph agent."""
    messages: List[Any]
    api_spec_id: Optional[int]
    available_tools: List[BaseTool]
    tool_results: List[Dict[str, Any]]


class VoiceBridgeAgent:
    """Main agent for VoiceBridge that processes natural language queries using API tools."""

    def __init__(self, api_spec_id: int, base_url: Optional[str] = None):
        """Initialize agent with API spec ID."""
        self.api_spec_id = api_spec_id
        self.base_url = base_url
        self.llm = self._create_llm()
        self.tools = []
        self.agent_tools = []
        self.graph = None

    def _create_llm(self) -> ChatGroq:
        """Create Groq LLM instance."""
        return ChatGroq(
            groq_api_key=settings.api_key,
            model_name=settings.llm_model,
            temperature=settings.llm_temperature,
        )

    def initialize(self) -> None:
        """Initialize agent by registering tools and building graph."""
        # Register validated tools
        self.agent_tools = register_validated_tools(self.api_spec_id, self.base_url)

        # Create LangChain tools
        self.tools = create_tools_from_agent_tools(self.agent_tools, self.base_url or "http://localhost:8000")

        # Build graph
        self.graph = self._build_graph()

    def _build_graph(self) -> StateGraph:
        """Build the LangGraph state graph."""
        # Create graph
        workflow = StateGraph(AgentState)

        # Add nodes
        workflow.add_node("agent", self._agent_node)
        workflow.add_node("tools", ToolNode(self.tools))

        # Add edges
        workflow.set_entry_point("agent")
        workflow.add_conditional_edges(
            "agent",
            self._should_continue,
            {
                "continue": "tools",
                "end": END,
            },
        )
        workflow.add_edge("tools", "agent")

        # Compile with memory
        memory = MemorySaver()
        return workflow.compile(checkpointer=memory)

    def _should_continue(self, state: AgentState) -> Literal["continue", "end"]:
        """Determine if we should continue to tools or end."""
        messages = state["messages"]
        last_message = messages[-1] if messages else None

        # If the last message has tool calls, continue to tools
        if hasattr(last_message, "tool_calls") and last_message.tool_calls:
            return "continue"

        return "end"

    async def _agent_node(self, state: AgentState) -> Dict[str, Any]:
        """Agent node - processes messages and decides on tool calls."""
        messages = state["messages"]

        # Add system message if not present
        if not messages or not isinstance(messages[0], SystemMessage):
            system_msg = self._get_system_message()
            messages = [system_msg] + messages

        # Bind tools to LLM
        llm_with_tools = self.llm.bind_tools(self.tools)

        # Get response
        response = await llm_with_tools.ainvoke(messages)

        return {"messages": [response]}

    def _get_system_message(self) -> SystemMessage:
        """Get system message for the agent."""
        tool_descriptions = []
        for tool in self.tools:
            tool_descriptions.append(f"- {tool.name}: {tool.description}")

        tools_text = "\n".join(tool_descriptions) if tool_descriptions else "No tools available"

        return SystemMessage(content=f"""You are VoiceBridge, an AI assistant that helps users query and manage expense/procurement data through API tools.

You have access to the following API tools:
{tools_text}

When users ask questions:
1. Understand what they're asking for
2. Determine which tool(s) to use
3. Call the appropriate tool(s) with the right parameters
4. Interpret the results and provide a clear, helpful response

Guidelines:
- Always use tools when users ask for data that requires API calls
- For listing/filtering expenses, use the get_expenses tool
- For adding expenses, use the add_expense tool
- For searching by item, use the search_expenses_by_item tool
- For category summaries, use the get_category_summary tool
- Be specific with parameters (dates in YYYY-MM-DD format, categories as specified)
- If a tool call fails, explain the error and ask for clarification
- Provide summaries and insights, not just raw data""")

    async def process_query(self, query: str, thread_id: str = "default") -> str:
        """Process a natural language query."""
        if not self.graph:
            self.initialize()

        # Prepare initial state
        initial_state = {
            "messages": [HumanMessage(content=query)],
            "api_spec_id": self.api_spec_id,
            "available_tools": self.tools,
            "tool_results": [],
        }

        # Run the graph
        config = {"configurable": {"thread_id": thread_id}}
        result = await self.graph.ainvoke(initial_state, config=config)

        # Get the final response
        messages = result.get("messages", [])
        if messages:
            last_message = messages[-1]
            if hasattr(last_message, "content"):
                return last_message.content

        return "I couldn't process that query. Please try again."

    def get_available_tools_info(self) -> List[Dict[str, Any]]:
        """Get information about available tools."""
        info = []
        for tool in self.tools:
            info.append({
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.args_schema.model_json_schema() if tool.args_schema else {},
            })
        return info


async def create_agent_for_api_spec(api_spec_id: int, base_url: Optional[str] = None) -> VoiceBridgeAgent:
    """Factory function to create and initialize an agent."""
    agent = VoiceBridgeAgent(api_spec_id, base_url)
    agent.initialize()
    return agent