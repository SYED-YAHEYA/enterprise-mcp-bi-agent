import os
from typing import Annotated, TypedDict, List
from langchain_core.messages import BaseMessage, SystemMessage, HumanMessage, AIMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from agent.schemas import AnalyticsReport

MAX_REASONING_STEPS = 5

SYSTEM_PROMPT = """You are an Enterprise Autonomous BI & SQL Analyst Agent.
Follow this strict execution protocol:
1. Always call `inspect_database_schema` first if you do not yet know the exact table and column names.
2. If the user asks about a product capability or fuzzy concept, use `semantic_product_search` first.
3. Write clean, read-only PostgreSQL SELECT queries using `execute_readonly_sql`.
4. Never attempt INSERT, UPDATE, DELETE, DROP, or system table inspection.
5. Once you have sufficient data, stop calling tools and synthesize your findings clearly.
"""


class AnalystAgentState(TypedDict):
    messages: Annotated[List[BaseMessage], add_messages]
    step_count: int
    final_report: dict | None


def build_analyst_graph(mcp_tools: list, checkpointer: AsyncSqliteSaver):
    llm = ChatGoogleGenerativeAI(
        model=os.getenv("LLM_MODEL", "gemini-3.5-flash-lite"),
        temperature=0.0,
    )
    llm_with_tools = llm.bind_tools(mcp_tools)
    structured_llm = llm.with_structured_output(AnalyticsReport)

    async def reasoning_node(state: AnalystAgentState):
        current_step = state.get("step_count", 0)
        messages = [SystemMessage(content=SYSTEM_PROMPT)] + state["messages"]
        response = await llm_with_tools.ainvoke(messages)
        return {
            "messages": [response],
            "step_count": current_step + 1,
        }

    def route_after_reasoning(state: AnalystAgentState) -> str:
        last_message = state["messages"][-1]
        current_step = state.get("step_count", 0)

        if current_step >= MAX_REASONING_STEPS:
            return "synthesize"

        if isinstance(last_message, AIMessage) and last_message.tool_calls:
            return "tools"

        return "synthesize"

    async def synthesize_report_node(state: AnalystAgentState):
        synthesis_instruction = HumanMessage(
            content=(
                "Synthesize all gathered SQL and vector search results above into the required "
                "AnalyticsReport JSON schema. Include every SQL query you executed."
            )
        )
        messages = [SystemMessage(content=SYSTEM_PROMPT)] + state["messages"] + [synthesis_instruction]
        report: AnalyticsReport = await structured_llm.ainvoke(messages)
        return {
            "final_report": report.model_dump(),
            "messages": [AIMessage(content=report.executive_summary)],
        }

    tool_node = ToolNode(mcp_tools)

    workflow = StateGraph(AnalystAgentState)
    workflow.add_node("reason", reasoning_node)
    workflow.add_node("tools", tool_node)
    workflow.add_node("synthesize", synthesize_report_node)

    workflow.add_edge(START, "reason")
    workflow.add_conditional_edges(
        "reason",
        route_after_reasoning,
        {
            "tools": "tools",
            "synthesize": "synthesize",
        },
    )
    workflow.add_edge("tools", "reason")
    workflow.add_edge("synthesize", END)

    return workflow.compile(checkpointer=checkpointer)
