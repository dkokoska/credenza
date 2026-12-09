from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .agent_runtime import (
    delete_core_agent_thread,
    get_app_agent_spec,
    get_core_agent_thread,
    list_core_agent_threads,
    run_core_agent_chat,
)
from .agent_toolkits import register_builtin_app_agents
from .database import get_connection

router = APIRouter(prefix="/api/agents", tags=["agents"])


class AgentSamplePromptOut(BaseModel):
    id: str
    tag: str
    level: str
    title: str
    what_you_learn: str
    prompt: str


class AgentMetaResponse(BaseModel):
    app_id: str
    title: str
    subtitle: str
    accent: str
    tools: List[str]
    sample_prompts: List[AgentSamplePromptOut]


class AgentToolStepOut(BaseModel):
    tool: str
    status: str
    summary: str
    duration_ms: float


class AgentActionCardOut(BaseModel):
    id: str
    title: str
    subtitle: str = ""
    badge: str = ""
    meta: str = ""
    url: str = ""
    action_hash: str = ""


class AgentMessageOut(BaseModel):
    id: int
    thread_id: int
    role: str
    content: str
    tool_steps: List[AgentToolStepOut] = Field(default_factory=list)
    cards: List[AgentActionCardOut] = Field(default_factory=list)
    model: str = ""
    created_at: str


class AgentThreadSummaryOut(BaseModel):
    id: int
    app_id: str
    title: str
    message_count: int = 0
    created_at: str
    updated_at: str


class AgentThreadDetailOut(BaseModel):
    thread: AgentThreadSummaryOut
    messages: List[AgentMessageOut] = Field(default_factory=list)


class AgentChatRequest(BaseModel):
    message: str
    thread_id: Optional[int] = None
    context: Optional[Dict[str, Any]] = None


class AgentChatResponse(BaseModel):
    thread: AgentThreadSummaryOut
    message: AgentMessageOut
    mutated: bool = False


def _require_spec(app_id: str):
    register_builtin_app_agents()
    spec = get_app_agent_spec(app_id)
    if not spec:
        raise HTTPException(status_code=404, detail=f"Standard agent for '{app_id}' not found.")
    return spec


@router.get("/{app_id}/meta", response_model=AgentMetaResponse)
def get_agent_meta_route(app_id: str):
    spec = _require_spec(app_id)
    return {
        "app_id": spec.app_id,
        "title": spec.title,
        "subtitle": spec.subtitle,
        "accent": spec.accent,
        "tools": [str(t.get("name") or "") for t in spec.tools],
        "sample_prompts": [
            {
                "id": sp.id,
                "tag": sp.tag,
                "level": sp.level,
                "title": sp.title,
                "what_you_learn": sp.what_you_learn,
                "prompt": sp.prompt,
            }
            for sp in spec.sample_prompts
        ],
    }


@router.get("/{app_id}/threads", response_model=List[AgentThreadSummaryOut])
def list_agent_threads_route(app_id: str):
    spec = _require_spec(app_id)
    conn = get_connection()
    try:
        return list_core_agent_threads(conn, spec.app_id)
    finally:
        conn.close()


@router.get("/{app_id}/threads/{thread_id}", response_model=AgentThreadDetailOut)
def get_agent_thread_route(app_id: str, thread_id: int):
    spec = _require_spec(app_id)
    conn = get_connection()
    try:
        return get_core_agent_thread(conn, spec.app_id, thread_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        conn.close()


@router.delete("/{app_id}/threads/{thread_id}")
def delete_agent_thread_route(app_id: str, thread_id: int):
    spec = _require_spec(app_id)
    conn = get_connection()
    try:
        deleted = delete_core_agent_thread(conn, spec.app_id, thread_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Agent thread not found.")
        return {"deleted": True, "id": thread_id}
    finally:
        conn.close()


@router.post("/{app_id}/chat", response_model=AgentChatResponse)
def chat_with_agent_route(app_id: str, payload: AgentChatRequest):
    spec = _require_spec(app_id)
    conn = get_connection()
    try:
        return run_core_agent_chat(
            conn,
            app_id=spec.app_id,
            message=payload.message,
            thread_id=payload.thread_id,
            context=payload.context,
        )
    except ValueError as exc:
        msg = str(exc)
        raise HTTPException(status_code=404 if "not found" in msg.lower() else 400, detail=msg) from exc
    finally:
        conn.close()
