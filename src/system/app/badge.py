"""Badge storage model: parse a flash image, plan changes, apply them through a device.

Flash layout (beambox Niji, 8 MiB):
  0x13A000-0x149FFF  settings log (JieLi VM), two banks of 8 sectors: 0x13A000 and 0x142000. The active bank
                     starts with 55 AA AA 55; when it is full the badge copies the live records to the other bank
                     and erases the old one (seen 2026-12-12). Records: crc | id | len<<4 (u16 LE) | data,
                     crc = low byte of CRC16-XMODEM(data). Key 0x15 = slot table (120 x 12 B), key 0x16 = slot count.
  0x180000           FAT12 (4 KiB), 0x181000 root directory (4 KiB), 0x182000 data (cluster 2), 4 KiB clusters.
  Pictures: PIC<n>.BIN = 36-byte IMB header + JPEG. Slot row (anim, n, 1, 360, 360, 0): anim = 1 for an
  animation file (the badge animates only when it is 1), 0 for a picture.
"""
import hashlib, re, struct

FAT, DIR, DATA, CL = 0x180000, 0x181000, 0x182000, 0x1000
VM_START, VM_END = 0x13A000, 0x14A000   # settings log: two banks (found 2026-12-12)
VM_BANK = 0x8000
VM_HEADER = b'\x55\xaa\xaa\x55'
FLASH_SIZE = 0x800000
MAX_SLOTS = 120
PIC_RE = re.compile(r'^PIC(\d+)$')


def crc16(d):
    c = 0
    for x in d:
        c ^= x << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def sha1(b):
    return hashlib.sha1(b).hexdigest()


def fat_get(fat, n):
    o = n * 3 // 2
    v = fat[o] | fat[o + 1] << 8
    return v >> 4 if n & 1 else v & 0xFFF


def fat_put(fat, n, val):
    o = n * 3 // 2
    v = fat[o] | fat[o + 1] << 8
    v = (v & 0x000F) | (val << 4) if n & 1 else (v & 0xF000) | val
    fat[o] = v & 0xFF
    fat[o + 1] = v >> 8


def imb_wrap(jpeg):
    h = bytearray(36)
    h[0:4] = b'IMB\x00'
    struct.pack_into('<IIIHHII', h, 4, 36, 36 + len(jpeg), 11, 368, 368, 36, len(jpeg))
    return bytes(h) + jpeg


ANIM_MAGIC = 0x12345678
SLOT_PICTURE = 1   # slot table type. The badge lists animations as type 1 too (seen after a Bluetooth GIF send);
                   # type 5 with a frame count shows only frame 1 (tested 2026-12-12).


def is_anim(data):
    return len(data) >= 32 and struct.unpack_from('<I', data, 0)[0] == ANIM_MAGIC


def anim_count(data):
    return struct.unpack_from('<I', data, 8)[0]


def anim_first_frame(data):
    """JPEG of frame 1 of an animation file (for thumbnails)."""
    o = struct.unpack_from('<I', data, 44)[0]
    jo, jl = struct.unpack_from('<II', data, o + 16)
    return data[jo:jo + jl]


def make_anim(frames, interval):
    """Animation file exactly as the badge stores one sent by the vendor app:
    32-byte header, 16-byte table entry per frame, then per frame a 32-byte header + 368x368 JPEG.
    Frame headers declare 368x368 (360 does not play). Last frame links back to the first."""
    n = len(frames)
    offs, pos = [], 32 + 16 * n
    for j in frames:
        offs.append(pos)
        pos += 32 + len(j)
    name = f'output/{interval}ms'.encode()[:12].ljust(12, b'\0')
    out = bytearray(struct.pack('<IIII', ANIM_MAGIC, n * 16 + 24, n, interval) + name + struct.pack('<I', pos - 1))
    for i in range(n):
        out += f'frame_{i + 1:05d}.'.encode()[:12] + struct.pack('<I', offs[i])
    for i, j in enumerate(frames):
        out += struct.pack('<IIBBHHHII', offs[i], offs[(i + 1) % n], 0x0B, 0, 0, 368, 368, offs[i] + 32, len(j)) + bytes(8) + j
    return bytes(out)


def imb_unwrap(data):
    if data[:4] != b'IMB\x00':
        return None
    off, ln = struct.unpack_from('<II', data, 20)
    return data[off:off + ln]


