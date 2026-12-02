"""Dobot V1.1.4 frame primitives; pure bytes, no device access.

Header/length/payload/checksum and uint64 follow protocol sections 1.2/1.19.
No command selection, port, firmware assumptions or real motion settings here.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Frame:
    command: int
    control: int
    params: bytes = b""

    def __post_init__(self):
        if type(self.command) is not int or not 0 <= self.command <= 255:
            raise ValueError("invalid command byte")
        if type(self.control) is not int or not 0 <= self.control <= 3:
            raise ValueError("invalid control byte")
        if type(self.params) is not bytes or len(self.params) > 253:
            raise ValueError("invalid parameter bytes")

    def encode(self):
        payload = bytes((self.command, self.control)) + self.params
        return b"\xaa\xaa" + bytes((len(payload),)) + payload + bytes((-sum(payload) & 255,))


class ResponseParser:
    """One expected response per exchange. Never scan past corruption.

    The mock transport explicitly marks the end of a response. This is NOT a
    feature of the physical serial protocol; real correlation remains TBD.
    """
    def __init__(self, command, control, parameter_size):
        Frame(command, control)
        if type(parameter_size) is not int or not 0 <= parameter_size <= 253:
            raise ValueError("invalid expected parameter length")
        self.command = command
        self.control = control
        self.size = parameter_size + 6
        self._buffer = bytearray()
        self._closed = False

    def feed(self, data, *, final):
        if self._closed:
            raise ValueError("response already closed")
        try:
            if type(data) is not bytes or type(final) is not bool:
                raise ValueError("invalid response fragment")
            if len(self._buffer) + len(data) > self.size:
                raise ValueError("extra or concatenated response")
            self._buffer.extend(data)
            b = self._buffer
            if bytes(b[:min(2,len(b))]) != b"\xaa\xaa"[:min(2,len(b))]:
                raise ValueError("invalid header")
            if len(b) >= 3 and b[2] != self.size - 4:
                raise ValueError("invalid length")
            if len(b) >= 4 and b[3] != self.command:
                raise ValueError("wrong response ID")
            if len(b) >= 5 and b[4] != self.control:
                raise ValueError("wrong response control")
            if not final:
                return None
            if len(b) != self.size or sum(b[3:]) & 255:
                raise ValueError("incomplete response or invalid checksum")
            self._closed = True
            return bytes(b[5:-1])
        except Exception:
            self._closed = True
            raise


def decode_index(params):
    if type(params) is not bytes or len(params) != 8:
        raise ValueError("queue index requires eight bytes")
    return int.from_bytes(params, "little", signed=False)
