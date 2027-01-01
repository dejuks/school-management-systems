"""Hands SMS to the school's own Android phone (the open source app "SMS Gateway for Android"), or to an SMS company."""
import base64
import ipaddress
import json
import re
import urllib.error
import urllib.request

from django.conf import settings

CLOUD = "https://api.sms-gate.app/3rdparty/v1/messages"
STATES = {"Sent": "sent", "Delivered": "sent", "Failed": "failed", "Cancelled": "failed"}


class Unreachable(Exception):
    """The phone did not answer. The message waits and is tried again."""


class Refused(Exception):
    """This message cannot be sent."""


def number(text):
    """+2519… from the ways Ethiopians write a number, or None."""
    digits = re.sub(r"[\s\-().]", "", str(text or ""))
    if re.fullmatch(r"0[79]\d{8}", digits):
        return "+251" + digits[1:]
    if re.fullmatch(r"[79]\d{8}", digits):
        return "+251" + digits
    if re.fullmatch(r"(\+|00)?251[79]\d{8}", digits):
        return "+" + digits[-12:]
    return digits if re.fullmatch(r"\+[1-9]\d{7,14}", digits) and not digits.startswith("+251") else None


def check_address(text):
    """Only a phone on the school's own network: a private address, never this computer or the internet."""
    text = str(text or "").strip().removeprefix("http://").rstrip("/")
    host, _, port = text.partition(":")
    port = port or "8080"
    try:
        address = ipaddress.IPv4Address(host)
    except ValueError:
        raise ValueError("Write the address the phone shows, for example 192.168.1.20:8080.")
    homes = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
    if not any(address in n for n in homes):
        raise ValueError("The phone must be on the school's own network, with an address like 192.168.1.20.")
    if not port.isdigit() or not 1024 <= int(port) <= 65535:
        raise ValueError("The port is a number such as 8080.")
    return f"{host}:{int(port)}"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


# A phone on the school's network is never reached through a proxy.
LOCAL = urllib.request.build_opener(NoRedirect, urllib.request.ProxyHandler({}))
REMOTE = urllib.request.build_opener(NoRedirect)


def _call(opener, url, headers, body=None, timeout=12):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers})
    try:
        with opener.open(request, timeout=timeout) as answer:
            raw = answer.read(20000)
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise Unreachable("The phone refused the user name or password.")
        if error.code in (400, 422):
            raise Refused("The phone did not accept this message. Check the phone number.")
        raise Unreachable(f"The sender answered with error {error.code}.")
    except (OSError, ValueError):
        raise Unreachable("The phone does not answer. Check that it is on, connected, and that the app shows it is running.")
    try:
        found = json.loads(raw or b"{}")
    except ValueError:
        found = {}
    return found if isinstance(found, dict) else {}


def _base(sender):
    """(opener, url, headers) of the phone."""
    headers = {"Authorization": "Basic " + base64.b64encode(f"{sender.username}:{sender.password}".encode()).decode()}
    if sender.way == "cloud":
        return REMOTE, CLOUD, headers
    if not settings.PHONE_ON_NETWORK:
        raise Unreachable("This server is not in the school, so it cannot reach a phone on the school's network. Use the phone over the internet.")
    return LOCAL, f"http://{check_address(sender.address)}/messages", headers


def ready(sender):
    if sender is None or sender.way == "off":
        return False
    if sender.way == "provider":
        return bool(settings.SMS_URL)
    return bool(sender.username and sender.password and (sender.way == "cloud" or sender.address))


def send(sender, to, text):
    """Returns (status, id). "phone" means the phone has it and its answer comes later."""
    if sender.way == "provider":
        body = {k: v.replace("{to}", to).replace("{text}", text).replace("{sender}", settings.SMS_SENDER) for k, v in settings.SMS_BODY.items()}
        _call(REMOTE, settings.SMS_URL, {"Authorization": f"Bearer {settings.SMS_TOKEN}"}, body, 20)
        return "sent", ""
    opener, url, headers = _base(sender)
    body = {"textMessage": {"text": text}, "phoneNumbers": [to], "ttl": 6 * 3600}
    if sender.sim:
        body["simNumber"] = sender.sim
    return "phone", str(_call(opener, url, headers, body).get("id", ""))[:64]


def state(sender, remote_id):
    """("sent" | "failed" | None, reason) of a message the phone already has."""
    if not re.fullmatch(r"[\w-]{1,64}", remote_id):
        return None, ""
    opener, url, headers = _base(sender)
    found = _call(opener, f"{url}/{remote_id}", headers)
    people = found.get("recipients") or [{}]
    reason = str(people[0].get("error") or "") if isinstance(people[0], dict) else ""
    return STATES.get(found.get("state")), reason[:200] or "The phone could not send it. Check its airtime and signal."
