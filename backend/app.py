from __future__ import annotations

"""
Flask backend that exposes a simple chat endpoint invoking the shared agent
logic in `agent_backend`.

Credentials and public use:
- Do not hardcode secrets (API keys) in code or config tracked by git.
- The OpenAI API key can be provided per request from the UI or via the
  environment variable `OPENAI_API_KEY`.
- To obtain a key, sign in at https://platform.openai.com/ and create a new
  secret at https://platform.openai.com/account/api-keys (value begins with
  `sk-...`). Set it as an environment variable or enter it in the UI.
"""

import json
import os
import sys
from typing import Any, Dict, Generator, Iterable, Optional

from flask import Flask, Response, jsonify, request, send_file, stream_with_context

# Ensure project root is on sys.path so we can import modules next to this folder
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.abspath(os.path.join(_HERE, os.pardir))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# Reuse the existing agent logic (lives in project root)
from agent_backend import run_agent


def create_app() -> Flask:
    app = Flask(__name__)

    @app.get("/")
    def serve_ui() -> Any:
        # Serve the existing HTML UI from the project root
        here = os.path.dirname(os.path.abspath(__file__))
        html_path = os.path.abspath(os.path.join(here, "..", "agent_interface.html"))
        return send_file(html_path)

    @app.get("/api/health")
    def health() -> Any:
        return jsonify({"status": "ok"})

    @app.post("/api/message")
    def message_stream() -> Response:
        # Read the message payload from the client. The OpenAI API key can be
        # supplied inline as `openai_api_key` or picked up from the environment
        # by the agent module if omitted.
        payload: Optional[Dict[str, Any]] = request.get_json(silent=True) or {}
        message: str = (payload.get("message") or "").strip()
        history: Optional[Iterable[Dict[str, str]]] = payload.get("history")
        api_key: str = (payload.get("openai_api_key") or "").strip()

        def ndjson_line(obj: Dict[str, Any]) -> str:
            return json.dumps(obj, ensure_ascii=False) + "\n"

        def generator() -> Generator[str, None, None]:
            # Always start with a start event so the client can set up streaming state
            yield ndjson_line({"type": "start"})

            if not message:
                yield ndjson_line({"type": "error", "message": "Empty 'message'"})
                yield ndjson_line({"type": "done"})
                return

            try:
                # Run the agent synchronously with the provided API key.
                # The agent will raise a clear error if no key is available.
                result = run_agent(message, history, api_key=api_key or None)
                reply = (result.get("reply") or "").strip()

                if not reply:
                    yield ndjson_line({"type": "token", "value": "(no output returned)"})
                    yield ndjson_line({"type": "done"})
                    return

                # Stream tokens by words for a simple, robust fallback.
                # This provides incremental updates without provider-specific streaming hooks.
                for word in reply.split(" "):
                    if not word:
                        continue
                    yield ndjson_line({"type": "token", "value": word + " "})

                yield ndjson_line({"type": "done"})
            except Exception as exc:
                yield ndjson_line({"type": "error", "message": str(exc)})
                yield ndjson_line({"type": "done"})

        return Response(
            stream_with_context(generator()),
            mimetype="application/x-ndjson",
        )

    return app


app = create_app()


if __name__ == "__main__":
    # Bind to 127.0.0.1:5000 by default
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
