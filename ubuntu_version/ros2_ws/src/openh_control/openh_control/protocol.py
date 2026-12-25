"""Wire format for openh_pwm. One outstanding request per session."""
import struct
import zlib

BODY = struct.Struct("!4sII6H")
SIZE = BODY.size + 4
ZERO = (0,) * 6
OFF = (0, 0)


def encode(tag, token, seq, values=ZERO):
    body = BODY.pack(tag, token, seq, *values)
    return body + zlib.crc32(body).to_bytes(4, "big")


def verify(request, response):
    """Check the entire echo, including sequence, payload and recomputed CRC."""
    tag, token, seq, *values = BODY.unpack(request[:BODY.size])
    next_token = int.from_bytes(response[4:8], "big")
    if tag == b"STP?":
        # Even a failed initial handshake can be stopped with token zero.
        if next_token != token:
            raise ValueError("stop token mismatch")
    elif not next_token:
        raise ValueError("missing session token")
    if response != encode(tag[:3] + b"!", next_token, seq, values):
        raise ValueError("invalid ACK")
    return next_token


def validate_limits(limits):
    axes = tuple(tuple(axis) for axis in limits)
    if len(axes) != 2:
        raise ValueError("expected two axes")
    for low, start, high in axes:
        if (any(type(v) is not int for v in (low, start, high))
                or not 500 <= low <= start <= high <= 2500 or low == high):
            raise ValueError("invalid axis limits")
    return axes


def next_frame(limits, ack, target):
    if target is None:
        if ack != OFF:
            raise ValueError("cannot return to standby during output")
        return b"IDL?", ZERO
    pair = []
    for (low, start, high), old, goal in zip(limits, ack, target, strict=True):
        if type(goal) is not int or not low <= goal <= high:
            raise ValueError("target outside limits")
        if not old and goal != start:
            raise ValueError("first target must equal configured start")
        pair.append(old + max(-1, min(1, goal-old)) if old else start)
    return (b"ARM?" if ack == OFF else b"PWM?"), (*pair, 0, 0, 0, 0)
