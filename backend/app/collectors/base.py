"""Interfejs adapterów Data Collector. Każdy zwraca CharacterSnapshot z polami source i verification_status."""
from typing import Protocol

from app.schemas.snapshot import CharacterSnapshot


class CollectorAdapter(Protocol):
    source: str  # 'manual' | 'har' | 'sf_tools_playwright'

    def collect(self, **kwargs) -> CharacterSnapshot: ...
