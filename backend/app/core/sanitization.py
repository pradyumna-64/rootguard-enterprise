"""Centralized PII and Telemetry Sanitization Service.

Provides deep, recursive sanitization of incoming telemetry payloads, logs,
error messages, and trace attributes to prevent credential or PII leaks.
"""

import re
from typing import Any, Dict, List, Set, Union

# Compiled sanitization regex patterns
EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
BEARER_REGEX = re.compile(r"Bearer\s+[A-Za-z0-9\-\._~\+\/]+=*", re.IGNORECASE)
BASIC_AUTH_REGEX = re.compile(r"Basic\s+[A-Za-z0-9\+\/]+=*", re.IGNORECASE)
JWT_REGEX = re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")
API_KEY_REGEX = re.compile(r"(?:rg_live_|sk_|key-|api[_-]?key[_-]?)[A-Za-z0-9_\-]{16,}", re.IGNORECASE)
CARD_REGEX = re.compile(r"\b(?:\d[ -]*?){13,16}\b")

# Sensitive dictionary keys whose values must always be redacted
SENSITIVE_FIELD_NAMES: Set[str] = {
    "password",
    "passwd",
    "secret",
    "token",
    "auth",
    "authorization",
    "auth_token",
    "api_key",
    "apikey",
    "access_token",
    "refresh_token",
    "client_secret",
    "private_key",
    "credit_card",
    "card_number",
    "cvv",
    "cvc",
    "ssn",
    "pin",
}

MAX_STRING_LENGTH = 4096
MAX_RECURSION_DEPTH = 10
MAX_ITEMS_PER_COLLECTION = 100


def sanitize_string(text: str) -> str:
    """Sanitize strings by redacting emails, tokens, secrets, JWTs, and card numbers."""
    if not isinstance(text, str):
        return text

    # Truncate overly long strings to prevent memory saturation
    if len(text) > MAX_STRING_LENGTH:
        text = text[:MAX_STRING_LENGTH] + "...[TRUNCATED]"

    text = EMAIL_REGEX.sub("[REDACTED_EMAIL]", text)
    text = BEARER_REGEX.sub("Bearer [REDACTED_TOKEN]", text)
    text = BASIC_AUTH_REGEX.sub("Basic [REDACTED_AUTH]", text)
    text = JWT_REGEX.sub("[REDACTED_JWT]", text)
    text = API_KEY_REGEX.sub("[REDACTED_API_KEY]", text)
    text = CARD_REGEX.sub("[REDACTED_PAN]", text)

    return text


def sanitize_payload(obj: Any, depth: int = 0) -> Any:
    """Recursively sanitize dictionary or list telemetry payloads.
    
    Drops or masks sensitive keys, redacts regex patterns in strings, and enforces depth limits.
    """
    if depth > MAX_RECURSION_DEPTH:
        return "[MAX_DEPTH_EXCEEDED]"

    if isinstance(obj, dict):
        sanitized_dict: Dict[str, Any] = {}
        for idx, (k, v) in enumerate(obj.items()):
            if idx >= MAX_ITEMS_PER_COLLECTION:
                sanitized_dict["_truncated"] = f"Exceeded max items limit ({MAX_ITEMS_PER_COLLECTION})"
                break
            key_lower = str(k).lower().strip()
            if any(sensitive in key_lower for sensitive in SENSITIVE_FIELD_NAMES):
                sanitized_dict[k] = "[REDACTED_SECRET]"
            else:
                sanitized_dict[k] = sanitize_payload(v, depth + 1)
        return sanitized_dict

    elif isinstance(obj, list):
        sanitized_list: List[Any] = []
        for idx, item in enumerate(obj):
            if idx >= MAX_ITEMS_PER_COLLECTION:
                sanitized_list.append(f"[TRUNCATED: Exceeded {MAX_ITEMS_PER_COLLECTION} items]")
                break
            sanitized_list.append(sanitize_payload(item, depth + 1))
        return sanitized_list

    elif isinstance(obj, str):
        return sanitize_string(obj)

    else:
        return obj
