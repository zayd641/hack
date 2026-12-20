from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from .extractor import canonicalize_url, validate_remote_url, fetch_source
from .models import ExtractionStatus, Source


def pasted_source(session_id: UUID, text: str, title: str = "Founder-pasted source") -> Source:
    content = text.strip()
    if not content:
        raise ValueError("Pasted source text cannot be empty")
    return Source(session_id=session_id, url="user-pasted://source", canonical_url=f"user-pasted://{abs(hash(content))}", page_title=title, source_type="user_pasted", publisher="Founder", primary_or_secondary="unknown", promotional_or_empirical="unknown", extraction_status=ExtractionStatus.SUCCESS, extracted_content=content, content_length=len(content), known_limitations="Founder-pasted text; original URL and publication metadata were not supplied.")
