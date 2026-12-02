import os
import sys
import json
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from pydantic import BaseModel, Field
from langchain_core.messages import HumanMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from agent.guardrails import validate_user_prompt, SecurityViolationError
from agent.graph import build_analyst_graph

load_dotenv()

app_state = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    env_copy = os.environ.copy()
    env_copy["PYTHONPATH"] = os.getcwd()

    mcp_client = MultiServerMCPClient(
        {
            "enterprise_bi": {
                "command": sys.executable,
                "args": ["-m", "mcp_server.server"],
                "transport": "stdio",
                "env": env_copy,
            }
        }
    )

    tools = await mcp_client.get_tools()
    async with AsyncSqliteSaver.from_conn_string("checkpoints.db") as checkpointer:
        app_state["graph"] = build_analyst_graph(mcp_tools=tools, checkpointer=checkpointer)
        yield


app = FastAPI(
    title="MCP-Connected Autonomous Data & BI Analyst API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class AnalysisRequest(BaseModel):
    thread_id: str = Field(..., min_length=1)
    query: str = Field(..., min_length=3)


def format_sse(event_type: str, payload: dict) -> str:
    return f"event: {event_type}\ndata: {json.dumps(payload, default=str)}\n\n"


@app.get("/")
async def serve_dashboard():
    return FileResponse("index.html", headers={"Cache-Control": "no-store"})


@app.post("/api/v1/analyze/stream")
async def stream_analysis(request: AnalysisRequest):
    try:
        validate_user_prompt(request.query)
    except SecurityViolationError as sec_err:
        raise HTTPException(status_code=400, detail=str(sec_err))

    graph = app_state["graph"]
    config = {"configurable": {"thread_id": request.thread_id}}
    inputs = {
        "messages": [HumanMessage(content=request.query)],
        "step_count": 0,
        "final_report": None,
    }

    async def event_generator():
        yield format_sse("status", {"message": "Guardrails passed. Starting bounded ReAct loop..."})
        try:
            async for event in graph.astream_events(inputs, config=config, version="v2"):
                kind = event["event"]

                if kind == "on_tool_start":
                    yield format_sse(
                        "tool_start",
                        {
                            "tool": event["name"],
                            "input": event["data"].get("input"),
                        },
                    )

                elif kind == "on_tool_end":
                    yield format_sse(
                        "tool_end",
                        {
                            "tool": event["name"],
                            "output_preview": str(event["data"].get("output"))[:450],
                        },
                    )

                elif kind == "on_chain_end" and event["name"] == "synthesize":
                    output = event["data"].get("output", {})
                    if "final_report" in output and output["final_report"]:
                        yield format_sse("final_report", output["final_report"])
        except Exception as exc:
            yield format_sse("error", {"message": str(exc)})

        yield format_sse("done", {"thread_id": request.thread_id})

    return StreamingResponse(event_generator(), media_type="text/event-stream")
