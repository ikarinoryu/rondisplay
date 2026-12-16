"""Beambox USB - local helper. Serves the page on http://127.0.0.1:8765 and talks to the badge."""
import struct
import base64, datetime, hashlib, io, json, os, re, shutil, sys, threading, time, traceback, zipfile
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote

APP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP)
import badge, jlusb

VERSION = '2.183'
PORT = int(os.environ.get('BEAMBOX_PORT', 8765))   # override only for testing
SYSTEM = os.path.dirname(APP)
ROOT = os.path.dirname(SYSTEM)
IMAGES = os.path.join(ROOT, 'images')
BACKUP_ZIPS = os.path.join(ROOT, 'backups')      # 2.08: Backup ZIPs, next to images (user's choice)
WEB = os.path.join(SYSTEM, 'web')
DATA = os.path.join(SYSTEM, 'data')
BACKUPS = os.path.join(SYSTEM, 'backups')
ORIGINALS = os.path.join(SYSTEM, 'originals')
STATE_FILE = os.path.join(DATA, 'order.json')
LAST_READ = os.path.join(DATA, 'last-read.bin')
CROPS_FILE = os.path.join(DATA, 'crops.json')
PREPARED = os.path.join(DATA, 'prepared')
IMG_EXT = ('.jpg', '.jpeg', '.png', '.bmp', '.gif', '.webp')
FILE_WARN_MB, FILE_MAX_MB = 20, 50        # 2.03: import asks above 20 MB, refuses above 50 MB
NO_USB = os.environ.get('BEAMBOX_NO_USB') == '1'   # tests only: never look for or talk to the badge
for d in (IMAGES, BACKUP_ZIPS, DATA, BACKUPS, ORIGINALS, PREPARED):
    os.makedirs(d, exist_ok=True)
if sys.stdout is None or sys.stderr is None:      # pythonw: no console
    sys.stdout = sys.stderr = open(os.path.join(DATA, 'helper.log'), 'a', encoding='utf-8', buffering=1)

lock = threading.Lock()
job = {'busy': False, 'name': '', 'progress': 0, 'error': None, 'done': 0, 'step': ''}
logs = []
gallery = None          # badge.Gallery of the last read
restart_now = False
last_seen = time.time()   # last time a page asked for the state
plugged = False           # badge seen on USB (normal mode)
last_job_end = 0.0
released_until = 0.0      # 0.132: badge left loader mode and is restarting; "safe to unplug" until then
quiet_until = 0.0         # 0.130: ignore a plug-in until then (only after a job whose restart was not seen)
queue = []                # 2.04: device operations waiting for the badge: dicts id, op, label, status, error, ...
queue_seq = 0


def log(msg):
    line = time.strftime('%H:%M:%S ') + msg
    logs.append(line)
    del logs[:-300]
    print(line, flush=True)


def tlog(msg):
    """Timing line: helper.log only (not the page's activity list). Used for speed work / case study."""
    print(time.strftime('%H:%M:%S ') + msg, flush=True)


def sha1(b):
    return hashlib.sha1(b).hexdigest()


def load_state():
    try:
        with open(STATE_FILE, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(st):
    tmp = STATE_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, STATE_FILE)


def added_time(path):
    """2.40: when the file came into images\\ (Windows creation time; a copy gets a new one, an edit keeps it)."""
    s = os.stat(path)
    return getattr(s, 'st_birthtime', s.st_ctime)


def natural(name):
    """Name order as in File Explorer: case ignored, numbers by value (2 before 10).
    2.164: name without extension first, so 'sunset - Copy.jpg' comes right after 'sunset.jpg'."""
    stem, ext = os.path.splitext(name.lower())
    return ([int(x) if x.isdigit() else x for x in re.split(r'(\d+)', stem)], ext)


