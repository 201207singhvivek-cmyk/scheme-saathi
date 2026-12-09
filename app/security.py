"""Upload validation, per-IP rate limiting and response hardening."""

from __future__ import annotations

import datetime
import threading
import time
from collections import Counter, defaultdict, deque

from . import config

# Magic-byte sniffing: never trust the Content-Type the browser sent.
_SIGNATURES: list[tuple[bytes, str]] = [
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"RIFF", "image/webp"),          # RIFF....WEBP, refined below
    (b"%PDF-", "application/pdf"),
    (b"ID3", "audio/mpeg"),
    (b"OggS", "audio/ogg"),
    (b"\x1aE\xdf\xa3", "audio/webm"),
    (b"fLaC", "audio/flac"),
]

_FTYP_AUDIO = {"M4A ", "M4B ", "mp42", "isom", "iso2"}


class UploadError(ValueError):
    """Raised with a message that is safe to show the user."""


def sniff_mime(data: bytes) -> str | None:
    if len(data) < 12:
        return None
    for sig, mime in _SIGNATURES:
        if data.startswith(sig):
            if mime == "image/webp" and data[8:12] != b"WEBP":
                continue
            return mime
    if data[4:8] == b"ftyp":
        brand = data[8:12].decode("latin-1", "replace")
        if brand in _FTYP_AUDIO:
            return "audio/mp4"
        if brand.startswith("hei") or brand in {"mif1", "msf1"}:
            return "image/heic"
    # WebM/Matroska container used by MediaRecorder
    if b"webm" in data[:64]:
        return "audio/webm"
    return None


def validate_upload(data: bytes, declared_type: str | None) -> str:
    """Return the sniffed mime type or raise UploadError with a user-safe message."""
    if not data:
        raise UploadError("The file is empty. Please choose a photo, a voice note or type the text.")
    if len(data) > config.MAX_UPLOAD_BYTES:
        limit_mb = config.MAX_UPLOAD_BYTES // (1024 * 1024)
        raise UploadError(f"That file is too large. The limit is {limit_mb} MB.")
    mime = sniff_mime(data)
    if mime is None or mime not in config.ALLOWED_MIME:
        raise UploadError(
            "That file type is not supported. Send a JPEG/PNG/WebP photo, a PDF, "
            "or an MP3/M4A/WAV/OGG/WebM voice note."
        )
    return mime


class RateLimiter:
    """Sliding window per key. In-process, so a multi-instance Cloud Run service
    should put Cloud Armor or a Redis limiter in front (see README)."""

    def __init__(self, limit: int = config.RATE_LIMIT_PER_MIN, window_s: int = config.RATE_WINDOW_S):
        self.limit = limit
        self.window_s = window_s
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_s
        with self._lock:
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            if len(self._hits) > 5000:          # bound memory on a public endpoint
                for k in [k for k, v in self._hits.items() if not v]:
                    self._hits.pop(k, None)
            return True


class DailyQuota:
    """Global daily call cap + monotonic request counter across the current day."""

    def __init__(self, cap: int | None = None):
        self.cap = cap
        self._day = ""
        self._count = 0
        self._lock = threading.Lock()

    def _today(self) -> str:
        ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        return datetime.datetime.now(ist).date().isoformat()

    def _limit(self) -> int:
        return config.DAILY_CALL_CAP if self.cap is None else self.cap

    def allow(self) -> tuple[bool, int]:
        today = self._today()
        with self._lock:
            if self._day != today:
                self._day = today
                self._count = 0
            if self._count >= self._limit():
                return False, self._count
            self._count += 1
            return True, self._count

    def current_count(self) -> int:
        today = self._today()
        with self._lock:
            if self._day != today:
                return 0
            return self._count


ALLOWED_REPORT_REASONS = {
    "wrong_number",
    "wrong_date",
    "wrong_document",
    "missing_info",
    "wrong_link",
    "other",
}


class FeedbackCounter:
    """Stores only aggregate counts of reported errors (never free text or PII)."""

    def __init__(self) -> None:
        self._counts: Counter[tuple[str, str]] = Counter()
        self._lock = threading.Lock()

    def record(self, claim_id: str, reason: str) -> int:
        bucket = claim_id.split(":", 1)[0][:32] or "unknown"
        with self._lock:
            key = (bucket, reason)
            self._counts[key] += 1
            return self._counts[key]

    def summary(self) -> dict[str, int]:
        with self._lock:
            return {f"{b}:{r}": c for (b, r), c in self._counts.items()}


SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
        "script-src 'self'; style-src 'self'; connect-src 'self'; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(self), microphone=(self), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
