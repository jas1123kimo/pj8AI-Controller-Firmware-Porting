"""OpenAI Responses API access for the optional --model path."""

import os


def create_response(**options):
    if not os.environ.get("OPENAI_API_KEY", "").strip():
        raise ValueError("Set OPENAI_API_KEY to use --model.")
    try:
        from openai import OpenAI, OpenAIError
    except ImportError as exc:
        raise ValueError("Install the OpenAI SDK with: python -m pip install -r requirements.txt") from exc

    try:
        with OpenAI(timeout=90.0) as client:
            response = client.responses.create(store=False, **options)
    except OpenAIError as exc:
        raise ValueError(f"OpenAI request failed: {type(exc).__name__}") from exc
    if response.status != "completed":
        raise ValueError(f"OpenAI response status: {response.status}")
    return response