def copy_birthtime(src, dst):
    """2.164: give the copy the original's exact Windows creation time, so 'date added' order keeps them side by side."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.windll.kernel32
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    def open_(p):   # 0x80|0x100 read+write attributes, share all, OPEN_EXISTING
        return k.CreateFileW(p, 0x180, 7, None, 3, 0x80, None)
    ft = wintypes.FILETIME()
    h = open_(src)
    try: k.GetFileTime(h, ctypes.byref(ft), None, None)
    finally: k.CloseHandle(h)
    h = open_(dst)
    try: k.SetFileTime(h, ctypes.byref(ft), None, None)
    finally: k.CloseHandle(h)


def folder_files():
    """Picture files in images\\. 2.40: sorted by date added (newest first) or by name, the user's choice
    (state 'folder_sort'); no manual order any more."""
    names = [n for n in os.listdir(IMAGES) if n.lower().endswith(IMG_EXT) and os.path.isfile(os.path.join(IMAGES, n))]
    if load_state().get('folder_sort') == 'name':
        return sorted(names, key=natural)
    return sorted(names, key=lambda n: (-added_time(os.path.join(IMAGES, n)), natural(n)))


_src_cache = {}


def source(name):
    """(bytes, sha1) of a file in images\\ - never modified by this tool."""
    p = os.path.join(IMAGES, name)
    st = os.stat(p)
    key = (name, st.st_mtime, st.st_size)
    if key not in _src_cache:
        data = open(p, 'rb').read()
        _src_cache[key] = (data, sha1(data))
    return _src_cache[key]


def load_crops():
    try:
        with open(CROPS_FILE, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def save_crops(c):
    with open(CROPS_FILE + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(c, f, indent=1)
    os.replace(CROPS_FILE + '.tmp', CROPS_FILE)


def passthrough(data):
    """A JPEG the badge can show as it is (baseline, square, up to 368)."""
    info = badge.jpeg_info(data)
    return bool(info and info[0] == info[1] and 0 < info[0] <= 368 and not info[2])


def output(name, crops=None):
    """What the badge gets for this picture: (jpeg bytes or None if not prepared yet, crop entry or None)."""
    data, h = source(name)
    crops = load_crops() if crops is None else crops
    e = crops.get(name)
    if e and e.get('src') == h and e.get('v') == 2:      # v2 = 360 visible area padded to 368 (0.7+)
        p = os.path.join(PREPARED, e['out'] + ('.bin' if e.get('anim') else '.jpg'))
        if os.path.exists(p):
            return open(p, 'rb').read(), e
    if passthrough(data):
        return data, None
    return None, None


def kib_on_badge(nbytes):
    """Space a file takes on the badge: whole 4 KiB clusters."""
    return (nbytes + badge.CL - 1) // badge.CL * 4


def state():
    """What the page shows. 2.42: no sync with My Folder any more (old Apply model removed): items are the folder
    files with "on badge" when the same picture is on My Device; badge is My Device as last read."""
    crops = load_crops()
    badge_hashes = {}
    if gallery:
        for n, j in gallery.pictures().items():
            badge_hashes[sha1(j)] = n
    items = []
    for name in folder_files():
        data, h = source(name)
        out, e = output(name, crops)
        oh = sha1(out) if out else None
        on = badge_hashes.get(oh) if oh else None
        items.append(dict(name=name, src=h, out=oh, ready=out is not None,
                          kib=kib_on_badge(len(badge.imb_wrap(out)) if out and not badge.is_anim(out) else len(out)) if out else 0,
                          status='on badge' if on else 'new' if out else 'preparing',
                          anim=bool(out and badge.is_anim(out)), frames=badge.anim_count(out) if out and badge.is_anim(out) else 0,
                          num=on, cropped=bool(e and e.get('settings')),
                          settings=(e or {}).get('settings')))
    b = None
    if gallery:
        pics = gallery.pictures()
        size_of, other_kib = {}, 0                       # space per PIC number; other files (system) never change
        for f in gallery.files:
            m = badge.PIC_RE.match(f['name'])
            if m and f['ext'] == 'BIN':
                size_of[int(m.group(1))] = len(f['chain']) * 4
            else:
                other_kib += len(f['chain']) * 4
        dn = device_names(gallery)
        b = dict(slots=[dict(num=n, slot=i + 1, hash=sha1(pics[n]) if n in pics else None,
                             name=dn.get(sha1(pics[n])) if n in pics else None,
                             anim=n in pics and badge.is_anim(pics[n]),
                             frames=badge.anim_count(pics[n]) if n in pics and badge.is_anim(pics[n]) else 0,
                             kib=size_of.get(n, 0)) for i, n in enumerate(gallery.slots)],
                 free_kib=gallery.free_bytes() // 1024,
                 total_kib=len(gallery.valid_clusters) * 4,
                 other_kib=other_kib,
                 max_slots=badge.MAX_SLOTS,
                 read_at=time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(LAST_READ)))
                 if os.path.exists(LAST_READ) else None)
    st = load_state()
    return dict(version=VERSION, plugged=plugged, released=time.time() < released_until,
                page=os.path.getmtime(os.path.join(WEB, 'index.html')), images_dir=IMAGES, items=items, badge=b,
                job=job, log=logs[-80:], queue=queue_view(), welcomed=bool(st.get('welcomed')),
                folder_sort=st.get('folder_sort') or 'date')


# ---------- USB jobs ----------

def run_job(name, fn, *args):
    with lock:
        if job['busy']:
            raise RuntimeError('Busy with: ' + job['name'])
        job.update(busy=True, name=name, progress=0, error=None, step='', restart_step=None, phase='work')

    def worker():
        back = left = False          # 2.33: left was unset when the job failed, so the finally crashed and busy stayed on
        try:
            t0 = time.perf_counter()
            tlog(f'TIMING job "{name}" start')
            fn(*args)
            t1 = time.perf_counter()
            left = wait_left()
            back = left or wait_back()
            t2 = time.perf_counter()
            tlog(f'TIMING job "{name}": work {t1 - t0:.2f} s; '
                 + (f'badge left transfer mode {t2 - t1:.2f} s (released: safe to unplug)' if left
                    else f'did not leave transfer mode in 3 s, waited for normal USB mode {t2 - t1:.2f} s')
                 + f'; total {t2 - t0:.2f} s (plugged={plugged})')
            log(name + ': done.')
        except Exception as e:
            job['error'] = str(e)
            log(name + ' FAILED: ' + str(e))
            traceback.print_exc()
        finally:
            global last_job_end, quiet_until, released_until
            last_job_end = time.time()
            released_until = 0.0
            # 0.130: was "ignore any plug-in for 45 s after every job", which also hid a real unplug + replug by the user.
            # If the badge came back after our restart, plugged is already True, so a real replug is seen as off -> on.
            # Only if we did not see it come back (job failed, or restart slower than 20 s) can our own restart still
            # show up as a plug-in, so only then keep the 45 s quiet time.
            quiet_until = 0.0 if back else last_job_end + 45
            if left:
                # 0.132: the badge is restarting (off USB ~12 s if left in). Safe to unplug now; if unplugged before
                # it is back, the screen stays black and its power button starts it normally (tested 5/5, 2026-12-13).
                # For 20 s keep showing it as connected and do not read it when it comes back by itself.
                released_until = quiet_until = last_job_end + 20
            job['busy'] = False
            job['done'] += 1
    threading.Thread(target=worker, daemon=True).start()


def steps(n, i, text):
    """Show step i of n in the busy dialog; the last step of every job is always "Restarting the badge"."""
    job.update(step=f'({i}/{n}) {text}', restart_step=f'({n}/{n}) Restarting the badge')


def wait_left(limit=3):
    """0.132: after the reset, wait only until the badge has left loader mode (USB 3442 gone, ~0.15 s).
    No disk access, nothing sent. False if it is still in loader mode after `limit` s."""
    global plugged
    job.update(step=job.get('restart_step') or 'Restarting the badge', progress=100, phase='restart')
    t0 = time.time()
    while time.time() - t0 < limit:
        try:
            if not jlusb.badge_on_usb(('3442',)):
                plugged = True                  # shown as connected while it restarts (released_until)
                return True
        except Exception:
            pass
        time.sleep(0.05)
    return False


def wait_back(limit=20):
    """After a job the badge restarts (reset). Keep the overlay until it is back in normal USB mode,
    so the page never shows "no badge" for a few seconds right after a job."""
    global plugged
    job.update(step=job.get('restart_step') or 'Restarting the badge', progress=100,   # numbered by steps(): (n/n)
               phase='restart')   # 0.127: the page drops the full-screen dialog and shows the pictures; job stays busy (no new job, no unplug)
    t0 = time.time()
    while time.time() - t0 < limit:
        try:
            path, product = jlusb.find_badge()
        except Exception:
            path, product = None, None
        if path and product.startswith('UDISK'):
            plugged = True
            return True
        time.sleep(0.5)
    plugged = False
    return False


def open_badge():
    if NO_USB:
        raise RuntimeError('USB is off in this test copy (BEAMBOX_NO_USB=1).')
    for attempt in range(2):
        b = jlusb.Badge(log=log, tlog=tlog)
        try:
            b.open()
            return b
        except Exception as e:
            b.close()
            if attempt:
                raise
            log('Retrying connection (' + str(e) + ')...')
            time.sleep(0.3)     # 0.133: was 2 s; the badge answers again at once (retry connected in 0.01 s, 2026-12-14)


def runs(sectors, limit):
    """Sorted sector numbers -> (first, count) runs of neighbours, each at most `limit` long."""
    out = []
    for s in sorted(sectors):
        if out and out[-1][0] + out[-1][1] == s and out[-1][1] < limit:
            out[-1][1] += 1
        else:
            out.append([s, 1])
    return out


def smart_read(b, scope):
    """0.131 smart connect: ask the badge for a checksum of each 4 KiB sector (FC20, read only) and read
    only the sectors that differ from the last full read (last-read.bin). Gives the same image as full_read.
    scope 'full': all 8 MiB are checked (backups, import, Apply).
    scope 'used': only what the gallery uses: settings log + FAT + directory (read directly) and the
    clusters of the files in the directory (checked). Used for the plug-in read; sectors outside stay as
    last read, which nothing in the gallery looks at. Falls back to full_read with no usable last read."""
    try:
        img = bytearray(open(LAST_READ, 'rb').read())
        if len(img) != badge.FLASH_SIZE:
            raise ValueError('size')
    except Exception:
        return full_read(b)
    S = jlusb.SECTOR
    t0 = time.perf_counter()
    if scope == 'used':
        log('Checking the badge for changes...')
        for a, n in ((badge.VM_START, badge.VM_END - badge.VM_START), (badge.FAT, badge.DATA - badge.FAT)):
            img[a:a + n] = b.read(a, n)
        job['progress'] = 5
        try:
            files = badge.Gallery(img).files                   # chains from the badge's own FAT + directory
        except ValueError:
            return full_read(b)
        check = {(badge.DATA + (c - 2) * badge.CL) // S for f in files for c in f['chain']}
        check = {s for s in check if s * S < badge.FLASH_SIZE}
    else:
        log('Checking the whole badge for changes...')
        check = set(range(badge.FLASH_SIZE // S))
    t1 = time.perf_counter()
    changed, done = [], 0
    for first, count in runs(check, jlusb.SUM_MAX):
        got = b.sums(first * S, count)
        changed += [first + i for i, v in enumerate(got) if v != jlusb.word_sum(img[(first + i) * S:(first + i + 1) * S])]
        done += count
        job['progress'] = 5 + int(done * 75 / max(1, len(check)))
    t2 = time.perf_counter()
    for first, count in runs(changed, 64):
        img[first * S:(first + count) * S] = b.read(first * S, count * S)
    t3 = time.perf_counter()
    job['progress'] = 100
    tlog(f'TIMING smart read ({scope}): direct reads {t1 - t0:.2f} s; checked {len(check)} sectors in {t2 - t1:.2f} s; '
         f'changed {len(changed)} sectors read in {t3 - t2:.2f} s; total {t3 - t0:.2f} s')
    if changed:
        log(f'{len(changed)} changed block(s) read from the badge.')
    g = badge.Gallery(img)
    with open(LAST_READ + '.tmp', 'wb') as f:
        f.write(img)
    os.replace(LAST_READ + '.tmp', LAST_READ)
    return g


def full_read(b):
    total = badge.FLASH_SIZE
    got = [0]

    def prog(n):
        got[0] += n
        job['progress'] = int(got[0] * 100 / total)
    log('Reading the badge memory (8 MB)...')
    t = time.perf_counter()
    img = b.read(0, total, prog)
    dt = time.perf_counter() - t
    tlog(f'TIMING full read {total // 1024} KiB in {dt:.2f} s ({total / 1024 / dt:.0f} KiB/s, block {b.read_max} B)')
    g = badge.Gallery(img)
    with open(LAST_READ + '.tmp', 'wb') as f:
        f.write(img)
    os.replace(LAST_READ + '.tmp', LAST_READ)
    return g


def make_backup(g, why):
    stamp = datetime.datetime.now().strftime('%Y-%m-%d %H-%M-%S')
    d = os.path.join(BACKUPS, f'{stamp} {why}')
    os.makedirs(os.path.join(d, 'pictures'), exist_ok=True)
    with open(os.path.join(d, 'badge-flash-8MB.bin'), 'wb') as f:
        f.write(g.img)
    pics = g.pictures()
    lines = []
    for i, n in enumerate(g.slots, 1):
        if n in pics:
            fn = f'{i:02d} PIC{n}' + ('.anim.bin' if badge.is_anim(pics[n]) else '.jpg')
            with open(os.path.join(d, 'pictures', fn), 'wb') as f:
                f.write(pics[n])
        lines.append(f'slot {i}: PIC{n}' + ('' if n in pics else ' (missing)'))
    with open(os.path.join(d, 'slots.txt'), 'w') as f:
        f.write('\n'.join(lines) + '\n')
    log(f'Backup saved: system\\backups\\{stamp} {why}')
    return d


def job_wake():
    """The badge was left in its USB loader (unplugged during a job, or a reset that did not take): restart it."""
    steps(2, 1, 'Connecting to the badge')
    b = open_badge()
    try:
        log('Badge was stuck in USB loader mode. Restarting it...')
    finally:
        b.reset()
        b.close()
    log('Badge restarted.')


def job_read():
    global gallery
    steps(3, 1, 'Connecting to the badge')
    b = open_badge()
    try:
        steps(3, 2, 'Reading the data from the badge')
        gallery = smart_read(b, 'used')
        log(f'Badge has {len(gallery.slots)} pictures, {gallery.free_bytes() // 1024} KB free.')
    finally:
        b.reset()
        b.close()


def backup_zip(gifs):
    """2.07: My Device as last read, as a ZIP: backups\\YYYYMMDD_HHMM_backup.zip (2.08: was the images folder).
    Pictures numbered in device order, with their My Folder name when known (01_Name.jpg, else 01.jpg).
    Animations come as GIFs made by the page from the badge frames (gifs: {num: base64}).
    last-read.txt says when the device was read. Works without the badge."""
    if gallery is None:
        raise ValueError('My Device has not been read yet. Plug in the badge once.')
    read_at = time.localtime(os.path.getmtime(LAST_READ)) if os.path.exists(LAST_READ) else time.localtime()
    pics = gallery.pictures()
    crops = load_crops()
    name_of = {}
    for n in folder_files():
        out, _ = output(n, crops)
        if out:
            name_of.setdefault(sha1(out), os.path.splitext(n)[0])
    path = unique(os.path.join(BACKUP_ZIPS, time.strftime('%Y%m%d_%H%M', time.localtime()) + '_backup.zip'))
    lines, count = [], 0
    with zipfile.ZipFile(path + '.tmp', 'w', zipfile.ZIP_DEFLATED) as z:
        for i, n in enumerate(gallery.slots, 1):
            d = pics.get(n)
            if d is None:
                lines.append(f'{i:02d}: missing on the device')
                continue
            nm = device_names(gallery).get(sha1(d)) or name_of.get(sha1(d))
            stem = f'{i:02d}' + (f'_{nm}' if nm else '')
            if badge.is_anim(d):
                g = gifs.get(str(n))
                if not g:
                    lines.append(f'{i:02d}: animation not exported')
                    continue
                z.writestr(stem + '.gif', base64.b64decode(g))
            else:
                z.writestr(stem + '.jpg', d)
            count += 1
        z.writestr('last-read.txt', f'Device read on {time.strftime("%Y-%m-%d %H:%M", read_at)}\n'
                   f'{len(gallery.slots)} pictures on the device, {count} in this backup\n'
                   + ''.join(x + '\n' for x in lines))
    os.replace(path + '.tmp', path)
    log(f'Backup saved: backups\\{os.path.basename(path)} ({count} pictures).')
    return os.path.basename(path)


# ---------- 2.04 queue: device operations done in the background, in order ----------

def device_names(g):
    """2.17: name of each picture on My Device, by picture hash. Set when it is sent; pictures already there
    get the name of the My Folder picture with the same content the first time they are seen. Kept in the
    helper's state, so a name stays when the file leaves My Folder or is renamed there."""
    st = load_state()
    names = st.get('device_names', {})
    pics = g.pictures()
    missing = [sha1(pics[n]) for n in g.slots if n in pics and sha1(pics[n]) not in names]
    if missing:
        crops = load_crops()
        for f in folder_files():
            out, _ = output(f, crops)
            if out and sha1(out) in missing:
                names.setdefault(sha1(out), os.path.splitext(f)[0])
        if any(h in names for h in missing):
            st['device_names'] = names
            save_state(st)
    return names


