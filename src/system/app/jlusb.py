"""Minimal USB access to the JieLi BR28 badge (Windows, needs admin). Python standard library only.

Adapted from kagaimiq/jl-uboot-tool (MIT, see LICENSE-jl-uboot-tool.txt). Only what we need is kept:
inquiry, enter bootloader, load the RAM loader, flash read / sector erase / write, reset.
Dangerous commands of the original tool (chip erase, chip key write) are deliberately NOT included.

RAM loader: our own clean-room RONDISPLAY loader v10 s-div2-sums2 (v09 s-div2 + FC20 sector sums), see
loader/NOTICE, loader/PROVENANCE.md, loader/PROVENANCE-v09.md and loader/PROVENANCE-v10.md. v09 proven on
the badge: 8 MiB read (4 KiB blocks), erase, write, refusal below 0x138000, reset. v10 adds only FC20
(read only; its non-FC20 code builds byte-identical to v09 without it), tested on the badge 2026-12-14.
It is uploaded MengLi-ciphered, reads in 4096-byte blocks and writes in 512-byte blocks (the sizes
tested on hardware), and reports erase status in the FB01 reply and write status via FC03.
"""
import binascii, ctypes, hashlib, os, struct, time
from ctypes.wintypes import HANDLE, BOOL, LPCWSTR, BYTE, WORD, DWORD

