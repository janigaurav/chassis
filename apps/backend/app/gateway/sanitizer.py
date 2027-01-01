"""OpenAI chat-completions request validation and backend payload sanitization."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.core.exceptions import ChassisError

_UNSUPPORTED_CHAT_FIELDS = {
    "audio",
    "modalities",
    "prediction",
    "web_search_options",
}
_STRIP_COMPAT_FIELDS = (
    "store",
    "metadata",
    "parallel_tool_calls",
    "service_tier",
)


class GatewayRequestError(ChassisError):
    """Raised when an incoming OpenAI API payload is invalid or unsupported."""

    def __init__(
        self,
        message: str,
        code: str = "invalid_request",
        status_code: int = 400,
    ) -> None:
        super().__init__(message, code=code)
        self.status_code = status_code


def sanitize_chat_completion_payload(
    payload: dict[str, Any],
    backend_type: str,
    target_model_name: str,
) -> tuple[dict[str, Any], list[str]]:
    """Validate and adapt an OpenAI /v1/chat/completions payload for a local backend."""
    if not isinstance(payload, dict):
        raise GatewayRequestError("Request body must be a JSON object.")

    model = payload.get("model")
    if not isinstance(model, str) or not model.strip():
        raise GatewayRequestError("Field 'model' is required and must be a non-empty string.")

    messages = payload.get("messages")
    if not isinstance(messages, list) or len(messages) == 0:
        raise GatewayRequestError("Field 'messages' is required and must be a non-empty list.")

    n_val = payload.get("n")
    if n_val is not None and (isinstance(n_val, bool) or n_val != 1):
        raise GatewayRequestError(
            "Parameter 'n' values other than 1 are not supported by local runtimes.",
            code="unsupported_feature",
        )

    raw_stream = payload.get("stream")
    if raw_stream is not None and not isinstance(raw_stream, bool):
        raise GatewayRequestError("Field 'stream' must be a boolean.")

    for unsupported_key in _UNSUPPORTED_CHAT_FIELDS:
        if payload.get(unsupported_key) is not None:
            raise GatewayRequestError(
                f"Parameter '{unsupported_key}' is not supported by local inference backends.",
                code="unsupported_feature",
            )

    cleaned = deepcopy(payload)
    cleaned["model"] = target_model_name
    notes: list[str] = []

    is_stream = bool(cleaned.get("stream", False))
    if not is_stream and "stream_options" in cleaned:
        cleaned.pop("stream_options", None)
        notes.append("strip:stream_options(non-stream)")

    if backend_type in ("llama.cpp", "ollama"):
        for field in _STRIP_COMPAT_FIELDS:
            if field in cleaned:
                cleaned.pop(field, None)
                notes.append(f"strip:{field}")

        if "max_completion_tokens" in cleaned:
            max_comp = cleaned.pop("max_completion_tokens")
            if cleaned.get("max_tokens") is None and max_comp is not None:
                cleaned["max_tokens"] = max_comp
            notes.append("translate:max_completion_tokens->max_tokens")

    return cleaned, notes