def queue_add(op, label, **args):
    global queue_seq
    with lock:
        queue_seq += 1
        q = dict(id=queue_seq, op=op, label=label, status='waiting', error=None, t=time.time(), **args)
        queue.append(q)
        done = [x for x in queue if x['status'] in ('done', 'failed', 'cancelled')]
        for x in done[:-20]:                        # keep the last 20 finished ones for the list
            queue.remove(x)
    log(f'Queued: {label}')
    return q


def queue_view():
    return [dict(id=q['id'], op=q['op'], label=q['label'], status=q['status'], error=q['error'],
                 name=q.get('name'), hash=q.get('hash'), hashes=q.get('hashes')) for q in queue]


def apply_op(items, q, crops):
    """items: list of dicts kind ('keep' n | 'new' data), hash. Changes it in place as operation q asks."""
    if q['op'] == 'send':
        if not os.path.isfile(os.path.join(IMAGES, q['name'])):
            raise ValueError(f'"{q["name"]}" is not in My Folder any more.')
        out, _ = output(q['name'], crops)
        if out is None:
            raise ValueError(f'"{q["name"]}" is not ready (still being prepared, or gone from My Folder).')
        items.append(dict(kind='new', val=out, hash=sha1(out)))
        q['out_hash'] = sha1(out)                   # 2.33: a reorder names a waiting send as "q:<id>"
        st = load_state()
        st.setdefault('device_names', {})[sha1(out)] = os.path.splitext(q['name'])[0]
        save_state(st)
    elif q['op'] == 'delete':
        same = [i for i, it in enumerate(items) if it['hash'] == q['hash']]
        if not same:
            raise ValueError('This picture is not on My Device any more.')
        k = q.get('nth') or 0                       # 2.14: the same picture twice: delete the copy that was dropped
        del items[same[min(k, len(same) - 1)]]
    elif q['op'] == 'order':
        rest, out = list(items), []
        sent = {f"q:{x['id']}": x.get('out_hash') for x in queue if x['op'] == 'send'}
        for h in q['hashes']:
            h = sent.get(h) if h.startswith('q:') else h    # 2.33: a picture that was still waiting to be sent
            for it in rest:
                if it['hash'] == h:
                    out.append(it)
                    rest.remove(it)
                    break
        items[:] = out + rest                       # pictures the new order does not name stay at the end
    else:
        raise ValueError('Unknown operation ' + q['op'])


