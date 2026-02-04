from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from app.models.schemas import BackendTranscript


class ASRBackend(ABC):
    backend_id: str
    display_name: str

    @abstractmethod
    def transcribe(self, wav_path: Optional[Path], duration_ms: int) -> BackendTranscript:
        raise NotImplementedError

