"""Built-in ad, tracker, and URL-tracking parameter blocker."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

if TYPE_CHECKING:
    from .storage import ProfileStore

DEFAULT_RULES: list[str] = [
    # Major ad networks
    "||doubleclick.net^",
    "||googlesyndication.com^",
    "||googleadservices.com^",
    "||adservice.google.com^",
    "||ads.youtube.com^",
    "||adnxs.com^",
    "||adsrvr.org^",
    "||advertising.com^",
    "||pubmatic.com^",
    "||rubiconproject.com^",
    "||openx.net^",
    "||casalemedia.com^",
    "||criteo.com^",
    "||criteo.net^",
    "||taboola.com^",
    "||outbrain.com^",
    "||popads.net^",
    "||propellerads.com^",
    "||mgid.com^",
    "||amazon-adsystem.com^",
    "||media.net^",
    "||moatads.com^",
    "||adroll.com^",
    "||quantserve.com^",
    # Trackers & analytics
    "||google-analytics.com^",
    "||googletagmanager.com^",
    "||analytics.google.com^",
    "||scorecardresearch.com^",
    "||hotjar.com^",
    "||fullstory.com^",
    "||mixpanel.com^",
    "||amplitude.com^",
    "||segment.io^",
    "||segment.com^",
    "||sentry.io^",
    "||newrelic.com^",
    "||nr-data.net^",
    "||chartbeat.com^",
    "||mouseflow.com^",
    "||crazyegg.com^",
    "||clarity.ms^",
    "||pixel.facebook.com^",
    "||connect.facebook.net^",
    "||analytics.tiktok.com^",
    "||ads-twitter.com^",
    "||analytics.twitter.com^",
    "||bat.bing.com^",
    "||branch.io^",
    "||appsflyer.com^",
    "||adjust.com^",
    # Path/keyword heuristics
    "/pagead/",
    "/adserver/",
    "/ads.js",
    "/advert.",
    "/analytics.js",
    "/beacon.js",
    "/tracking-pixel",
    "/pixel.gif",
    "tracker.prism.local",
    "ads.prism.local",
]

TRACKING_PARAMS: frozenset[str] = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "utm_id",
        "fbclid",
        "gclid",
        "dclid",
        "msclkid",
        "twclid",
        "igshid",
        "mc_eid",
        "mc_cid",
        "_ga",
        "_gl",
        "ref_src",
    }
)

AD_TAG_RE = re.compile(
    r"<(?P<tag>script|iframe|img|link)\b(?P<attrs>[^>]*)>(?:(?P<body>.*?)</(?P=tag)>)?",
    re.IGNORECASE | re.DOTALL,
)
SRC_ATTR_RE = re.compile(r'\b(?:src|href)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))', re.IGNORECASE)
AD_CONTAINER_RE = re.compile(
    r'<(div|aside|section)\b[^>]*\b(?:class|id)\s*=\s*["\'][^"\']*\b(ad-banner|ad-slot|ad-box|advertisement|sponsored-ad|tracking-pixel)\b[^"\']*["\'][^>]*>.*?</\1>',
    re.IGNORECASE | re.DOTALL,
)


@dataclass
class BlockDecision:
    blocked: bool
    rule: str = ""
    host: str = ""
    reason: str = ""


class _CompiledRule:
    __slots__ = ("raw", "kind", "value", "is_allow")

    def __init__(self, raw: str) -> None:
        self.raw = raw.strip()
        text = self.raw
        self.is_allow = text.startswith("@@")
        if self.is_allow:
            text = text[2:]
        if text.startswith("||"):
            self.kind = "domain"
            self.value = text[2:].rstrip("^").lower()
        elif "*" in text:
            self.kind = "regex"
            pattern = re.escape(text).replace(r"\*", ".*")
            self.value = re.compile(pattern, re.IGNORECASE)
        else:
            self.kind = "substring"
            self.value = text.lower()

    def matches(self, url_lower: str, host: str) -> bool:
        if self.kind == "domain":
            return host == self.value or host.endswith("." + self.value)
        if self.kind == "regex":
            return bool(self.value.search(url_lower))
        return bool(self.value) and self.value in url_lower


class AdBlocker:
    """ABP-inspired ad & tracker blocker with allowlist and tracking-param stripping."""

    def __init__(self, store: "ProfileStore | None" = None, enabled: bool = True) -> None:
        self._store = store
        self.enabled = enabled
        self.strip_tracking = True
        self._lock = threading.RLock()
        self._session_blocked: int = 0
        self._default_rules: list[_CompiledRule] = [
            _CompiledRule(r) for r in DEFAULT_RULES if r.strip() and not r.startswith("!")
        ]
        self._custom_rules: list[_CompiledRule] = []
        self._allowlist: set[str] = set()
        self.reload()

    def reload(self) -> None:
        if self._store is None:
            return
        with self._lock:
            settings = self._store.get_settings()
            self.enabled = bool(settings.get("adblock_enabled", True))
            self.strip_tracking = bool(settings.get("strip_tracking_params", True))
            self._custom_rules = [
                _CompiledRule(r["rule"])
                for r in self._store.list_custom_block_rules()
                if r.get("enabled") and r.get("rule", "").strip() and not r["rule"].startswith("!")
            ]
            self._allowlist = {h.lower() for h in self._store.list_allowlist()}

    @property
    def session_blocked_count(self) -> int:
        with self._lock:
            return self._session_blocked

    @property
    def rule_count(self) -> int:
        with self._lock:
            return len(self._default_rules) + len(self._custom_rules)

    def is_host_allowlisted(self, host: str) -> bool:
        clean = (host or "").lower()
        if not clean:
            return False
        with self._lock:
            return any(clean == h or clean.endswith("." + h) for h in self._allowlist)

    def should_block(
        self,
        url: str,
        page_host: str = "",
        resource_type: str = "subresource",
        record: bool = False,
    ) -> BlockDecision:
        if not url or url.startswith(("prism://", "data:", "about:", "#")):
            return BlockDecision(blocked=False)
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        url_lower = url.lower()

        with self._lock:
            if not self.enabled:
                return BlockDecision(blocked=False, host=host)
            if page_host and self.is_host_allowlisted(page_host):
                return BlockDecision(blocked=False, host=host, reason="page-allowlisted")

            all_rules = self._custom_rules + self._default_rules
            # Allow rules take precedence
            for rule in all_rules:
                if rule.is_allow and rule.matches(url_lower, host):
                    return BlockDecision(blocked=False, rule=rule.raw, host=host, reason="rule-allow")

            for rule in all_rules:
                if not rule.is_allow and rule.matches(url_lower, host):
                    if record:
                        self._session_blocked += 1
                        if self._store is not None:
                            self._store.record_blocked(url, host, page_host or host, rule.raw, resource_type)
                    return BlockDecision(blocked=True, rule=rule.raw, host=host, reason="matched-rule")

        return BlockDecision(blocked=False, host=host)

    def strip_tracking_params(self, url: str) -> tuple[str, list[str]]:
        if not self.enabled or not self.strip_tracking:
            return url, []
        parsed = urlparse(url)
        if not parsed.query:
            return url, []
        pairs = parse_qsl(parsed.query, keep_blank_values=True)
        removed: list[str] = []
        kept: list[tuple[str, str]] = []
        for k, v in pairs:
            if k.lower() in TRACKING_PARAMS:
                removed.append(k)
            else:
                kept.append((k, v))
        if not removed:
            return url, []
        cleaned = urlunparse(parsed._replace(query=urlencode(kept)))
        return cleaned, removed

    def sanitize_html(self, html: str, base_url: str, page_host: str = "") -> tuple[str, list[dict[str, str]]]:
        """Strip matching ad/tracker elements from HTML and return blocked item reports."""
        if not self.enabled or not html:
            return html, []
        blocked_items: list[dict[str, str]] = []

        def _replace_tag(match: re.Match[str]) -> str:
            tag = match.group("tag").lower()
            attrs = match.group("attrs")
            src_match = SRC_ATTR_RE.search(attrs)
            if not src_match:
                return match.group(0)
            raw_src = src_match.group(1) or src_match.group(2) or src_match.group(3) or ""
            full_url = urljoin(base_url, raw_src)
            decision = self.should_block(full_url, page_host=page_host, resource_type=tag, record=True)
            if decision.blocked:
                blocked_items.append(
                    {"url": full_url, "host": decision.host, "rule": decision.rule, "type": tag}
                )
                return f"<!-- Prizm AdBlock removed {tag}: {decision.rule} -->"
            return match.group(0)

        def _replace_container(match: re.Match[str]) -> str:
            cls = match.group(2)
            rule = f"cosmetic:.{cls}"
            with self._lock:
                self._session_blocked += 1
            if self._store is not None:
                self._store.record_blocked(base_url, page_host, page_host, rule, "cosmetic")
            blocked_items.append({"url": base_url, "host": page_host, "rule": rule, "type": "cosmetic"})
            return f"<!-- Prizm AdBlock hid element .{cls} -->"

        cleaned = AD_TAG_RE.sub(_replace_tag, html)
        if not self.is_host_allowlisted(page_host):
            cleaned = AD_CONTAINER_RE.sub(_replace_container, cleaned)
        return cleaned, blocked_items
