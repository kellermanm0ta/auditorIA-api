"""Detecção e mascaramento de segredos.

REGRA CRÍTICA DE SEGURANÇA
---------------------------
O valor cru de um segredo NUNCA deve chegar ao banco de dados nem ao HTML.
Toda string que possa conter um segredo passa por :func:`sanitize_text`, que
substitui o valor por uma versão mascarada (ex.: ``sk-proj-****89a``).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from app.schemas.findings import Severity


@dataclass(frozen=True)
class SecretPattern:
    """Padrão de segredo conhecido."""

    name: str
    rule_id: str
    severity: Severity
    regex: re.Pattern[str]
    # Índice do grupo que contém o valor sensível (None = match inteiro).
    group: int | None = None


def mask_secret(value: str, *, keep_prefix: int = 8, keep_suffix: int = 3) -> str:
    """Mascara um valor sensível preservando prefixo e sufixo.

    >>> mask_secret("sk-proj-A1b2C3d4E5f6G7h889a")
    'sk-proj-****89a'
    """
    v = (value or "").strip()
    if not v:
        return ""
    if len(v) <= keep_prefix + keep_suffix:
        return "*" * len(v)
    return f"{v[:keep_prefix]}****{v[-keep_suffix:]}"


def fingerprint(value: str) -> str:
    """Hash estável (para deduplicação) — não revela o valor."""
    return hashlib.sha256(value.encode("utf-8", errors="ignore")).hexdigest()


def _compile(pattern: str, flags: int = 0) -> re.Pattern[str]:
    return re.compile(pattern, flags)


# Ordem importa: padrões mais específicos primeiro.
PATTERNS: list[SecretPattern] = [
    SecretPattern(
        "private_key",
        "SEC-PRIVATE-KEY",
        Severity.critical,
        _compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----[\s\S]+?-----END (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"),
    ),
    SecretPattern("openai_project", "SEC-OPENAI", Severity.critical, _compile(r"sk-proj-[A-Za-z0-9_\-]{20,}")),
    SecretPattern("anthropic", "SEC-ANTHROPIC", Severity.critical, _compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")),
    SecretPattern("openai", "SEC-OPENAI", Severity.critical, _compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    SecretPattern("aws_access_key_id", "SEC-AWS-ACCESS-KEY", Severity.critical, _compile(r"\bAKIA[0-9A-Z]{16}\b")),
    SecretPattern(
        "aws_secret_access_key",
        "SEC-AWS-SECRET",
        Severity.critical,
        _compile(r"(?i)aws_secret_access_key\s*[:=]\s*['\"]?([A-Za-z0-9/+=]{40})"),
        group=1,
    ),
    SecretPattern("github_pat", "SEC-GITHUB", Severity.critical, _compile(r"\bgithub_pat_[A-Za-z0-9_]{60,}\b")),
    SecretPattern("github_token", "SEC-GITHUB", Severity.critical, _compile(r"\bgh[psor]_[A-Za-z0-9]{36,}\b")),
    SecretPattern("google_api_key", "SEC-GOOGLE", Severity.high, _compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    SecretPattern("slack_token", "SEC-SLACK", Severity.high, _compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b")),
    SecretPattern(
        "jwt",
        "SEC-JWT",
        Severity.high,
        _compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b"),
    ),
    SecretPattern(
        "bearer_token",
        "SEC-BEARER",
        Severity.high,
        _compile(r"(?i)\bAuthorization\b\s*[:=]\s*['\"]?Bearer\s+([A-Za-z0-9._\-]{20,})"),
        group=1,
    ),
    SecretPattern(
        "generic_credential",
        "SEC-HARDCODED-CREDENTIAL",
        Severity.high,
        _compile(
            r"(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|apikey|access[_-]?key|auth[_-]?token|client[_-]?secret)\b"
            r"\s*[:=]\s*['\"]([^'\"\n]{6,})['\"]"
        ),
        group=1,
    ),
]


def _mask_match(match: re.Match[str], group: int | None) -> str:
    whole = match.group(0)
    if group is None:
        return mask_secret(whole)
    value = match.group(group)
    if value is None:
        return whole
    start = match.start(group) - match.start(0)
    end = match.end(group) - match.start(0)
    return f"{whole[:start]}{mask_secret(value)}{whole[end:]}"


def sanitize_text(text: str | None) -> str:
    """Mascara todos os segredos conhecidos encontrados em ``text``."""
    if not text:
        return text or ""
    result = text
    for pattern in PATTERNS:
        result = pattern.regex.sub(lambda m, g=pattern.group: _mask_match(m, g), result)
    return result


def scan_text(text: str) -> list[tuple[SecretPattern, str, str]]:
    """Varre um texto e devolve ``(pattern, masked_value, fingerprint)`` por ocorrência."""
    hits: list[tuple[SecretPattern, str, str]] = []
    for pattern in PATTERNS:
        for match in pattern.regex.finditer(text):
            raw = match.group(pattern.group) if pattern.group else match.group(0)
            if not raw:
                continue
            hits.append((pattern, mask_secret(raw), fingerprint(raw)))
    return hits
