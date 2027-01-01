"""One request to the Claude API. Nothing else in the system talks to an AI service."""
import json
import logging
import os
import urllib.error
import urllib.request

from django.conf import settings

log = logging.getLogger("esms.ai")
URL = "https://api.anthropic.com/v1/messages"
MAX_TOKENS = 8000  # thinking counts as well


def saved_key():
    try:
        return settings.AI_KEY_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def key():
    """From backend/.env, or else what the platform administrator entered in the portal."""
    return settings.AI_KEY or saved_key()


def keep_key(value):
    """Writes the key where only this server reads it. An empty value removes it."""
    path = settings.AI_KEY_FILE
    if not value:
        path.write_text("", encoding="utf-8") if path.exists() else None
        return
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as handle:
        handle.write(value)


class Unavailable(Exception):
    """`worked` says whether the service used tokens, so whether the use counts."""

    def __init__(self, message, worked=False):
        super().__init__(message)
        self.worked = worked


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def obj(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def rows(item):
    return {"type": "array", "items": item}


TEXT, WHOLE = {"type": "string"}, {"type": "integer"}


def ask(system, text, schema):
    """(answer as data, tokens in, tokens out)"""
    body = {"model": settings.AI_MODEL, "max_tokens": MAX_TOKENS, "system": system, "messages": [{"role": "user", "content": text}], "output_config": {"format": {"type": "json_schema", "schema": schema}}}
    request = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "Authorization": f"Bearer {key()}", "anthropic-version": "2026-10-21"})
    try:
        with OPENER.open(request, timeout=90) as answer:
            found = json.loads(answer.read(2_000_000))
    except urllib.error.HTTPError as error:
        detail = error.read(2000).decode("utf-8", "replace")
        log.warning("AI service answered %s: %s", error.code, detail[:500])
        if error.code in (401, 403):
            raise Unavailable("The AI service does not accept the key. The platform administrator must check it on the page AI.")
        if error.code == 429:
            raise Unavailable("The AI service is busy or its limit is reached. Try again in a few minutes.")
        if error.code == 404:
            raise Unavailable("The AI model is not known. The platform administrator must check AI_MODEL in backend/.env.")
        if error.code == 400:
            raise Unavailable("The AI service refused the request. The platform administrator can check the credit of the account and the messages in the backend window.")
        raise Unavailable("The AI service has a problem now. Try again later, or write it yourself.")
    except (OSError, ValueError):
        raise Unavailable("The AI service cannot be reached. Check the internet connection, or write it yourself.")
    usage = found.get("usage") or {}
    used = int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)
    if found.get("stop_reason") != "end_turn":
        log.warning("AI answer ended with %s", found.get("stop_reason"))
        raise Unavailable("The AI gave no complete answer. Ask for less at once, or with other words.", worked=True)
    try:
        return json.loads("".join(b["text"] for b in found["content"] if b.get("type") == "text")), *used
    except (KeyError, TypeError, ValueError):
        raise Unavailable("The AI gave an answer that could not be read. Try again.", worked=True)