HERE = os.path.dirname(os.path.abspath(__file__))
LOADER = os.path.join(HERE, 'loader', 'rondis-loader-v10-s-div2-sums2.bin')
LOADER_SHA256 = 'c86b8b1cce1c5a5eb0a19aac4ef09c8c48e5ea7f80a00525deba2fb1cbf0d6d1'
LOADER_ADDR = 0x120000
LOADER_ARG = 0x0001          # SPI NOR; our loader only arms flash access with this value
FLASH_SIZE = 0x800000
IO_BLOCK = 512               # write (FB04) block size proven on hardware with our loader
READ_BLOCK = 4096            # read (FD05) block size proven on hardware with loader v09
SECTOR = 4096
SUM_MAX = 512                # FC20 sectors per request (n = 2048 bytes, the limit of the 2 KiB-piece mode)
SUM_MODE = 0x12              # FC20 mode: word sum, flash read in 2 KiB pieces (fastest, tested 2026-12-14)
_M32 = 0xFFFFFFFF
_WEIGHTS = list(range(SECTOR // 4, 0, -1))
STATUS_TEXT = {1: 'address out of range / protected', 2: 'flash not ready', 3: 'CRC error',
               4: 'flash I/O error', 5: 'bad length', 6: 'bad alignment', 7: 'bad transport',
               8: 'no transport', 9: 'disabled in this loader stage'}


class USBError(Exception):
    pass


def word_sum(sec):
    """The loader's FC20 word sum of one 4 KiB sector: a += w, b += a over the 1024 LE 32-bit words,
    result a ^ rotl(b, 16). b = sum of w[i] * (1024 - i). Same as the C loop (checked 2026-12-14)."""
    w = struct.unpack('<1024I', sec)
    a = sum(w) & _M32
    b = sum(map(int.__mul__, w, _WEIGHTS)) & _M32
    return a ^ (((b << 16) | (b >> 16)) & _M32)


# ---------------------------------------------------------------- SCSI pass-through (Win32)

class _SPTD(ctypes.Structure):
    _fields_ = [('len', WORD), ('status', BYTE), ('path_id', BYTE), ('target_id', BYTE), ('lun', BYTE),
                ('cdb_len', BYTE), ('sense_len', BYTE), ('dir', BYTE), ('data_len', DWORD), ('timeout', DWORD),
                ('data_ptr', ctypes.POINTER(BYTE)), ('sense_off', DWORD), ('cdb', BYTE * 16)]


_k32 = ctypes.WinDLL('kernel32', use_last_error=True)
_k32.CreateFileW.restype = HANDLE
_k32.CreateFileW.argtypes = [LPCWSTR, DWORD, DWORD, ctypes.c_void_p, DWORD, DWORD, HANDLE]
_k32.CloseHandle.restype = BOOL
_k32.CloseHandle.argtypes = [HANDLE]
_k32.DeviceIoControl.restype = BOOL
_INVALID = HANDLE(-1).value
_IOCTL_SPTD = 0x4D014


class SCSIDev:
    def __init__(self, path):
        self.h = _k32.CreateFileW(path, 0x80000000 | 0x40000000, 1 | 2, None, 3, 0, None)
        if self.h == _INVALID or self.h is None:
            raise USBError(f'cannot open {path}: {ctypes.WinError(ctypes.get_last_error())}')

    def close(self):
        if self.h:
            _k32.CloseHandle(self.h)
            self.h = None

    def execute(self, cdb, data_out=None, data_in_len=0, timeout=5):
        s = _SPTD()
        s.len = ctypes.sizeof(s)
        s.target_id = 1
        s.timeout = timeout
        s.cdb_len = len(cdb)
        for i, b in enumerate(cdb):
            s.cdb[i] = b
        buf = None
        if data_out:
            s.dir = 0
            s.data_len = len(data_out)
            buf = ctypes.create_string_buffer(bytes(data_out), len(data_out))
            s.data_ptr = ctypes.cast(buf, ctypes.POINTER(BYTE))
        elif data_in_len:
            s.dir = 1
            s.data_len = data_in_len
            buf = ctypes.create_string_buffer(data_in_len)
            s.data_ptr = ctypes.cast(buf, ctypes.POINTER(BYTE))
        else:
            s.dir = 2
        n = DWORD()
        ok = _k32.DeviceIoControl(self.h, _IOCTL_SPTD, ctypes.byref(s), s.len, ctypes.byref(s), s.len,
                                  ctypes.byref(n), None)
        if not ok:
            raise USBError(f'transfer failed: {ctypes.WinError(ctypes.get_last_error())}')
        return buf.raw[:data_in_len] if data_in_len else None

    def inquiry(self):
        d = self.execute(b'\x12\x00\x00\x00\x24\x00', data_in_len=36)
        return d[8:16].decode('ascii', 'replace').strip(), d[16:32].decode('ascii', 'replace').strip()


# ---------------------------------------------------------------- JieLi protocol

def crc16(data, crc=0):
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def mengli(data, key=0xFFFFFFFF):
    """MengLi XOR transform for RAM upload, fresh state per block (MIT, kagaimiq jltech/cipher.py)."""
    magic = '孟黎我爱你，玉林'.encode('gb2312')
    crc = binascii.crc_hqx((key >> 16).to_bytes(2, 'little'), key & 0xFFFF)
    out = bytearray(data)
    for i in range(len(out)):
        crc = binascii.crc_hqx(bytes((magic[i % len(magic)],)), crc)
        out[i] ^= crc & 0xFF
    return bytes(out)


def _cdb(cmd, args):
    c = cmd.to_bytes(2, 'big') + args
    return c + b'\xff' * (16 - len(c))


class _SP_DEVINFO_DATA(ctypes.Structure):
    _fields_ = [('cbSize', DWORD), ('ClassGuid', BYTE * 16), ('DevInst', DWORD), ('Reserved', ctypes.c_size_t)]


_setup = ctypes.WinDLL('setupapi', use_last_error=True)
_setup.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, LPCWSTR, ctypes.c_void_p, DWORD]
_setup.SetupDiGetClassDevsW.restype = ctypes.c_void_p
_setup.SetupDiEnumDeviceInfo.argtypes = [ctypes.c_void_p, DWORD, ctypes.POINTER(_SP_DEVINFO_DATA)]
_setup.SetupDiEnumDeviceInfo.restype = BOOL
_setup.SetupDiGetDeviceInstanceIdW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_SP_DEVINFO_DATA), ctypes.c_wchar_p, DWORD, ctypes.c_void_p]
_setup.SetupDiGetDeviceInstanceIdW.restype = BOOL
_setup.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]


def badge_on_usb(pids=('4155', '3442')):
    """Cheap check (~2 ms, no disk access, no command to any device): is a badge (USB 4C4A:4155 normal
    or 4C4A:3442 loader mode) in Windows' list of present USB devices? Used to poll often (0.129).
    pids=('3442',): is it still in loader mode (0.132)?"""
    h = _setup.SetupDiGetClassDevsW(None, 'USB', None, 0x06)        # DIGCF_PRESENT | DIGCF_ALLCLASSES
    if not h or h == _INVALID:
        return True                                                 # unknown: let the caller do the full check
    try:
        i = 0
        while True:
            info = _SP_DEVINFO_DATA()
            info.cbSize = ctypes.sizeof(info)
            if not _setup.SetupDiEnumDeviceInfo(h, i, ctypes.byref(info)):
                return False
            i += 1
            buf = ctypes.create_unicode_buffer(512)
            if _setup.SetupDiGetDeviceInstanceIdW(h, ctypes.byref(info), buf, len(buf), None):
                v = buf.value.upper()
                if any(v.startswith(f'USB\\VID_4C4A&PID_{p}\\') for p in pids):
                    return True
    finally:
        _setup.SetupDiDestroyDeviceInfoList(h)


