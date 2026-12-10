"""Read complete appended JSONL rows without consuming a partial final row."""
import os

from .events import record, time_of

MAX_LINE = 1024 * 1024
CHUNK = 256 * 1024
REACH = 8 * 1024 * 1024


def first_offset(stream, size, since):
    """처음 읽을 때 시작 자리. since(초)보다 오래된 줄이 나올 때까지 256KiB씩 거슬러 간다."""
    offset = max(0, size - CHUNK)
    # shortcut: 최대 8MiB까지만 거슬러 간다. 10분 안에 그보다 많이 쌓인 기록은 앞부분을 놓친다
    while since is not None and offset and size - offset < REACH:
        stream.seek(offset)
        stream.readline(MAX_LINE + 1)
        # 행 안쪽(payload)의 시각이 아니라 최상위 timestamp만 본다
        at = time_of(record(stream.readline(MAX_LINE + 1)).get("timestamp"))
        if at is not None and at < since:
            break
        offset = max(0, offset - CHUNK)
    return offset


class Tail:
    def __init__(self):
        self.positions = {}
        self.offsets = []

    def read(self, path, since=None):
        lines, skipped = [], 0
        self.offsets = []
        with path.open("rb") as stream:
            stat = os.fstat(stream.fileno())
            identity = stat.st_dev, stat.st_ino
            previous, offset = self.positions.get(path, (None, 0))
            if previous is None:
                offset = first_offset(stream, stat.st_size, since)
            elif identity != previous or stat.st_size < offset:
                offset = 0
            skip = False
            if offset:
                stream.seek(offset - 1)
                if stream.read(1) != b"\n":
                    skip = previous is None
                    if not skip:
                        offset = 0
            stream.seek(offset)
            while True:
                start = offset
                line = stream.readline(MAX_LINE + 1)
                oversized = len(line) > MAX_LINE and not line.endswith(b"\n")
                while oversized and line and not line.endswith(b"\n"):
                    line = stream.readline(MAX_LINE + 1)
                if not line.endswith(b"\n"):
                    break
                offset = stream.tell()
                if skip:
                    skip = False
                elif oversized:
                    skipped += 1
                else:
                    lines.append(line[:-1])
                    self.offsets.append(start)
        if not skip:
            self.positions[path] = identity, offset
        return lines, skipped
