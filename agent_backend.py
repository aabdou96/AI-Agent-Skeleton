from __future__ import annotations

import asyncio
import contextvars
import os
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    from langchain.agents import AgentExecutor, create_tool_calling_agent
    from langchain_core.prompts import ChatPromptTemplate
    from langchain.tools import tool
    try:
        from langchain_openai import ChatOpenAI
    except ModuleNotFoundError:
        ChatOpenAI = None
except ModuleNotFoundError as exc:
    raise ModuleNotFoundError(
        "LangChain dependencies are missing. Install them before continuing."
    ) from exc

"""
Core agent logic shared by the Flask backend.

Public use notes:
- This code never hardcodes credentials. The OpenAI API key is supplied per
  request (preferred) or read from the environment via the variable
  `OPENAI_API_KEY`.
- Do not commit keys into source control. Use environment variables or provide
  the key at runtime from a secure store or UI.

How to obtain an OpenAI API key:
1. Visit https://platform.openai.com/ and sign in.
2. Open the API Keys page: https://platform.openai.com/account/api-keys
3. Click "Create new secret key" and copy the generated value (starts with
   `sk-...`). Store it securely.
4. Provide it to this app either:
   - As an environment variable `OPENAI_API_KEY`, or
   - Inline from the UI, which forwards it to the backend for the current
     request without persisting it in code.

Changes:
- Removed hardcoded fallback API key.
- Added support to supply the OpenAI API key per request (from UI or env).
- Added comments to clarify the main components and data flow.
"""


@tool
def echo_tool(text: str) -> str:
    """Simple demo tool: returns the input unchanged.

    The tool bookkeeping below uses a request-scoped context to limit calls
    and optionally cache a result so we can reference it later in the reply.
    """
    allowed, cached, cache = _prepare_tool_call("echo_tool")
    if not allowed:
        if cached is not None:
            return cached
        return text

    _store_tool_result("echo_tool", text, cache)
    return text



@tool
def research_tool(query: str) -> str:
    """Perform a DuckDuckGo search and report the top three hits."""
    allowed, cached, cache = _prepare_tool_call("research_tool")
    if not allowed:
        if cached:
            return cached
        return (
            "Research tool already used for this request. Start a new prompt if you "
            "need additional searches."
        )

    try:
        from langchain_community.utilities import DuckDuckGoSearchAPIWrapper
    except ModuleNotFoundError:
        message = (
            "Web search unavailable: install the optional 'langchain-community' "
            "package to enable DuckDuckGo lookups."
        )
        _store_tool_result("research_tool", message, cache)
        return message

    search = DuckDuckGoSearchAPIWrapper(max_results=3)
    try:
        results = search.results(query, max_results=3)
    except Exception as exc:  # pragma: no cover - network failure surface
        message = f"DuckDuckGo search failed: {exc}"
        _store_tool_result("research_tool", message, cache)
        return message

    if not results:
        message = "No results found."
        _store_tool_result("research_tool", message, cache)
        return message

    bullets = []
    for item in results[:3]:
        title = (item.get("title") or item.get("name") or "Untitled result").strip()
        link = (item.get("link") or item.get("url") or "").strip()
        snippet = (item.get("snippet") or item.get("body") or "").replace("\n", " ").strip()
        if len(snippet) > 180:
            snippet = snippet[:177] + "..."
        if link:
            bullets.append(f"- {title} - {link} - {snippet}")
        else:
            bullets.append(f"- {title} - {snippet}")

    message = "".join(bullets)
    _store_tool_result("research_tool", message, cache)
    return message

def resolve_api_key(explicit: Optional[str] = None, env_var: str = "OPENAI_API_KEY") -> str:
    """Resolve the OpenAI API key.

    Priority:
    1) Explicit key provided by the caller (e.g., from the UI payload)
    2) Environment variable `OPENAI_API_KEY`

    How to set the environment variable:
    - Windows (PowerShell): `$env:OPENAI_API_KEY = "sk-..."`
    - macOS/Linux (bash): `export OPENAI_API_KEY="sk-..."`

    Obtain a key from OpenAI: https://platform.openai.com/account/api-keys

    Raises a RuntimeError if no key is available.
    """
    if explicit and explicit.strip():
        return explicit.strip()
    value = (os.getenv(env_var) or "").strip()
    if value:
        return value
    raise RuntimeError(
        "Missing OpenAI API key. Provide it in the request or set OPENAI_API_KEY."
    )


def build_llm(api_key: str) -> ChatOpenAI:
    """Create the chat model bound to a specific API key."""
    if ChatOpenAI is None:
        raise RuntimeError("Install langchain-openai or substitute your ChatModel provider.")
    return ChatOpenAI(model="gpt-4o-mini", temperature=0.1, api_key=api_key)


