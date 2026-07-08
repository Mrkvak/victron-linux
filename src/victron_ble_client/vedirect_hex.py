from __future__ import annotations

import asyncio
from dataclasses import dataclass
from enum import IntEnum


CHECKSUM_TARGET = 0x55


class HexCommand(IntEnum):
    ENTER_BOOT = 0x0
    PING = 0x1
    APP_VERSION = 0x3
    PRODUCT_ID = 0x4
    RESTART = 0x6
    GET = 0x7
    SET = 0x8
    ASYNC = 0xA


class HexResponse(IntEnum):
    DONE = 0x1
    UNKNOWN = 0x3
    ERROR = 0x4
    PING = 0x5
    GET = 0x7
    SET = 0x8


class VregError(Exception):
    """Base VE.Direct HEX error."""


class FrameError(VregError):
    """Invalid or corrupt VE.Direct HEX frame."""


class ResponseError(VregError):
    def __init__(self, flags: int, message: str | None = None) -> None:
        self.flags = flags
        super().__init__(message or decode_flags(flags))


def decode_flags(flags: int) -> str:
    names: list[str] = []
    if flags & 0x01:
        names.append("unknown id")
    if flags & 0x02:
        names.append("not supported/read only")
    if flags & 0x04:
        names.append("parameter error")
    known = 0x01 | 0x02 | 0x04
    if flags & ~known:
        names.append(f"unknown flags 0x{flags & ~known:02X}")
    return ", ".join(names) if names else "ok"


@dataclass(frozen=True)
class HexFrame:
    command: int
    payload: bytes = b""

    def checksum(self) -> int:
        return compute_checksum(self.command, self.payload)

    def encode(self) -> bytes:
        return encode_frame(self.command, self.payload)


@dataclass(frozen=True)
class RegisterResponse:
    command: int
    register_id: int
    flags: int
    value: bytes

    @property
    def ok(self) -> bool:
        return self.flags == 0


def compute_checksum(command: int, payload: bytes) -> int:
    total = (command & 0x0F) + sum(payload)
    return (CHECKSUM_TARGET - total) & 0xFF


def encode_frame(command: int | HexCommand | HexResponse, payload: bytes = b"") -> bytes:
    cmd = int(command) & 0x0F
    check = compute_checksum(cmd, payload)
    return b":" + f"{cmd:X}".encode("ascii") + payload.hex().upper().encode("ascii") + f"{check:02X}\n".encode("ascii")


def decode_frame(data: bytes | str) -> HexFrame:
    if isinstance(data, str):
        raw = data.encode("ascii")
    else:
        raw = data.strip()
    if not raw.startswith(b":"):
        raise FrameError("frame must start with ':'")
    if raw.endswith(b"\n"):
        raw = raw[:-1]
    body = raw[1:]
    if len(body) < 3:
        raise FrameError("frame too short")
    try:
        command = int(chr(body[0]), 16)
        payload_and_check = bytes.fromhex(body[1:].decode("ascii"))
    except ValueError as exc:
        raise FrameError("frame contains non-hex data") from exc
    if not payload_and_check:
        raise FrameError("frame missing checksum")
    payload = payload_and_check[:-1]
    received = payload_and_check[-1]
    expected = compute_checksum(command, payload)
    if received != expected:
        raise FrameError(f"checksum mismatch: got 0x{received:02X}, expected 0x{expected:02X}")
    return HexFrame(command, payload)


def little_uint(value: int, width: int) -> bytes:
    return value.to_bytes(width, "little", signed=False)


def signed_little(value: int, width: int) -> bytes:
    return value.to_bytes(width, "little", signed=True)


def read_little_uint(data: bytes) -> int:
    return int.from_bytes(data, "little", signed=False)


def make_get(register_id: int, flags: int = 0) -> bytes:
    return encode_frame(HexCommand.GET, little_uint(register_id, 2) + bytes([flags]))


def make_set(register_id: int, value: bytes, flags: int = 0) -> bytes:
    return encode_frame(HexCommand.SET, little_uint(register_id, 2) + bytes([flags]) + value)


def parse_register_response(frame: HexFrame) -> RegisterResponse:
    if frame.command not in (HexResponse.GET, HexResponse.SET, HexCommand.ASYNC):
        raise FrameError(f"not a register response: command 0x{frame.command:X}")
    if len(frame.payload) < 3:
        raise FrameError("register response payload too short")
    register_id = read_little_uint(frame.payload[:2])
    flags = frame.payload[2]
    value = frame.payload[3:]
    return RegisterResponse(frame.command, register_id, flags, value)


class HexSession:
    """Request/response helper for a byte-oriented VE.Direct HEX transport."""

    def __init__(self, transport: object, timeout: float = 3.0, retries: int = 1) -> None:
        self.transport = transport
        self.timeout = timeout
        self.retries = retries
        self._queue: asyncio.Queue[HexFrame] = asyncio.Queue()

    async def __aenter__(self) -> "HexSession":
        start_notify = getattr(self.transport, "start_notify", None)
        if start_notify is not None:
            await start_notify(self.feed)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        stop_notify = getattr(self.transport, "stop_notify", None)
        if stop_notify is not None:
            await stop_notify()

    def feed(self, data: bytes) -> None:
        for part in data.splitlines(keepends=True):
            if not part.strip():
                continue
            self._queue.put_nowait(decode_frame(part))

    async def request(self, frame: bytes, expected_command: int, register_id: int | None = None) -> HexFrame:
        write = getattr(self.transport, "write")
        last_timeout: TimeoutError | None = None
        for _attempt in range(self.retries + 1):
            await write(frame)
            try:
                while True:
                    response = await asyncio.wait_for(self._queue.get(), timeout=self.timeout)
                    if response.command != expected_command:
                        continue
                    if register_id is None:
                        return response
                    parsed = parse_register_response(response)
                    if parsed.register_id == register_id:
                        if parsed.flags:
                            raise ResponseError(parsed.flags)
                        return response
            except TimeoutError as exc:
                last_timeout = exc
        raise TimeoutError(f"no VE.Direct HEX response after {self.retries + 1} attempt(s)") from last_timeout

    async def get_register(self, register_id: int) -> RegisterResponse:
        frame = await self.request(make_get(register_id), HexResponse.GET, register_id)
        return parse_register_response(frame)

    async def set_register(self, register_id: int, value: bytes) -> RegisterResponse:
        frame = await self.request(make_set(register_id, value), HexResponse.SET, register_id)
        return parse_register_response(frame)