def take_waiting():
    with lock:
        batch = [q for q in queue if q['status'] == 'waiting']
        for q in batch:
            q['status'] = 'working'
    return batch


def write_block(b, a, d, tries=3):
    """2.43: write one block and read it back. A random USB error (WinError 31, 1-2 per session, seen once in a
    write on 2026-12-14) is retried: writing the same bytes to the same place again gives the same result."""
    for k in range(tries):
        try:
            b.write(a, d)
            if b.read(a, len(d)) == d:
                return
            err = f'Verify failed at 0x{a:X}.'
        except jlusb.USBError as e:
            err = str(e)
        if k < tries - 1:
            log(f'Retrying write at 0x{a:X} ({err})...')
            time.sleep(0.3)
    raise IOError(f'{err} Your backup is in system\\backups.')


def run_batch(b, g, batch, rnd):
    """One batch on an open badge whose content is g: plan once, write safely, read back, check. Returns the new g."""
    global gallery
    pics = g.pictures()
    items = [dict(kind='keep', val=n, hash=sha1(pics[n]) if n in pics else None) for n in g.slots]
    crops = load_crops()
    for q in batch:
        try:
            apply_op(items, q, crops)
        except (ValueError, OSError) as e:          # this operation only: the others still run
            q.update(status='failed', error=str(e))
            log(f'{q["label"]} FAILED: {e}')
    if len(items) > badge.MAX_SLOTS:
        raise ValueError(f'My Device holds at most {badge.MAX_SLOTS} pictures.')
    desired = [(it['kind'], it['val']) for it in items]
    writes, _ = badge.plan(g, desired)
    more = f' (more changes, {rnd})' if rnd > 1 else ''
    if writes:
        steps(5, 3, f'Writing ({len(writes)} blocks){more}')
        for i, (a, d) in enumerate(writes):
            badge.check_allowed(a, len(d))
            write_block(b, a, d)
            job['progress'] = int((i + 1) * 100 / len(writes))
        steps(5, 4, f'Checking the badge{more}')
        g = smart_read(b, 'full')
        gallery = g
        pics = g.pictures()
        got = [sha1(pics[n]) if n in pics else None for n in g.slots]
        if got != [it['hash'] for it in items]:
            raise IOError('My Device does not match after writing. Your backup is in system\\backups.')
    for q in batch:
        if q['status'] == 'working':
            q['status'] = 'done'
    log(f'Device now shows {len(g.slots)} pictures.')
    return g


