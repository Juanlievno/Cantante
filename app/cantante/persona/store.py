from __future__ import annotations

from dataclasses import asdict, replace
import json
from pathlib import Path
import re
import unicodedata

from .models import SynthiaContext


def _plain(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in normalized if not unicodedata.combining(char))


class SynthiaContextStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> SynthiaContext:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw.get("version") != 1:raise ValueError
            values = raw.get("context")
            if not isinstance(values, dict):raise ValueError
            context = SynthiaContext(**values)
            if not all(isinstance(value, str) and value.strip() for value in (context.user_name,context.drummer_name,context.guest_name,context.synthia_role)):raise ValueError
            if type(context.ari_present) is not bool or type(context.laura_present) is not bool:raise ValueError
            return context
        except FileNotFoundError:return SynthiaContext()
        except (OSError,UnicodeDecodeError,json.JSONDecodeError,TypeError,ValueError):
            self._quarantine();return SynthiaContext()

    def save(self, context: SynthiaContext) -> None:
        self.path.parent.mkdir(parents=True,exist_ok=True)
        temporary=self.path.with_name(self.path.name+".tmp")
        temporary.write_text(json.dumps({"version":1,"context":asdict(context)},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        temporary.replace(self.path)

    def observe(self, text: str) -> SynthiaContext:
        plain=_plain(str(text));context=self.load();updated=context
        if re.search(r"\b(?:ari no esta|ari no viene|sin ari)\b",plain):updated=replace(updated,ari_present=False)
        elif re.search(r"\b(?:ari si esta|ari esta|ari viene)\b",plain):updated=replace(updated,ari_present=True)
        if re.search(r"\b(?:laura no esta|laura no viene|sin laura)\b",plain):updated=replace(updated,laura_present=False)
        elif re.search(r"\b(?:laura si esta|laura esta|laura viene|laura.*invitada)\b",plain):updated=replace(updated,laura_present=True)
        if updated!=context:self.save(updated)
        return updated

    def _quarantine(self) -> None:
        if not self.path.exists():return
        try:self.path.replace(self.path.with_suffix(self.path.suffix+".invalid"))
        except OSError:pass