def jpeg_info(b):
    """(width, height, progressive) of a JPEG, or None."""
    if b[:2] != b'\xff\xd8':
        return None
    i = 2
    while i < len(b) - 9:
        if b[i] != 0xFF:
            i += 1
            continue
        m = b[i + 1]
        if m in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack('>HH', b[i + 5:i + 9])
            return w, h, m == 0xC2
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        i += 2 + struct.unpack('>H', b[i + 2:i + 4])[0]
    return None


def vm_bank(img):
    """Start of the active settings bank (the one that begins with the 55 AA AA 55 header)."""
    banks = [b for b in range(VM_START, VM_END, VM_BANK) if img[b:b + 4] == VM_HEADER]
    if len(banks) != 1:
        raise ValueError(f'Badge settings: {len(banks)} active banks found, expected 1. Not touching it.')
    return banks[0]


def vm_records(img):
    """Latest live record per key in the active bank: {id: (record_offset, data_offset, length)}."""
    last = {}
    bank = vm_bank(img)
    for sec in range(bank, bank + VM_BANK, 0x1000):
        o = sec + 4 if img[sec:sec + 4] == VM_HEADER else sec
        end = sec + 0x1000
        while o < end - 4:
            if img[o] == 0 and img[o + 1] == 0:
                o += 1
                continue
            if img[o:o + 4] == b'\xff' * 4:
                break
            lf = img[o + 2] | img[o + 3] << 8
            ln = lf >> 4
            if (lf & 0xF) == 0 and 0 < ln <= 4000 and o + 4 + ln <= end and (crc16(img[o + 4:o + 4 + ln]) & 0xFF) == img[o]:
                last[img[o + 1]] = (o, o + 4, ln)
                o += 4 + ln
            else:
                o += 1
    return last


class Gallery:
    """Parsed view of a flash image."""

    def __init__(self, img):
        self.img = bytearray(img)
        if len(self.img) != FLASH_SIZE or self.img[FAT:FAT + 3] != b'\xF8\xFF\xFF':
            raise ValueError('This does not look like the badge memory (gallery not found).')
        fat = self.img[FAT:FAT + CL]
        self.files = []          # dicts: name, ext, entry, cluster, size, chain, data
        for e in range(DIR, DIR + CL, 32):
            r = self.img[e:e + 32]
            if r[0] == 0:
                break
            if r[0] == 0xE5:
                continue
            name = r[0:8].decode('latin1').strip()
            ext = r[8:11].decode('latin1').strip()
            clus = struct.unpack('<H', r[26:28])[0]
            size = struct.unpack('<I', r[28:32])[0]
            chain, c = [], clus
            while 2 <= c < 0xFF8 and len(chain) < 4000:
                chain.append(c)
                c = fat_get(fat, c)
            data = b''.join(bytes(self.img[DATA + (c - 2) * CL:DATA + (c - 1) * CL]) for c in chain)[:size]
            self.files.append(dict(name=name, ext=ext, entry=e, cluster=clus, size=size, chain=chain, data=data))
        self.vm = vm_records(self.img)
        self.slots = []
        self.entries = []           # full slot table rows (0, n, type, 360, 360, frames)
        if 0x15 in self.vm and 0x16 in self.vm:
            _, d15, _ = self.vm[0x15]
            _, d16, _ = self.vm[0x16]
            count = struct.unpack_from('<H', self.img, d16)[0]
            for i in range(min(count, MAX_SLOTS)):
                e = struct.unpack_from('<6H', self.img, d15 + 12 * i)
                self.entries.append(e)
                self.slots.append(e[1])
        self.valid_clusters = [n for n in range(2, 2730) if fat_get(fat, n) != 0xFF7
                               and DATA + (n - 1) * CL <= FLASH_SIZE]

    def pictures(self):
        """{n: jpeg bytes, or the whole animation file} for PIC<n>.BIN files."""
        out = {}
        for f in self.files:
            m = PIC_RE.match(f['name'])
            if m and f['ext'] == 'BIN':
                j = f['data'] if is_anim(f['data']) else imb_unwrap(f['data'])
                if j:
                    out[int(m.group(1))] = j
        return out

    def free_bytes(self):
        fat = self.img[FAT:FAT + CL]
        return sum(CL for n in self.valid_clusters if fat_get(fat, n) == 0)

    def summary(self):
        pics = self.pictures()
        return [dict(num=n, hash=sha1(pics[n]) if n in pics else None, size=len(pics.get(n, b''))) for n in self.slots]