def job_queue():
    """Run every waiting operation in one badge session: read, back up, then batches until nothing waits.
    2.14: changes added while a batch runs are done in the same session (no restart and no 20 s pause between)."""
    global gallery
    batch = take_waiting()
    if not batch:
        return
    steps(5, 1, 'Connecting to the badge')
    try:
        b = open_badge()
    except Exception:
        for q in batch:                             # 2.33: badge not reached, nothing written: they wait for the badge
            if q['status'] == 'working':
                q['status'] = 'waiting'
        raise
    try:
        steps(5, 2, 'Reading the data from the badge')
        g = smart_read(b, 'full')
        gallery = g
        make_backup(g, 'before device changes')
        rnd = 1
        while batch:
            try:
                g = run_batch(b, g, batch, rnd)
            except Exception as e:
                for q in batch:
                    if q['status'] == 'working':
                        q.update(status='failed', error=str(e))
                raise
            batch = take_waiting()
            rnd += 1
            if batch:
                tlog(f'TIMING queue: {len(batch)} more change(s) joined the open session (round {rnd})')
    finally:
        b.reset()
        b.close()


def watch_queue():
    """Start the queue when the badge is plugged in, idle and not restarting."""
    while True:
        time.sleep(0.5)
        if not plugged or job['busy'] or time.time() < released_until or gallery is None:
            continue
        if any(q['status'] == 'waiting' for q in queue):
            try:
                run_job('Device changes', job_queue)
            except RuntimeError:
                pass


