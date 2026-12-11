"""Ограниченный кеш сериализованных публичных представлений в процессе API."""

import gzip
from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
from time import monotonic


@dataclass(frozen=True, slots=True)
class Representation:
    """Варианты одного JSON для выдачи и условной проверки."""

    body: bytes
    compressed: bytes | None
    etag: str
    expires: float

    @property
    def size(self) -> int:
        """Учитывает оба буфера при вытеснении записей."""
        return len(self.body) + len(self.compressed or b"")


class CatalogCache:
    """Хранит LRU по размеру, числу записей, времени и ревизии БД."""

    def __init__(
        self, max_bytes: int = 4 * 1024 * 1024, max_entries: int = 128, ttl: int = 300
    ) -> None:
        """Ограничивает память одного процесса."""
        self.max_bytes = max_bytes
        self.max_entries = max_entries
        self.ttl = ttl
        self.entries: OrderedDict[tuple[str, str], Representation] = OrderedDict()
        self.used = 0

    def get(self, key: tuple[str, str]) -> Representation | None:
        """Проверяет время жизни и переносит свежую запись в конец очереди."""
        item = self.entries.get(key)
        if item and item.expires > monotonic():
            self.entries.move_to_end(key)
            return item
        if item:
            self.used -= self.entries.pop(key).size
        return None

    def put(self, key: tuple[str, str], body: bytes) -> Representation:
        """Сжимает крупный JSON один раз и вытесняет старые значения."""
        item = Representation(
            body,
            gzip.compress(body, compresslevel=3, mtime=0)
            if len(body) >= 1024
            else None,
            'W/"' + sha256(body).hexdigest() + '"',
            monotonic() + self.ttl,
        )
        previous = self.entries.pop(key, None)
        if previous:
            self.used -= previous.size
        if item.size <= self.max_bytes:
            self.entries[key] = item
            self.used += item.size
            while self.used > self.max_bytes or len(self.entries) > self.max_entries:
                self.used -= self.entries.popitem(last=False)[1].size
        return item
