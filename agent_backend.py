"""
Core agent logic shared by the Flask backend and the notebook.

How it fits together:
1. Tools are plain Python functions marked with `@tool`. The docstring tells
   the model what the tool does, so keep it short and clear.
2. `build_agent` gives the model, the tools and a system prompt to LangChain's
   `create_agent`, which runs the loop: the model picks a tool, the tool runs,
   the result goes back to the model, and so on until it writes an answer.
3. `run_agent` turns the chat history into messages, runs the agent once and
   returns the final reply plus the tool calls it made along the way.

The OpenAI API key comes from the request (the UI sends it) or from the
`OPENAI_API_KEY` environment variable, which can be set in a `.env` file.
Never put a real key in the code.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Iterable, List, Optional

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.tools import tool
from langchain_openai import ChatOpenAI

# Read variables such as OPENAI_API_KEY from a `.env` file, if there is one.
load_dotenv()

# The model to use. Change it here or set OPENAI_MODEL in your `.env` file.
MODEL_NAME = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

# Safety limit on how many steps one request may take. Each tool call uses
# about two steps (the model asks, the tool answers), so 12 allows roughly
# five tool calls before the agent stops with an error.
MAX_STEPS = 12


# --- Tools -----------------------------------------------------------------

@tool
def echo_tool(text: str) -> str:
    """Return the input text unchanged. Useful for checking that tools work."""
    return text


@tool
def research_tool(query: str) -> str:
    """Search the web with DuckDuckGo and return the top three results."""
    try:
        from ddgs import DDGS
    except ModuleNotFoundError:
        return "Web search unavailable: install the 'ddgs' package."

    try:
        results = DDGS().text(query, max_results=3)
    except Exception as exc:  # network errors, rate limits, etc.
        return f"Web search failed: {exc}"

    if not results:
        return "No results found."

    lines = []
    for item in results:
        title = item.get("title") or "Untitled result"
        link = item.get("href") or ""
        snippet = (item.get("body") or "").replace("\n", " ").strip()[:180]
        lines.append(f"- {title} ({link}): {snippet}")
    return "\n".join(lines)


# Add your own tools to this list.
TOOLS = [echo_tool, research_tool]


# --- Agent -----------------------------------------------------------------

def resolve_api_key(explicit: Optional[str] = None) -> str:
    """Use the key passed in (from the UI) or fall back to OPENAI_API_KEY."""
    key = (explicit or os.getenv("OPENAI_API_KEY") or "").strip()
    if not key:
        raise RuntimeError(
            "Missing OpenAI API key. Enter it in the UI or set OPENAI_API_KEY."
        )
    return key


def build_system_prompt(tools: Iterable[Any]) -> str:
    """Write the instructions the model sees before every conversation."""
    tool_lines = "\n".join(f"- {t.name}: {t.description}" for t in tools)
    return (
        "You are a helpful assistant that plans tasks and uses tools when needed.\n"
        "Use a tool only when it helps answer the request.\n\n"
        f"Available tools:\n{tool_lines}\n\n"
        "Finish with a short, clear answer for the user."
    )


def build_llm(api_key: str) -> ChatOpenAI:
    """Create the chat model."""
    return ChatOpenAI(model=MODEL_NAME, temperature=0.1, api_key=api_key)


def build_agent(api_key: str):
    """Create the agent: a model, its tools and its system prompt."""
    return create_agent(
        model=build_llm(api_key),
        tools=TOOLS,
        system_prompt=build_system_prompt(TOOLS),
    )


def history_to_messages(
    history: Optional[Iterable[Dict[str, str]]], message: str
) -> List[Dict[str, str]]:
    """Turn the chat history plus the new message into a list of messages.

    The UI sends history items like {"role": "user" or "agent", "content": ...}.
    Chat models expect the roles "user" and "assistant".
    """
    messages = []
    for item in history or []:
        content = (item.get("content") or "").strip()
        if not content:
            continue
        role = "user" if item.get("role") == "user" else "assistant"
        messages.append({"role": role, "content": content})

    # The UI already includes the new message at the end of the history.
    # Only add it if it is not there yet.
    message = (message or "").strip()
    if not messages or messages[-1] != {"role": "user", "content": message}:
        messages.append({"role": "user", "content": message})
    return messages


def run_agent(
    message: str,
    history: Optional[Iterable[Dict[str, str]]] = None,
    *,
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Run the agent once and return the reply and the tool calls it made."""
    agent = build_agent(resolve_api_key(api_key))
    result = agent.invoke(
        {"messages": history_to_messages(history, message)},
        config={"recursion_limit": MAX_STEPS},
    )

    # The agent returns the whole conversation. The last message is the answer.
    all_messages = result["messages"]
    reply = all_messages[-1].text.strip() or "(no output returned)"

    # Collect the tool calls and their results so you can see what happened.
    steps = [
        {"tool": m.name, "result": m.content}
        for m in all_messages
        if m.type == "tool"
    ]
    return {"reply": reply, "steps": steps, "messages": all_messages}


__all__ = [
    "TOOLS",
    "echo_tool",
    "research_tool",
    "build_system_prompt",
    "build_llm",
    "build_agent",
    "history_to_messages",
    "run_agent",
    "resolve_api_key",
]