def to_recycle_bin(path):
    """2.52: move a file to the Windows Recycle Bin (the user can restore it there). No dialogs."""
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [('hwnd', wintypes.HWND), ('wFunc', wintypes.UINT), ('pFrom', wintypes.LPCWSTR),
                    ('pTo', wintypes.LPCWSTR), ('fFlags', ctypes.c_ushort), ('fAnyOperationsAborted', wintypes.BOOL),
                    ('hNameMappings', ctypes.c_void_p), ('lpszProgressTitle', wintypes.LPCWSTR)]
    FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 3, 0x4, 0x10, 0x40, 0x400
    op = SHFILEOPSTRUCTW(None, FO_DELETE, os.path.abspath(path) + '\0', None,
                         FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI, False, None, None)
    r = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if r or op.fAnyOperationsAborted or os.path.exists(path):
        raise OSError(f'Could not move it to the Recycle Bin (code {r}).')


def unique(path):
    base, ext = os.path.splitext(path)
    k = 2
    while os.path.exists(path):
        path = f'{base} ({k}){ext}'
        k += 1
    return path


# ---------- HTTP ----------

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype='application/json'):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path in ('/', '/index.html'):
                return self.send(200, open(os.path.join(WEB, 'index.html'), 'rb').read(), 'text/html; charset=utf-8')
            if u.path.startswith('/assets/'):   # 2.138 the user's SVG files in web/assets (read only, file name only)
                n = os.path.basename(u.path); p = os.path.join(WEB, 'assets', n)
                if n.endswith('.svg') and os.path.isfile(p):
                    return self.send(200, open(p, 'rb').read(), 'image/svg+xml')
                return self.send(404, {'error': 'not found'})
            if u.path == '/api/ping':
                return self.send(200, {'app': 'rondis', 'version': VERSION})
            if u.path == '/api/state':
                global last_seen
                last_seen = time.time()
                return self.send(200, state())
            if u.path == '/api/img':
                name = os.path.basename(q['name'][0])
                p = os.path.join(IMAGES, name)
                ext = os.path.splitext(name)[1].lower().strip('.')
                return self.send(200, open(p, 'rb').read(), 'image/' + ('jpeg' if ext in ('jpg', 'jpeg') else ext))
            if u.path == '/api/prep':
                out, _ = output(os.path.basename(q['name'][0]))
                if out is None:
                    return self.send(404, {'error': 'not prepared'})
                return self.send(200, badge.anim_first_frame(out) if badge.is_anim(out) else out, 'image/jpeg')
            if u.path in ('/api/badgeanim', '/api/prepanim'):   # animation: frame count + interval (ms)
                d = gallery.pictures()[int(q['num'][0])] if u.path == '/api/badgeanim' else output(os.path.basename(q['name'][0]))[0]
                return self.send(200, {'count': badge.anim_count(d), 'interval': struct.unpack_from('<I', d, 12)[0]})
            if u.path in ('/api/badgeframe', '/api/prepframe'):  # one frame of it (2.30: prep* = My Folder picture, for Preview)
                d = gallery.pictures()[int(q['num'][0])] if u.path == '/api/badgeframe' else output(os.path.basename(q['name'][0]))[0]
                i = int(q['i'][0])
                o = struct.unpack_from('<I', d, 44 + 16 * i)[0]
                jo, jl = struct.unpack_from('<II', d, o + 16)
                return self.send(200, d[jo:jo + jl], 'image/jpeg')
            if u.path == '/api/badgeimg':
                n = int(q['num'][0])
                d = gallery.pictures()[n]
                return self.send(200, badge.anim_first_frame(d) if badge.is_anim(d) else d, 'image/jpeg')
            return self.send(404, {'error': 'not found'})
        except Exception as e:
            return self.send(500, {'error': str(e)})

    def do_POST(self):
        u = urlparse(self.path)
        try:
            n = int(self.headers.get('Content-Length') or 0)
            body = json.loads(self.rfile.read(n) or b'{}')
            if self.headers.get('Origin') not in (None, f'http://127.0.0.1:{PORT}', f'http://localhost:{PORT}'):
                return self.send(403, {'error': 'forbidden'})
            p = u.path
            if p == '/api/read':
                run_job('Read badge', job_read)
            elif p == '/api/welcomed':       # 2.12: first-start dialog acknowledged (Niji only, as is)
                st = load_state()
                st['welcomed'] = time.strftime('%Y-%m-%d %H:%M')
                save_state(st)
                log('First-start notice acknowledged.')
            elif p == '/api/backupzip':      # 2.07: from the last read, no badge needed
                return self.send(200, {'ok': True, 'name': backup_zip(body.get('gifs') or {})})
            elif p == '/api/queue/add':      # 2.04: {op:'send', name} | {op:'delete', hash} | {op:'order', hashes}
                if not plugged:              # 2.89: nothing on My Device changes while the badge is unplugged (user)
                    raise ValueError('Plug in the badge first. My Device cannot be changed while it is unplugged.')
                op = body.get('op')
                if op == 'send':
                    name = os.path.basename(body['name'])
                    if name not in folder_files():
                        raise ValueError(f'"{name}" is not in My Folder.')
                    q = queue_add('send', f'Send "{name}"', name=name)
                elif op == 'delete':
                    h = str(body['hash'])            # 2.146 refuse a delete when every copy of this picture already waits to be deleted
                    if gallery:
                        pics = gallery.pictures()
                        copies = sum(1 for n in gallery.slots if n in pics and sha1(pics[n]) == h)
                        with lock:
                            waiting = sum(1 for x in queue if x['op'] == 'delete' and x.get('hash') == h and x['status'] in ('waiting', 'working'))
                        if waiting >= copies:
                            raise ValueError('This picture is already waiting to be deleted.')
                    q = queue_add('delete', body.get('label') or 'Delete a picture', hash=str(body['hash']), nth=int(body.get('nth') or 0))
                elif op == 'order':
                    hashes = [str(h) for h in body['hashes']]
                    with lock:                       # 2.06: several drags in a row = one waiting "New order"
                        last = queue[-1] if queue else None
                        if last and last['op'] == 'order' and last['status'] == 'waiting':
                            last['hashes'] = hashes
                            q = last
                        else:
                            q = None
                    if q is None:
                        q = queue_add('order', 'New order', hashes=hashes)
                else:
                    raise ValueError('Unknown operation.')
                return self.send(200, {'ok': True, 'id': q['id']})
            elif p == '/api/queue/cancel':   # only a waiting operation can be cancelled
                with lock:
                    for q in queue:
                        if q['id'] == body.get('id') and q['status'] == 'waiting':
                            q['status'] = 'cancelled'
                            break
                    else:
                        raise ValueError('This operation has already started or finished.')
            elif p == '/api/foldersort':     # 2.40: My Folder sorted by 'date' (added, newest first) or 'name'
                st = load_state()
                st['folder_sort'] = 'name' if body.get('by') == 'name' else 'date'
                save_state(st)
            elif p == '/api/upload':        # a file dropped or picked in the page: copied byte for byte
                name = os.path.basename(body['name']).strip() or 'picture.png'
                if not name.lower().endswith(IMG_EXT):
                    raise ValueError(f'"{name}" is not a picture file.')
                data = base64.b64decode(body['data'])
                if len(data) > FILE_MAX_MB * 1024 * 1024:
                    raise ValueError(f'"{name}" is {len(data) / 1048576:.0f} MB. RONDISPLAY takes files up to {FILE_MAX_MB} MB.')
                target = unique(os.path.join(IMAGES, name))
                with open(target, 'wb') as f:
                    f.write(data)
                log(f'Added "{os.path.basename(target)}" (copied, original kept).')
                return self.send(200, {'ok': True, 'name': os.path.basename(target)})
            elif p == '/api/prepared':      # the page made the badge JPEG for a picture (crop settings)
                name = os.path.basename(body['name'])
                _, h = source(name)
                if body.get('src') != h:
                    raise ValueError('The file changed meanwhile. Try again.')
                anim = 'frames' in body          # animated GIF: one 368x368 JPEG per frame
                if anim:
                    frames = [base64.b64decode(x) for x in body['frames']]
                    if not frames or not all(badge.jpeg_info(j) for j in frames):
                        raise ValueError('bad animation frames')
                    data = badge.make_anim(frames, max(20, min(10000, int(body.get('interval') or 100))))
                else:
                    data = base64.b64decode(body['jpeg'])
                    if not badge.jpeg_info(data):
                        raise ValueError('not a JPEG')
                oh = sha1(data)
                with open(os.path.join(PREPARED, oh + ('.bin' if anim else '.jpg')), 'wb') as f:
                    f.write(data)
                c = load_crops()
                c[name] = {'src': h, 'out': oh, 'settings': body.get('settings'), 'v': 2, 'anim': anim}
                save_crops(c)
                if body.get('settings'):
                    log(f'Crop saved for "{name}".')
            elif p == '/api/reset':         # back to the original picture (automatic crop if needed)
                name = os.path.basename(body['name'])
                c = load_crops()
                c.pop(name, None)
                save_crops(c)
                log(f'"{name}" reset to the original.')
            elif p == '/api/trash':          # 2.52: delete a My Folder picture = Windows Recycle Bin
                name = os.path.basename(body['name'])
                path = os.path.join(IMAGES, name)
                if name not in folder_files():
                    raise ValueError(f'"{name}" is not in My Folder.')
                to_recycle_bin(path)
                c = load_crops()
                if c.pop(name, None) is not None:
                    save_crops(c)
                log(f'Moved "{name}" from My Folder to the Recycle Bin.')
            elif p == '/api/rename':
                old = os.path.basename(body['name'])
                new = os.path.basename(body['to']).strip()
                if not new.lower().endswith(IMG_EXT):
                    new += os.path.splitext(old)[1]
                if os.path.exists(os.path.join(IMAGES, new)):
                    raise ValueError('My Folder already has a picture with that name.')
                os.rename(os.path.join(IMAGES, old), os.path.join(IMAGES, new))
                c = load_crops()
                if old in c:
                    c[new] = c.pop(old)
                    save_crops(c)
                return self.send(200, {'ok': True, 'name': new})
            elif p == '/api/duplicate':   # 2.164 one picture: 'name - Copy.ext', then 'name - Copy (2).ext', ...
                old = os.path.basename(body['name'])
                src = os.path.join(IMAGES, old)
                if not os.path.isfile(src):
                    raise ValueError('That picture is no longer in My Folder.')
                stem, ext = os.path.splitext(old)
                new, n = f'{stem} - Copy{ext}', 2
                while os.path.exists(os.path.join(IMAGES, new)):
                    new, n = f'{stem} - Copy ({n}){ext}', n + 1
                shutil.copy2(src, os.path.join(IMAGES, new))
                try:
                    copy_birthtime(src, os.path.join(IMAGES, new))
                except Exception:
                    pass
                c = load_crops()
                if old in c:
                    c[new] = dict(c[old]) if isinstance(c[old], dict) else c[old]
                    save_crops(c)
                return self.send(200, {'ok': True, 'name': new})
            elif p == '/api/openfolder':
                os.startfile(IMAGES if body.get('which') != 'backups' else BACKUPS)
            elif p == '/api/quit':
                self.send(200, {'ok': True})
                threading.Thread(target=lambda: (time.sleep(0.5), os._exit(0)), daemon=True).start()
                return
            else:
                return self.send(404, {'error': 'not found'})
            return self.send(200, {'ok': True})
        except Exception as e:
            return self.send(400, {'error': str(e)})


