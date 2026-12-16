"""Build the Windows archive from explicitly selected files. No USB access."""
from pathlib import Path
import argparse, hashlib, io, json, struct, subprocess, tempfile, zipfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
LOADER = SRC / 'loader'
DIST = ROOT / 'dist'
NAME = 'RONDISPLAY-v2.183-Windows.zip'
BIN = 'rondis-loader-v10-s-div2-sums2.bin'
SDK_URL = 'https://raw.githubusercontent.com/Jieli-Tech/fw-Bootloader/main/user_boot/include_lib/liba/br28/uboot.a'
PY_URL = 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip'
SDK_HASH = '3bf1d44e0c7f4194a90f6369201bc861e8f3d2e0b9a68a42f70f45e40c761545'
PY_HASH = '8d3f33be9eb810f23c102f08475af2854e50484b8e4e06275e937be61ce3d2fb'
BIN_HASH = 'c86b8b1cce1c5a5eb0a19aac4ef09c8c48e5ea7f80a00525deba2fb1cbf0d6d1'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked(data, expected, label):
    if digest(data) != expected:
        raise ValueError(f'Unexpected SHA-256 for {label}')
    return data


def dependency(path, url, expected):
    if path:
        data = path.read_bytes()
    else:
        with urlopen(url, timeout=60) as response:
            data = response.read()
    return checked(data, expected, url)


def compile_loader(tools, sdk):
    flags = ('-target pi32v2 -mcpu=r3 -Oz -std=c11 -ffreestanding -fno-builtin '
             '-fno-stack-protector -fno-pic -fno-pie -fno-unwind-tables '
             '-fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections '
             '-Wall -Wextra -Werror -I. -DRONDIS_STAGE=4 -DRONDIS_WDT_FEED=0 '
             '-DRONDIS_COMPACT=1 -DRONDIS_SINGLE_READ=1 -DRONDIS_CLK_DIV=2u '
             '-DRONDIS_SUMS=2').split()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        lib = out / 'uboot.a'
        lib.write_bytes(sdk)
        objects = []
        for name in ('start', 'loader', 'sdk-nor', 'sdk-support', 'diagnostic', 'reset'):
            obj = out / (name + '.o')
            subprocess.run([tools/'clang.exe', *flags, '-c', name+'-v08.c', '-o', obj],
                           cwd=LOADER, check=True)
            objects.append(obj)
        elf = out / 'loader.elf'
        subprocess.run([tools/'ld.lld.exe', '-T', 'rondis-v08.ld', '-T', 'sdk-rom-v08.ld',
                        '--gc-sections', '--no-undefined', '-o', elf, *objects, lib],
                       cwd=LOADER, check=True)
        subprocess.run([tools/'llvm-objcopy.exe', '-O', 'binary', elf, out/BIN], check=True)
        return checked((out/BIN).read_bytes(), BIN_HASH, BIN)


def write(z, name, data=b'', rank=0):
    # Fixed times, no local account or directory metadata. Seed creation order
    # for extractors that honor NTFS timestamps. Other extractors may reorder.
    info = zipfile.ZipInfo('RONDISPLAY/' + name, (2026, 12, 16, 0, 0, 2*rank))
    info.create_system = 0
    info.external_attr = 16 if name.endswith('/') else 32
    if rank:
        ft = 134103168000000000 + rank * 20000000
        info.extra = struct.pack('<HHIHHQQQ', 10, 32, 0, 1, 24, ft, ft, ft)
    z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def samples(z, folder):
    write(z, 'images/')
    if folder is None:
        return
    manifest = json.loads((ROOT/'tools/sample-manifest.json').read_text('utf8'))
    crops = {}
    for rank, entry in enumerate(reversed(manifest), 1):
        name, crop = entry['name'], entry['crop']
        if Path(name).name != name or not name.lower().endswith(('.png', '.gif')):
            raise ValueError('Invalid sample name')
        prepared = crop['out'] + ('.bin' if crop['anim'] else '.jpg')
        if Path(prepared).name != prepared:
            raise ValueError('Invalid preview name')
        for key, rel in [('original', 'images/'+name), ('preview', 'system/data/prepared/'+prepared)]:
            data = checked((folder/rel).read_bytes(), entry[key], rel)
            write(z, rel, data, rank if key=='original' else 0)
        crops[name] = crop
    write(z, 'system/data/crops.json', json.dumps(crops, indent=2, sort_keys=True).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--toolchain', required=True, type=Path, help='pi32v2 LLVM bin directory')
    parser.add_argument('--sdk', type=Path, help='local unmodified uboot.a')
    parser.add_argument('--runtime', type=Path, help='local CPython embeddable ZIP')
    parser.add_argument('--samples', type=Path, help='freshly extracted RONDISPLAY folder with sample files')
    args = parser.parse_args()
    blob = compile_loader(args.toolchain.resolve(), dependency(args.sdk, SDK_URL, SDK_HASH))
    runtime = dependency(args.runtime, PY_URL, PY_HASH)
    contents = io.BytesIO()
    with zipfile.ZipFile(contents, 'w') as z:
        for name in ('RONDISPLAY.bat', 'system/app/server.py', 'system/app/badge.py',
                     'system/app/jlusb.py', 'system/app/LICENSE-jl-uboot-tool.txt',
                     'system/web/index.html', 'system/web/assets/device_frame.svg'):
            write(z, name, (SRC/name).read_bytes())
        for name in ('NOTICE', 'LICENSE-APACHE-v08.txt', 'LICENSE-kagaimiq-MIT-v08.txt',
                     'LICENSE-MIT-v08.txt', 'PROVENANCE.md',
                     'PROVENANCE-v09.md', 'PROVENANCE-v10.md'):
            rel = 'system/app/loader/'+name
            write(z, rel, (SRC/rel).read_bytes())
        write(z, 'system/app/loader/'+BIN, blob)
        for name in ('LICENSE','THIRD_PARTY_NOTICES.md','DISCLAIMER.md','SECURITY.md'):
            write(z, 'system/licenses/'+name, (ROOT/name).read_bytes())
        with zipfile.ZipFile(io.BytesIO(runtime)) as python:
            for name in sorted(python.namelist()):
                write(z, 'system/python/'+name, python.read(name))
        samples(z, args.samples)
    data = contents.getvalue()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if archive.testzip() or len(set(archive.namelist())) != len(archive.namelist()):
            raise ValueError('Archive verification failed')
    DIST.mkdir(exist_ok=True)
    out = DIST / NAME
    if out.exists() or (DIST/(NAME+'.sha256')).exists():
        raise FileExistsError('Move previous artifacts out of dist before rebuilding.')
    out.write_bytes(data)
    (DIST/(NAME+'.sha256')).write_text(digest(data)+'  '+NAME+'\n', encoding='ascii', newline='\n')
    print(out, digest(data))


if __name__ == '__main__':
    main()
