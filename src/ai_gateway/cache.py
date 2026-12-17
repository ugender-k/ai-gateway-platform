"""Bounded process-local memoization for explicitly public, deterministic requests."""

import hashlib
import hmac
import json
import secrets
import time
from collections import OrderedDict
from collections.abc import Callable

from .contracts import Chat, Completion


class ExactCache:
    def __init__(
        self,
        capacity: int,
        ttl: float = 60,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.secret = secrets.token_bytes(32)
        self.capacity = capacity
        self.ttl = ttl
        self.clock = clock
        self.entries: OrderedDict[bytes, tuple[float, bytes]] = OrderedDict()

    def key(
        self, chat: Chat, tenant: str, policy: str, revision: str, *, public: bool
    ) -> bytes | None:
        if (
            not public
            or not all((tenant, policy, revision))
            or chat.stream
            or chat.temperature != 0
            or len(chat.messages) != 1
            or chat.messages[0].role != "user"
        ):
            return None
        payload = json.dumps(
            [tenant, policy, revision, chat.model_dump()],
            sort_keys=True,
            separators=(",", ":"),
        )
        return hmac.digest(self.secret, payload.encode(), hashlib.sha256)

    def get(self, key: bytes) -> Completion | None:
        item = self.entries.pop(key, None)
        if not item or item[0] <= self.clock():
            return None
        self.entries[key] = item
        return Completion.model_validate_json(item[1])

    def put(self, key: bytes, result: Completion) -> None:
        if result.choices[0].finish_reason != "stop" or self.capacity <= 0:
            return
        raw = result.model_dump_json().encode()
        if len(raw) > 65536:
            return
        self.entries[key] = (self.clock() + self.ttl, raw)
        self.entries.move_to_end(key)
        while len(self.entries) > self.capacity:
            self.entries.popitem(last=False)