def main():
    global gallery, plugged
    if os.path.exists(LAST_READ):
        try:
            gallery = badge.Gallery(open(LAST_READ, 'rb').read())
        except Exception:
            gallery = None
    log(f'RONDISPLAY v{VERSION} ready on http://127.0.0.1:{PORT}/')
    if '--restart' in sys.argv:
        # restart after a code change: the badge did not just get plugged in, so do not read it by surprise
        # (2026-12-13: the page said "Safe to unplug", the restarted helper started a read, the user unplugged -> stuck badge)
        try:
            path, product = jlusb.find_badge()
            plugged = bool(path) and product.startswith('UDISK')
        except Exception:
            pass
    class Server(ThreadingHTTPServer):
        allow_reuse_address = False        # on Windows reuse would let a 2nd helper share the port

        def server_bind(self):
            import socket
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()
    srv = None
    for _ in range(20):                      # after a restart the old helper may need a moment to let go
        try:
            srv = Server(('127.0.0.1', PORT), H)
            break
        except OSError:
            time.sleep(0.25)
    if srv is None:
        log('Another RONDISPLAY helper is already running. Exiting.')
        return
    threading.Thread(target=watch_code, args=(srv,), daemon=True).start()
    threading.Thread(target=watch_idle, args=(srv,), daemon=True).start()
    if not NO_USB:
        threading.Thread(target=watch_plug, daemon=True).start()
        threading.Thread(target=watch_queue, daemon=True).start()
    srv.serve_forever()
    srv.server_close()
    if restart_now:
        import subprocess
        subprocess.Popen([sys.executable, os.path.abspath(__file__), '--restart'], cwd=SYSTEM)
    os._exit(0)


