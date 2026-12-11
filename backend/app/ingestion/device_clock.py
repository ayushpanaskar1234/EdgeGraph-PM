"""Preserve 32-bit device milliseconds while extending plausible rollover."""

ROLLOVER = 1 << 32


class DeviceRestart(ValueError):
    pass


class DeviceClock:
    def __init__(self):
        self.boot_id: str | None = None
        self.wraps = 0
        self.max_raw: int | None = None
        self.last_by_stream: dict[str, int] = {}

    def identify(self, boot_id: str) -> None:
        if self.boot_id is not None and self.boot_id != boot_id:
            raise DeviceRestart("Device boot identifier changed; reconnect for a new session")
        self.boot_id = boot_id

    def normalize(self, raw_ms: int, stream: str) -> int:
        if not 0 <= raw_ms < ROLLOVER:
            raise ValueError("Device timestamp outside 32-bit millis range")
        if self.max_raw is not None and raw_ms < 0x10000000 and self.max_raw > 0xF0000000:
            self.wraps += 1
            self.max_raw = None
        normalized = raw_ms + self.wraps * ROLLOVER
        previous = self.last_by_stream.get(stream)
        if previous is not None and normalized <= previous:
            if previous - normalized > 1000:
                raise DeviceRestart("Device timestamp reset; reconnect for a new session")
            raise ValueError("Duplicate or out-of-order device timestamp")
        self.last_by_stream[stream] = normalized
        self.max_raw = raw_ms if self.max_raw is None else max(self.max_raw, raw_ms)
        return normalized