def find_badge():
    """Return (path, product) of the first disk whose vendor is BR28, or (None, None)."""
    for i in range(32):
        path = r'\\.\PhysicalDrive%d' % i
        try:
            d = SCSIDev(path)
        except USBError:
            continue
        try:
            vendor, product = d.inquiry()
            if vendor.upper() == 'BR28':
                return path, product
        except USBError:
            pass
        finally:
            d.close()
    return None, None


class Badge:
    """Open the badge, put it in bootloader mode, load the RAM loader. Use as context manager."""

    def __init__(self, log=print, tlog=None):
        self.log = log
        self.tlog = tlog or (lambda m: None)     # timing lines (helper.log only)
        self.dev = None
        self.io_max = 512
        self.read_max = 512
        # timing counters (seconds / counts), reported by timing_summary()
        self.stats = dict(read_s=0.0, read_n=0, read_bytes=0, erase_s=0.0, erase_n=0,
                          write_s=0.0, write_n=0, write_bytes=0, status_s=0.0, status_n=0, retries=0,
                          sums_s=0.0, sums_n=0, sums_sectors=0)

    def timing_summary(self):
        s = self.stats
        kbs = s['read_bytes'] / 1024 / s['read_s'] if s['read_s'] else 0
        return (f"USB totals: read {s['read_n']} x FD05 {s['read_bytes'] // 1024} KiB in {s['read_s']:.2f} s"
                f" ({kbs:.0f} KiB/s, {1000 * s['read_s'] / max(1, s['read_n']):.2f} ms/request); "
                f"erase {s['erase_n']} x FB01 in {s['erase_s']:.2f} s; "
                f"write {s['write_n']} x FB04 {s['write_bytes'] // 1024} KiB in {s['write_s']:.2f} s; "
                f"status {s['status_n']} x FC03 in {s['status_s']:.2f} s; "
                f"sums {s['sums_n']} x FC20 {s['sums_sectors']} sectors in {s['sums_s']:.2f} s; retries {s['retries']}")

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *a):
        self.close()

    def open(self, wait=25):
        t0 = time.time()
        p0 = time.perf_counter()
        kicked = False
        while True:
            path, product = find_badge()
            if path and product.startswith('UBOOT'):
                self.dev = SCSIDev(path)
                break
            if path and not kicked:
                self.log(f'Badge found ({product}). Switching it to USB transfer mode...')
                try:
                    d = SCSIDev(path)
                    try:
                        d.execute(_cdb(0xFC0A, b''), data_in_len=16)   # any loader command makes the firmware reboot into UBOOT
                    finally:
                        d.close()
                except USBError:
                    pass
                kicked = True
            if time.time() - t0 > wait:
                raise USBError('Badge not found. Is it plugged in by USB?' if not path else
                               'Badge did not enter USB transfer mode. Hold its button until the USB icon shows, then retry.')
            time.sleep(0.5)
        p1 = time.perf_counter()
        self.tlog(f'TIMING open: find badge + switch to UBOOT {p1 - p0:.3f} s (switch needed: {kicked})')
        # load our RAM loader (MengLi-ciphered, 512-byte blocks)
        blob = open(LOADER, 'rb').read()
        if hashlib.sha256(blob).hexdigest() != LOADER_SHA256:
            raise USBError('RAM loader file is damaged (checksum mismatch). Nothing was sent to the badge.')
        addr = LOADER_ADDR
        for off in range(0, len(blob), 512):
            wire = mengli(blob[off:off + 512])
            self.dev.execute(_cdb(0xFB06, addr.to_bytes(4, 'big') + len(wire).to_bytes(2, 'big') + b'\x00'
                                  + crc16(wire).to_bytes(2, 'little')), data_out=wire)
            addr += len(wire)
        p2 = time.perf_counter()
        self._cmd(0xFB08, LOADER_ADDR.to_bytes(4, 'big') + LOADER_ARG.to_bytes(2, 'big'))
        p3 = time.perf_counter()
        info = self._cmd(0xFC0A, b'', timeout=15)
        p4 = time.perf_counter()
        self.tlog(f'TIMING open: upload loader {len(blob)} B {p2 - p1:.3f} s; start FB08 {p3 - p2:.3f} s; '
                  f'flash init + ID FC0A {p4 - p3:.3f} s; open total {p4 - p0:.3f} s')
        flash_id = int.from_bytes(info[2:6], 'little')
        if info[0] != 3 or flash_id != 0x856017:
            raise USBError(f'Flash not recognised (type {info[0]}, id 0x{flash_id:06X}). Nothing was written.')
        self.io_max = IO_BLOCK
        self.read_max = READ_BLOCK
        self.log(f'USB transfer mode ready (flash id 0x{flash_id:06X}).')

    def _cmd(self, cmd, args, timeout=5):
        r = self.dev.execute(_cdb(cmd, args), data_in_len=16, timeout=timeout)
        if int.from_bytes(r[:2], 'big') != cmd:
            raise USBError(f'unexpected reply to command 0x{cmd:04X}')
        return r[2:]

    def read(self, addr, length, progress=None):
        out = bytearray()
        while length > 0:
            n = min(length, self.read_max)
            for attempt in range(3):
                try:
                    t = time.perf_counter()
                    out += self.dev.execute(_cdb(0xFD05, addr.to_bytes(4, 'big') + n.to_bytes(2, 'big')), data_in_len=n)
                    self.stats['read_s'] += time.perf_counter() - t
                    self.stats['read_n'] += 1
                    self.stats['read_bytes'] += n
                    break
                except USBError:
                    self.stats['retries'] += 1
                    if attempt == 2:
                        raise
                    time.sleep(0.3)
            addr += n
            length -= n
            if progress:
                progress(n)
        return bytes(out)

    def sums(self, addr, count):
        """FC20: word sum of `count` 4 KiB sectors from `addr` (read only). Same retries as read()."""
        assert addr % SECTOR == 0 and 0 < count <= SUM_MAX
        n = 4 * count
        for attempt in range(3):
            try:
                t = time.perf_counter()
                r = self.dev.execute(_cdb(0xFC20, addr.to_bytes(4, 'big') + n.to_bytes(2, 'big') + bytes([SUM_MODE])),
                                     data_in_len=n, timeout=30)
                self.stats['sums_s'] += time.perf_counter() - t
                self.stats['sums_n'] += 1
                self.stats['sums_sectors'] += count
                return [int.from_bytes(r[4 * i:4 * i + 4], 'little') for i in range(count)]
            except USBError:
                self.stats['retries'] += 1
                if attempt == 2:
                    raise
                time.sleep(0.3)

    def erase_sector(self, addr):
        assert addr % 0x1000 == 0
        t = time.perf_counter()
        st = self._cmd(0xFB01, addr.to_bytes(4, 'big'), timeout=15)[0]
        self.stats['erase_s'] += time.perf_counter() - t
        self.stats['erase_n'] += 1
        if st:
            raise USBError(f'erase at 0x{addr:06X} failed: {STATUS_TEXT.get(st, st)}')

    def _status(self, what):
        t = time.perf_counter()
        st = self._cmd(0xFC03, b'')[0]
        self.stats['status_s'] += time.perf_counter() - t
        self.stats['status_n'] += 1
        if st:
            raise USBError(f'{what} failed: {STATUS_TEXT.get(st, st)}')

    def write(self, addr, data):
        """Erase the 4 KiB sectors covered and write data. addr and len(data) must be 4 KiB aligned."""
        if addr % 0x1000 or len(data) % 0x1000:
            raise USBError('write must be 4 KiB aligned')
        for a in range(addr, addr + len(data), 0x1000):
            self.erase_sector(a)
        off = 0
        while off < len(data):
            blk = data[off:off + self.io_max]
            t = time.perf_counter()
            self.dev.execute(_cdb(0xFB04, (addr + off).to_bytes(4, 'big') + len(blk).to_bytes(2, 'big') + b'\x00'
                                  + crc16(blk).to_bytes(2, 'little')), data_out=blk, timeout=15)
            self.stats['write_s'] += time.perf_counter() - t
            self.stats['write_n'] += 1
            self.stats['write_bytes'] += len(blk)
            self._status(f'write at 0x{addr + off:06X}')     # FB04 has no reply; result via FC03
            off += len(blk)

    def reset(self):
        if self.dev:
            self.tlog('TIMING ' + self.timing_summary())
        t = time.perf_counter()
        try:
            self._cmd(0xFC0C, (1).to_bytes(4, 'big'))
        except Exception:
            pass   # the badge reboots, the reply often never comes
        self.tlog(f'TIMING reset command FC0C {time.perf_counter() - t:.3f} s')

    def close(self):
        if self.dev:
            self.dev.close()
            self.dev = None