def watch_plug():
    """Read the badge by itself once each time it is plugged in."""
    global plugged
    stuck_since = None
    while True:
        time.sleep(0.5)                                      # 0.129: was 3 s
        if job['busy'] or time.time() < released_until:     # 0.132: restarting after our job, nothing to read
            continue
        try:
            # cheap USB list check first (no disk access); the full disk scan only when a badge is on USB
            path, product = jlusb.find_badge() if jlusb.badge_on_usb() else (None, None)
        except Exception:
            continue
        if path and product.startswith('UBOOT') and time.time() - last_job_end > 10:
            stuck_since = stuck_since or time.time()         # in loader mode for 6 s with no job running
            if time.time() - stuck_since >= 6:
                stuck_since = None
                try:
                    run_job('Waking up the badge', job_wake)
                except RuntimeError:
                    pass
            continue
        stuck_since = None
        now = bool(path) and product.startswith('UDISK')
        if now and not plugged and time.time() > quiet_until:   # quiet only if our own restart was not seen (0.130)
            tlog('TIMING plug detected (checked every 0.5 s, so 0-0.5 s after Windows showed the badge)')
            try:
                run_job('USB connected', job_read)
            except RuntimeError:
                pass
        plugged = now


def watch_idle(srv, idle=90):
    """Stop the helper when no page has been open for a while (never during a badge job)."""
    while True:
        time.sleep(5)
        if not job['busy'] and time.time() - last_seen > idle and not restart_now:
            log('No page open. Stopping the helper.')
            srv.shutdown()
            return


def code_stamp():
    return {f: os.path.getmtime(os.path.join(APP, f)) for f in os.listdir(APP) if f.endswith('.py')}


def watch_code(srv):
    """Restart the helper when its code changes (never during a badge job)."""
    seen = code_stamp()
    while True:
        time.sleep(1)
        now = code_stamp()
        if now == seen or job['busy']:
            continue
        time.sleep(0.5)                      # let the editor finish writing
        try:
            for f in now:
                with open(os.path.join(APP, f), encoding='utf-8') as fh:
                    compile(fh.read(), f, 'exec')       # syntax check only
        except Exception as e:
            log('Code changed but has an error, not restarting: ' + str(e).splitlines()[-1])
            seen = code_stamp()
            continue
        global restart_now
        log('Code changed. Restarting the helper...')
        restart_now = True
        srv.shutdown()                       # main thread then frees the port and starts the new helper
        return


if __name__ == '__main__':
    main()
