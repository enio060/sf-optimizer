"""Znormalizowany snapshot postaci: jedyne wejście Strategy Engine."""
from typing import Literal, Optional

from pydantic import BaseModel

Source = Literal["manual", "har", "sf_tools_playwright", "extension"]
Verification = Literal["confirmed", "community", "unverified"]


class CharacterSnapshot(BaseModel):
    server: str
    name: str
    source: Source
    verification_status: Verification = "unverified"
    level: Optional[int] = None
    character_class: Optional[str] = None
    stats: dict = {}
    resources: dict = {}
    guild: dict = {}
    pets: dict = {}
    dungeons: dict = {}
    equipment: dict = {}
