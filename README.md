# Agent Notebook (Flask)

This project provides a minimal Flask backend and a simple HTML UI to chat with a LangChain agent that can call small tools (echo, DuckDuckGo research). The UI is served by Flask and supports supplying your OpenAI API key directly in the page.

It uses LangChain 1.x and its `create_agent` function, so the agent code stays short enough to read in one sitting.

## Quick Start

Windows (PowerShell):

```
# 1) Open a terminal in the project folder (the folder containing `backend/app.py`)

# 2) Create & activate a virtual environment
python -m venv .venv
./.venv/Scripts/Activate

# 3) Install dependencies
pip install -r requirements.txt

# 4) (Optional) Set your OpenAI API key, or enter it in the UI later
$env:OPENAI_API_KEY = "sk-..."

# 5) Run the server
python backend/app.py

# Then open http://127.0.0.1:5000 in your browser
```

macOS/Linux (bash/zsh):

```
# 1) Open a terminal in the project folder (the folder containing `backend/app.py`)

# 2) Create & activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 3) Install dependencies
pip install -r requirements.txt

# 4) (Optional) Set your OpenAI API key, or enter it in the UI later
export OPENAI_API_KEY="sk-..."

# 5) Run the server
python3 backend/app.py

# Then open http://127.0.0.1:5000 in your browser
```

## Prerequisites

- Python 3.x installed and on your PATH
- An OpenAI API key (starts with `sk-...`)

## Setup

It's recommended to use a virtual environment.

Windows (PowerShell):

```
python -m venv .venv
./.venv/Scripts/Activate
```

macOS/Linux (bash/zsh):

```
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```
pip install -r requirements.txt
```

## Run

Open a terminal in the project root (the folder containing `backend/app.py`):

- Windows: Open PowerShell (Start menu → type "PowerShell") and `cd` to the project folder.
- macOS: Open Terminal (Applications → Utilities → Terminal) and `cd` to the project folder.
- Linux: Open your terminal emulator and `cd` to the project folder.

Start the Flask server:

```
python backend/app.py
```

If your system uses `python3` for Python 3, run:

```
python3 backend/app.py
```

Open the UI in your browser:

```
http://127.0.0.1:5000
```

## Provide Your OpenAI API Key

You have two options:

1) In the UI (recommended for quick use)

- Open `http://127.0.0.1:5000`
- Enter your OpenAI API key in the header field and click "Save Key"
- The key is stored locally in your browser (localStorage)

2) As an environment variable (for headless use)

Windows (PowerShell):

```
$env:OPENAI_API_KEY = "sk-..."; python backend/app.py
```

macOS/Linux (bash/zsh):

```
OPENAI_API_KEY="sk-..." python backend/app.py
```

If neither is provided, the backend raises a clear error when a chat request is sent.

Tip: You can create a `.env` file from the provided template and run with the environment variable set automatically:

```
# Windows (PowerShell)
Copy-Item .env.example .env
# macOS/Linux
cp .env.example .env
```

Then edit `.env` and set `OPENAI_API_KEY`. The backend loads `.env` automatically when it starts. You can also set `OPENAI_MODEL` there to try a different model (default: `gpt-4o-mini`).

## Project Layout

- `backend/app.py` — Flask app exposing `GET /` (serves UI), `GET /api/health`, and `POST /api/message` (streams NDJSON tokens).
- `agent_interface.html` — Frontend UI; includes an API key input saved to localStorage and sent to the backend per request.
- `agent_backend.py` — Agent logic: tools, the system prompt, the model, and a `run_agent(...)` helper. Start reading here.
- `Agent.ipynb` — Notebook that walks through the tools, the prompt and one agent run, plus a console chat.

## Add Your Own Tool

1. In `agent_backend.py`, write a function with the `@tool` decorator. Its docstring is what the model reads, so say clearly what it does.
2. Add the function to the `TOOLS` list.
3. Restart the server. The tool also appears in the system prompt automatically.

```python
@tool
def word_count(text: str) -> str:
    """Count the words in a piece of text."""
    return str(len(text.split()))

TOOLS = [echo_tool, research_tool, word_count]
```

## Troubleshooting

- "Missing OpenAI API key"
  - Enter your key at the top of the page and click "Save Key", or set `OPENAI_API_KEY` before starting the server.
- "ModuleNotFoundError" or "cannot import name ... from langchain.agents"
  - Run `pip install -r requirements.txt` inside your virtual environment. This project needs LangChain 1.x.
- "Recursion limit reached"
  - The agent hit its step limit (`MAX_STEPS` in `agent_backend.py`) before finishing, usually because it kept calling tools. Rephrase the request or raise the limit.
- Nothing loads at the UI
  - Confirm the server is running and visit `http://127.0.0.1:5000`.
  - Check `GET /api/health` in your browser or with `curl`.

## Notes

- The `/api/message` endpoint returns an NDJSON stream with events of types: `start`, `token`, `error`, and `done`.
- The reply is streamed word by word after the agent finishes, to keep the code simple. Tool calls are not streamed.
- The "Research" tool uses DuckDuckGo through the `ddgs` package. If it is not installed, the tool explains that web search is unavailable.