def plan(g, desired):
    """desired: list in display order of ('keep', n) or ('new', jpeg_bytes or animation file).
    Returns (writes, result_numbers) where writes = [(addr, bytes)] all 4 KiB aligned, and
    result_numbers = PIC number for each desired item.

    Safe order (2.01): a cut at any point between two writes leaves the badge showing either the old
    pictures or the new ones, never a broken mix. New picture data goes only into space that is free
    before the change; the slot table write is the switch; deleted files are removed after it.
    If the new pictures do not fit next to the old ones, the change is done in several rounds, each one safe."""
    if len(desired) > MAX_SLOTS:
        raise ValueError(f'At most {MAX_SLOTS} pictures.')
    pics = {int(PIC_RE.match(f['name']).group(1)) for f in g.files
            if PIC_RE.match(f['name']) and f['ext'] == 'BIN'}
    for kind, v in desired:
        if kind == 'keep' and v not in pics:
            raise ValueError(f'PIC{v} is not on the badge.')
    writes, cur, todo = [], g, list(desired)
    for _ in range(MAX_SLOTS + 1):
        free = len([n for n in cur.valid_clusters if fat_get(cur.img[FAT:FAT + CL], n) == 0])
        idx, left = [], free                            # positions in todo that go in this round
        for i, (kind, v) in enumerate(todo):
            if kind == 'new':
                need = (len(v if is_anim(v) else imb_wrap(v)) + CL - 1) // CL
                if need > left:
                    continue
                left -= need
            idx.append(i)
        part = [todo[i] for i in idx]
        files = {int(PIC_RE.match(f['name']).group(1)) for f in cur.files
                 if PIC_RE.match(f['name']) and f['ext'] == 'BIN'}
        frees = files - {v for k, v in part if k == 'keep'}     # files this round removes
        if not part or (len(part) < len(todo) and all(k == 'keep' for k, v in part) and not frees):
            raise ValueError('Not enough free space on the badge.')
        w, res = _plan_round(cur, part)
        writes += w
        img = bytearray(cur.img)
        for a, d in w:
            img[a:a + len(d)] = d
        cur = Gallery(img)
        if len(part) == len(todo):
            return writes, res
        for i, n in zip(idx, res):                      # items of this round are now on the badge
            todo[i] = ('keep', n)
    raise ValueError('Not enough free space on the badge.')


