import asyncio

import pytest

from victron_ble_client.vedirect_hex import (
    FrameError,
    HexResponse,
    HexSession,
    decode_frame,
    encode_frame,
    make_get,
    make_set,
    parse_register_response,
)


def test_encode_decode_get_frame():
    frame = make_get(0x0100)
    assert frame == b":70001004D\n"
    decoded = decode_frame(frame)
    assert decoded.command == 0x7
    assert decoded.payload == bytes.fromhex("000100")


def test_parse_register_response():
    payload = bytes.fromhex("00010040a000ff")
    frame = decode_frame(encode_frame(HexResponse.GET, payload))
    response = parse_register_response(frame)
    assert response.register_id == 0x0100
    assert response.flags == 0
    assert response.value == bytes.fromhex("40a000ff")


def test_checksum_rejects_bad_frame():
    with pytest.raises(FrameError):
        decode_frame(b":700010000\n")


class FakeTransport:
    def __init__(self):
        self.callback = None
        self.writes = []

    async def start_notify(self, callback):
        self.callback = callback

    async def stop_notify(self):
        self.callback = None

    async def write(self, data):
        self.writes.append(data)
        if data == make_get(0x0200):
            self.callback(encode_frame(HexResponse.GET, bytes.fromhex("00020001")))
        elif data == make_set(0x0200, b"\x01"):
            self.callback(encode_frame(HexResponse.SET, bytes.fromhex("00020001")))


def test_session_get_and_set():
    async def run():
        async with HexSession(FakeTransport()) as session:
            got = await session.get_register(0x0200)
            set_resp = await session.set_register(0x0200, b"\x01")
        assert got.value == b"\x01"
        assert set_resp.value == b"\x01"

    asyncio.run(run())
