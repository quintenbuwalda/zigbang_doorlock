"""Per-device evidence and confirmation for A30EN remote locking."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from time import monotonic, time
from typing import Any


@dataclass
class LockSupport:
    verified: bool = False
    candidate: tuple[str, float] | None = None
    result: asyncio.Future[bool] | None = None
    mutex: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_event: int = 0
    generation: int = 0

    def disconnect(self) -> None:
        self.generation += 1
        self.candidate = None
        if self.result and not self.result.done():
            self.result.set_result(False)

    def observe(self, topic: str, frame: dict[str, Any]) -> bool:
        """Called for live, tracked messages only. Never store observed credentials."""
        sid, device = frame.get("sId"), frame.get("tpId")
        data = frame.get("data")
        if not isinstance(sid, str) or not sid or not isinstance(data, dict):
            return False
        if not isinstance(device, str) or not device.startswith("SHP-A30EN."):
            return False
        stamp = frame.get("msgDate")
        if type(stamp) is not int or abs(time() * 1000 - stamp) > 10_000:
            return False
        if (topic == f"ocp/{sid}/{device}" and frame.get("msgType") == "Q"
                and frame.get("funcType") == "030" and frame.get("msgCode") == "MSGBA0300001"
                and data.get("func") == 407):
            arg = data.get("arg")
            self.candidate = None
            if (isinstance(arg, dict) and arg.get("locked") is True
                    and arg.get("access") == "SVR" and arg.get("pin")):
                self.candidate = (sid, monotonic() + 10)
            return False
        if (topic != "ocp/dataBus" or frame.get("msgCode") != "IDPEVENT"
                or data.get("msgCategory") not in (622, 652)):
            return False
        if stamp <= self.last_event:
            return False
        self.last_event = stamp
        locked = data["msgCategory"] == 622 and data.get("locked") is True
        if self.result and not self.result.done():
            self.result.set_result(locked)
        candidate, self.candidate = self.candidate, None
        if (locked and not self.verified and candidate and candidate[0] == sid
                and monotonic() <= candidate[1]):
            self.verified = True
            return True
        return False