def _plan_round(g, desired):
    """One safe round: every 'new' item must fit in the space that is free now."""
    img = bytearray(g.img)
    fat0 = bytes(img[FAT:FAT + CL])
    dirs0 = bytes(img[DIR:DIR + CL])
    fat = bytearray(fat0)
    dirs = bytearray(dirs0)
    pics = {int(PIC_RE.match(f['name']).group(1)): f for f in g.files
            if PIC_RE.match(f['name']) and f['ext'] == 'BIN'}
    if pics:
        e0 = next(iter(pics.values()))['entry'] - DIR
        template = bytes(dirs[e0:e0 + 32])     # copy attributes/timestamps of an existing picture
    else:
        template = bytes(11) + b'\x20' + bytes(20)
    keep = {v for kind, v in desired if kind == 'keep'}

    # 1. add new pictures: data only into clusters free before this round, new numbers never used by a file
    used = set(pics)
    data_writes = {}
    result = []
    free = [n for n in g.valid_clusters if fat_get(fat0, n) == 0]
    for kind, v in desired:
        if kind == 'keep':
            result.append(v)
            continue
        num = 1
        while num in used:
            num += 1
        used.add(num)
        blob = v if is_anim(v) else imb_wrap(v)
        need = (len(blob) + CL - 1) // CL
        if need > len(free):
            raise ValueError('Not enough free space on the badge.')
        chosen = None
        for i in range(len(free) - need + 1):  # prefer a contiguous run
            if free[i + need - 1] - free[i] == need - 1:
                chosen = free[i:i + need]
                break
        if chosen is None:
            chosen = free[:need]
        for c in chosen:
            free.remove(c)
        for k, c in enumerate(chosen):
            fat_put(fat, c, chosen[k + 1] if k + 1 < len(chosen) else 0xFFF)
            chunk = blob[k * CL:(k + 1) * CL]
            data_writes[DATA + (c - 2) * CL] = chunk + b'\xff' * (CL - len(chunk))
        slot = None                             # directory entry: a deleted slot or the first empty one
        for e in range(0, CL, 32):
            if dirs[e] == 0xE5 or dirs[e] == 0x00:
                slot = e
                break
        if slot is None:
            raise ValueError('Badge file list is full.')
        ent = bytearray(template)
        ent[0:11] = f'PIC{num}'.ljust(8).encode() + b'BIN'
        struct.pack_into('<H', ent, 26, chosen[0])
        struct.pack_into('<I', ent, 28, len(blob))
        dirs[slot:slot + 32] = ent
        result.append(num)
    fat_add, dirs_add = bytes(fat), bytes(dirs)

    # 2. slot table + count, edited in place in the settings log: this write switches old to new
    if 0x15 not in g.vm or 0x16 not in g.vm:
        raise ValueError('Slot table not found in the badge settings.')
    o15, d15, l15 = g.vm[0x15]
    o16, d16, l16 = g.vm[0x16]
    if l15 != MAX_SLOTS * 12 or l16 != 2:
        raise ValueError('Unexpected slot table format.')
    anims = {n for n, f in pics.items() if n in keep and is_anim(f['data'])}
    anims |= {n for (kind, v), n in zip(desired, result) if kind == 'new' and is_anim(v)}
    table = bytearray(l15)
    for i, n in enumerate(result):                         # first field = 1 marks an animation (as the badge writes it)
        struct.pack_into('<6H', table, 12 * i, 1 if n in anims else 0, n, SLOT_PICTURE, 360, 360, 0)
    img[d15:d15 + l15] = table
    img[o15] = crc16(table) & 0xFF
    cnt = struct.pack('<H', len(result))
    img[d16:d16 + 2] = cnt
    img[o16] = crc16(cnt) & 0xFF
    secs = {o15 & ~0xFFF, (d15 + l15 - 1) & ~0xFFF, o16 & ~0xFFF}
    if 0x17 in g.vm and g.vm[0x17][2] == 4:            # current picture: back to the first one if it points past the end
        o17, d17, _ = g.vm[0x17]
        if struct.unpack_from('<I', img, d17)[0] >= len(result):
            img[d17:d17 + 4] = bytes(4)
            img[o17] = crc16(bytes(4)) & 0xFF
            secs.add(o17 & ~0xFFF)

    # 3. after the switch: remove the files no longer wanted (only PIC<n>.BIN), directory first, then the FAT
    for n, f in pics.items():
        if n in keep:
            continue
        dirs[f['entry'] - DIR] = 0xE5
        for c in f['chain']:
            fat_put(fat, c, 0)

    writes = sorted(data_writes.items())
    if fat_add != fat0:
        writes.append((FAT, fat_add))
    if dirs_add != dirs0:
        writes.append((DIR, dirs_add))
    for sec in sorted(secs):
        new = bytes(img[sec:sec + CL])
        if new != bytes(g.img[sec:sec + CL]):
            writes.append((sec, new))
    if bytes(dirs) != dirs_add:
        writes.append((DIR, bytes(dirs)))
    if bytes(fat) != fat_add:
        writes.append((FAT, bytes(fat)))
    for a, d in writes:
        check_allowed(a, len(d))
    return writes, result


def check_allowed(addr, length):
    """Only the gallery area and the settings log may ever be written."""
    ok = (addr % CL == 0 and length % CL == 0 and
          ((FAT <= addr and addr + length <= FLASH_SIZE) or (VM_START <= addr and addr + length <= VM_END)))
    if not ok:
        raise ValueError(f'Refused write at 0x{addr:X} (+{length}): outside the allowed areas.')


def apply(dev, g, writes, log=print):
    """Write and verify. dev has write(addr, data) and read(addr, len)."""
    for i, (a, d) in enumerate(writes):
        check_allowed(a, len(d))
        dev.write(a, d)
        if dev.read(a, len(d)) != d:
            raise IOError(f'Verify failed at 0x{a:X}. Restore from the backup.')
        log(f'  wrote and verified 0x{a:06X} ({len(d) // 1024} KiB) [{i + 1}/{len(writes)}]')
    for a, d in writes:
        g.img[a:a + len(d)] = d
    return Gallery(g.img)
