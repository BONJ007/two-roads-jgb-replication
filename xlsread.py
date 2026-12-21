"""Minimal reader for Excel 97-2003 (.xls, BIFF8) workbooks, Python standard library only.

It reads the cell values (numbers, strings, booleans and cached formula results) of every
worksheet, which is all the replication needs: the MOF auction file and the EIA Brent file.
It does not read formatting. Dates come back as Excel serial numbers; use `excel_date`.
"""
import struct
from datetime import date, timedelta

_ENDOFCHAIN = 0xFFFFFFFE
_FREESECT = 0xFFFFFFFF


def _ole_stream(path, want=("Workbook", "Book")):
    """Return the Workbook stream of an OLE2 compound file."""
    data = open(path, "rb").read()
    if data[:8] != bytes.fromhex("D0CF11E0A1B11AE1"):
        raise ValueError("not an OLE2 (.xls) file: %s" % path)
    ssz = 1 << struct.unpack_from("<H", data, 0x1E)[0]
    nfat = struct.unpack_from("<I", data, 0x2C)[0]
    dir_start = struct.unpack_from("<I", data, 0x30)[0]
    difat_start = struct.unpack_from("<I", data, 0x44)[0]
    ndifat = struct.unpack_from("<I", data, 0x48)[0]

    def sector(i):
        off = 512 + i * ssz
        return data[off:off + ssz]

    difat = list(struct.unpack_from("<109I", data, 0x4C))
    s = difat_start
    for _ in range(ndifat):
        if s in (_ENDOFCHAIN, _FREESECT):
            break
        vals = struct.unpack("<%dI" % (ssz // 4), sector(s))
        difat += list(vals[:-1])
        s = vals[-1]
    fat = []
    for fs in difat[:nfat]:
        fat += list(struct.unpack("<%dI" % (ssz // 4), sector(fs)))

    def chain(start):
        out, s, seen = [], start, set()
        while s not in (_ENDOFCHAIN, _FREESECT) and s not in seen and s < len(fat):
            seen.add(s)
            out.append(s)
            s = fat[s]
        return out

    d = b"".join(sector(i) for i in chain(dir_start))
    for k in range(len(d) // 128):
        e = d[k * 128:(k + 1) * 128]
        nlen = struct.unpack_from("<H", e, 0x40)[0]
        name = e[:max(nlen - 2, 0)].decode("utf-16-le", "replace")
        if name in want:
            start, size = struct.unpack_from("<II", e, 0x74)
            if size < 4096:
                raise ValueError("workbook stored in the mini stream is not supported")
            return b"".join(sector(i) for i in chain(start))[:size]
    raise ValueError("no Workbook stream in %s" % path)


def _records(buf):
    i = 0
    while i + 4 <= len(buf):
        rid, ln = struct.unpack_from("<HH", buf, i)
        yield rid, buf[i + 4:i + 4 + ln], i
        i += 4 + ln


class _Segments:
    """Reads across an SST record and its CONTINUE records."""

    def __init__(self, segs):
        self.segs, self.k, self.o = segs, 0, 0

    def _advance(self):
        while self.k < len(self.segs) and self.o >= len(self.segs[self.k]):
            self.k += 1
            self.o = 0

    def bytes(self, n):
        out = b""
        while n > 0:
            self._advance()
            cur = self.segs[self.k]
            take = min(n, len(cur) - self.o)
            out += cur[self.o:self.o + take]
            self.o += take
            n -= take
        return out

    def chars(self, n, is16):
        out = []
        while n > 0:
            if self.o >= len(self.segs[self.k]):
                # a string continued in a CONTINUE record restates its encoding flag
                self.k += 1
                is16 = self.segs[self.k][0] & 1
                self.o = 1
            cur = self.segs[self.k]
            w = 2 if is16 else 1
            take = min(n, (len(cur) - self.o) // w)
            raw = cur[self.o:self.o + take * w]
            out.append(raw.decode("utf-16-le") if is16 else raw.decode("latin-1"))
            self.o += take * w
            n -= take
        return "".join(out)


def _parse_sst(segs):
    sg = _Segments(segs)
    _total, unique = struct.unpack("<II", sg.bytes(8))
    out = []
    for _ in range(unique):
        cch, flags = struct.unpack("<HB", sg.bytes(3))
        is16, ext, rich = flags & 1, flags & 4, flags & 8
        nrun = struct.unpack("<H", sg.bytes(2))[0] if rich else 0
        cbext = struct.unpack("<I", sg.bytes(4))[0] if ext else 0
        out.append(sg.chars(cch, is16))
        if nrun:
            sg.bytes(4 * nrun)
        if cbext:
            sg.bytes(cbext)
    return out


def _rk_value(rk):
    if rk & 2:
        v = rk >> 2
        if v & 0x20000000:
            v -= 0x40000000
        v = float(v)
    else:
        v = struct.unpack("<d", struct.pack("<Q", (rk & 0xFFFFFFFC) << 32))[0]
    return v / 100 if rk & 1 else v


def read_xls(path):
    """Return ({sheet name: {(row, col): value}}, datemode). Rows and columns start at 0."""
    recs = list(_records(_ole_stream(path)))
    sheets, sst, datemode = [], [], 0
    i = 0
    while i < len(recs):  # workbook globals
        rid, d, _off = recs[i]
        if rid == 0x0085:  # BOUNDSHEET
            pos = struct.unpack_from("<I", d, 0)[0]
            cch, fl = d[6], d[7]
            name = d[8:8 + cch * 2].decode("utf-16-le") if fl & 1 else d[8:8 + cch].decode("latin-1")
            sheets.append((name, pos))
        elif rid == 0x0022:  # DATEMODE
            datemode = struct.unpack_from("<H", d, 0)[0]
        elif rid == 0x00FC:  # SST
            segs, j = [d], i + 1
            while j < len(recs) and recs[j][0] == 0x003C:
                segs.append(recs[j][1])
                j += 1
            sst = _parse_sst(segs)
        elif rid == 0x000A:  # EOF
            break
        i += 1
    at = {off: k for k, (_, _, off) in enumerate(recs)}
    result = {}
    for name, pos in sheets:
        k = at.get(pos)
        if k is None:
            continue
        cells, pending = {}, None
        for rid, d, _off in recs[k + 1:]:
            if rid == 0x000A:
                break
            if rid == 0x00FD:  # LABELSST
                r, c, _xf, isst = struct.unpack_from("<HHHI", d, 0)
                cells[(r, c)] = sst[isst]
            elif rid == 0x0203:  # NUMBER
                r, c, _xf = struct.unpack_from("<HHH", d, 0)
                cells[(r, c)] = struct.unpack_from("<d", d, 6)[0]
            elif rid == 0x027E:  # RK
                r, c, _xf, rk = struct.unpack_from("<HHHI", d, 0)
                cells[(r, c)] = _rk_value(rk)
            elif rid == 0x00BD:  # MULRK
                r, c0 = struct.unpack_from("<HH", d, 0)
                for t in range((len(d) - 6) // 6):
                    _xf, rk = struct.unpack_from("<HI", d, 4 + 6 * t)
                    cells[(r, c0 + t)] = _rk_value(rk)
            elif rid == 0x0006:  # FORMULA (cached result)
                r, c, _xf = struct.unpack_from("<HHH", d, 0)
                if d[12:14] == b"\xff\xff":
                    if d[6] == 0:
                        pending = (r, c)  # string result follows in a STRING record
                    elif d[6] == 1:
                        cells[(r, c)] = bool(d[8])
                else:
                    cells[(r, c)] = struct.unpack_from("<d", d, 6)[0]
            elif rid == 0x0207 and pending:  # STRING
                cch, fl = struct.unpack_from("<HB", d, 0)
                cells[pending] = d[3:3 + cch * 2].decode("utf-16-le") if fl & 1 else d[3:3 + cch].decode("latin-1")
                pending = None
            elif rid == 0x0204:  # LABEL
                r, c, _xf, cch, fl = struct.unpack_from("<HHHHB", d, 0)
                cells[(r, c)] = d[9:9 + cch * 2].decode("utf-16-le") if fl & 1 else d[9:9 + cch].decode("latin-1")
        result[name] = cells
    return result, datemode


def excel_date(serial, datemode=0):
    """Convert an Excel serial date (1900 system) to a datetime.date."""
    if datemode != 0:
        raise ValueError("1904 date system is not supported")
    return date(1899, 12, 30) + timedelta(days=int(serial))