def build_system_prompt(registered_tools: Iterable[Any]) -> str:
    """Build the system prompt, listing available tools."""
    descriptions = [
        f"- {tool.name}: {tool.description}"
        for tool in registered_tools
    ]
    return ("You are a helpful operator that plans tasks and delegates to tools when needed."
        "Follow the Thought -> Action -> Observation loop and justify each decision."
        "Available tools:"+ "".join(descriptions)+ "Return a concise, user-facing answer after using the appropriate tools."
        )


def get_tools() -> List[Any]:
    """Register tools the agent can call."""
    return [echo_tool, research_tool]


def get_prompt() -> ChatPromptTemplate:
    """Create the prompt template consumed by the tool-calling agent."""
    tools = get_tools()
    return ChatPromptTemplate.from_messages(
        [
            ("system", build_system_prompt(tools)),
            ("placeholder", "{agent_scratchpad}"),
            ("human", "{input}"),
        ]
    )




_TOOL_CONTEXT: contextvars.ContextVar[Optional[Dict[str, Dict[str, Any]]]] = contextvars.ContextVar(
    "_tool_context", default=None)


def _prepare_tool_call(name: str) -> Tuple[bool, Optional[str], Optional[Dict[str, str]]]:
    """Per-request limiter and cache for tool calls."""
    ctx = _TOOL_CONTEXT.get()
    if ctx is None:
        return True, None, None
    counts = ctx.setdefault("counts", {})
    cache = ctx.setdefault("cache", {})
    count = counts.get(name, 0)
    if count >= 1:
        return False, cache.get(name), None
    counts[name] = count + 1
    return True, None, cache


def _store_tool_result(name: str, result: str, cache: Optional[Dict[str, str]]) -> None:
    if cache is None:
        return
    cache[name] = result
_AGENT_EXECUTOR: Optional[AgentExecutor] = None  # retained for backward-compat but not used with per-request keys


def build_agent_executor(api_key: str) -> AgentExecutor:
    """Create an AgentExecutor bound to a specific API key."""
    tools = get_tools()
    prompt = get_prompt()
    llm = build_llm(api_key)
    agent = create_tool_calling_agent(llm, tools, prompt)
    return AgentExecutor(agent=agent, tools=tools, verbose=True, return_intermediate_steps=True)


def get_agent_executor() -> AgentExecutor:  # pragma: no cover - legacy helper
    """Legacy executor builder using env var. Prefer per-request builders."""
    return build_agent_executor(resolve_api_key())


def _history_to_prompt(history: Optional[Iterable[Dict[str, str]]], message: str) -> str:
    """Flatten chat history and the new message into a single prompt string."""
    normalized_message = (message or "").strip()
    history_list = list(history or [])

    if history_list:
        last = history_list[-1]
        last_role = (last.get("role") or "user").lower()
        last_content = (last.get("content") or "").strip()
        if last_role == "user" and last_content == normalized_message:
            history_list = history_list[:-1]

    conversation_lines: List[str] = []
    for item in history_list:
        role = (item.get("role") or "user").lower()
        content = (item.get("content") or "").strip()
        if not content:
            continue
        label = "User" if role == "user" else "Assistant"
        conversation_lines.append(f"{label}: {content}")

    if conversation_lines:
        history_block = "\n".join(conversation_lines)
        return (
            "Conversation so far:\n"
            f"{history_block}\n\n"
            f"Current user request: {normalized_message}"
        )
    return f"Current user request: {normalized_message}"

def run_agent(message: str, history: Optional[Iterable[Dict[str, str]]] = None, *, api_key: Optional[str] = None) -> Dict[str, Any]:
    """Run the agent once and return the reply plus intermediate steps.

    The API key can be supplied explicitly (preferred when coming from the UI)
    or resolved from the environment if not provided.
    """
    resolved_key = resolve_api_key(api_key)
    executor = build_agent_executor(resolved_key)
    prompt_input = _history_to_prompt(history, message)
    token = _TOOL_CONTEXT.set({"counts": {}, "cache": {}})
    try:
        result = executor.invoke({"input": prompt_input})
    finally:
        _TOOL_CONTEXT.reset(token)
    reply = (
        result.get("output")
        or result.get("answer")
        or result.get("response")
        or ""
    )
    reply = (reply or "").strip() or "(no output returned)"
    intermediate = result.get("intermediate_steps", [])
    return {
        "reply": reply,
        "raw": result,
        "intermediate_steps": intermediate,
    }
def run_agent_async(message: str, history: Optional[Iterable[Dict[str, str]]] = None, *, api_key: Optional[str] = None) -> Any:
    loop = asyncio.get_event_loop()
    return loop.run_in_executor(None, run_agent, message, history, api_key)


__all__ = [
    "AgentExecutor",
    "ChatPromptTemplate",
    "ChatOpenAI",
    "echo_tool",
    "research_tool",
    "get_tools",
    "get_prompt",
    "build_system_prompt",
    "build_agent_executor",
    "get_agent_executor",
    "run_agent",
    "resolve_api_key",
    "build_llm",
]





