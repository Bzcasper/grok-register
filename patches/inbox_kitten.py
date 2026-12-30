"""InboxKitten catch-all mailbox adapter (free, no API key).

InboxKitten is a read-only catch-all inbox: any <localpart>@inboxkitten.com
address receives mail without an account-creation step, and messages are read
with the recipient's localpart. No token is required, so the adapter returns a
random sentinel token to satisfy the engine's (address, token) contract.
"""

from __future__ import annotations

import secrets
import string
import time
from typing import Any, Callable, List, Optional

from backend.mailbox.utilities import extract_verification_code, strip_html

DEFAULT_DOMAIN = "inboxkitten.com"
API_BASE_DEFAULT = "https://inboxkitten.com/api/v1/mail"

HttpGet = Callable[..., Any]


def normalize_base(base_url: str = "") -> str:
    base = str(base_url or API_BASE_DEFAULT).strip().rstrip("/")
    return base or API_BASE_DEFAULT


def generate_username(length: int = 12) -> str:
    chars = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(chars) for _ in range(max(3, length)))


def localpart_of(email: str) -> str:
    value = str(email or "").strip().lower()
    if "@" in value:
        value = value.split("@", 1)[0]
    return "".join(ch for ch in value if ch.isalnum())


def get_messages(http_get: HttpGet, base_url: str, recipient: str) -> List[dict]:
    resp = http_get(
        f"{normalize_base(base_url)}/list",
        params={"recipient": localpart_of(recipient)},
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    return []


def get_message_detail(http_get: HttpGet, base_url: str, item: dict) -> dict:
    storage = item.get("storage") or {}
    region = storage.get("region") or item.get("region")
    key = storage.get("key") or item.get("key")
    if not region or not key:
        return {
            "subject": str(item.get("subject", "") or ""),
            "text": str(item.get("body", "") or item.get("text", "") or ""),
        }
    resp = http_get(
        f"{normalize_base(base_url)}/getHtml",
        params={"region": region, "key": key},
        timeout=15,
    )
    resp.raise_for_status()
    return {
        "subject": str(item.get("subject", "") or ""),
        "text": strip_html(resp.text),
    }


def create_mailbox(
    http_get: HttpGet,
    base_url: str,
    domain: str = DEFAULT_DOMAIN,
) -> tuple[str, str]:
    del http_get
    domain = str(domain or DEFAULT_DOMAIN).strip().lstrip("@")
    address = f"{generate_username(12)}@{domain}"
    return address, secrets.token_urlsafe(16)


def wait_for_code(
    http_get: HttpGet,
    base_url: str,
    token: str,
    email: str,
    *,
    timeout: int = 60,
    poll_interval: int = 3,
    extract_code: Callable[[str, str], Optional[str]] = extract_verification_code,
    raise_if_cancelled: Callable[[Optional[Callable[[], bool]]], None],
    sleep_with_cancel: Callable[[float, Optional[Callable[[], bool]]], None],
    log_callback: Optional[Callable[[str], None]] = None,
    cancel_callback: Optional[Callable[[], bool]] = None,
) -> str:
    del token
    deadline = time.time() + max(timeout, 0)
    recipient = localpart_of(email)
    seen = set()
    while time.time() < deadline:
        raise_if_cancelled(cancel_callback)
        try:
            messages = get_messages(http_get, base_url, recipient)
        except Exception as exc:
            if log_callback:
                log_callback(f"[Debug] 拉取 InboxKitten 邮件列表失败: {exc}")
            sleep_with_cancel(poll_interval, cancel_callback)
            continue
        for msg in messages:
            msg_id = msg.get("mail_id") or msg.get("id") or msg.get("key")
            if msg_id and msg_id in seen:
                continue
            try:
                detail = get_message_detail(http_get, base_url, msg)
            except Exception as exc:
                if log_callback:
                    log_callback(f"[Debug] 获取 InboxKitten 邮件详情失败: {exc}")
                continue
            if msg_id:
                seen.add(msg_id)
            subject = detail.get("subject", "")
            body = detail.get("text", "")
            if log_callback:
                log_callback(f"[Debug] 收到邮件: {subject}")
            code = extract_code(body, subject)
            if code:
                if log_callback:
                    log_callback(f"[*] 从邮件中提取到验证码: {code}")
                return code
        sleep_with_cancel(poll_interval, cancel_callback)
    raise Exception(f"在 {timeout}s 内未收到验证码邮件")
