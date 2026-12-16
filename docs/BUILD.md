# Build RONDISPLAY 2.183 on Windows

The desktop source lives in `src/`. To run the application, build and extract the portable ZIP. The batch file expects the Python runtime and compiled loader alongside the source. The standalone browser demo is hosted separately.

## 01. Requirements

Use 64-bit Windows, Python 3.12 for the packaging script and the [pi32v2 LLVM toolchain](https://github.com/jvitkauskas/pi32v2-llvm/releases) for the loader. No pip packages or badge connection are needed to build.

Use `pi32v2-llvm-23.1.7-3-windows-x64.zip`. Its SHA-256 is `80a4eed3d269d3114861955cffe23fbf5208b9a72a82a5f8d76da993dc9102a4`. Check the downloaded ZIP with `Get-FileHash` and extract the toolchain. The bin folder must contain `clang.exe`, `ld.lld.exe` and `llvm-objcopy.exe`.

## 02. Build

Run from the repository root in PowerShell. Substitute the path to your toolchain.

```powershell
py -3.12 tools/package.py --toolchain "C:\tools\pi32v2-llvm\bin"
Get-FileHash .\dist\RONDISPLAY-v2.183-Windows.zip -Algorithm SHA256
```

The script downloads two pinned inputs over HTTPS and checks the SHA-256 of each before use. To work offline, supply both `--sdk` and `--runtime` with the paths to the corresponding files.

| Input | SHA-256 |
| --- | --- |
| [JieLi BR28 uboot.a](https://raw.githubusercontent.com/Jieli-Tech/fw-Bootloader/main/user_boot/include_lib/liba/br28/uboot.a) | `3bf1d44e0c7f4194a90f6369201bc861e8f3d2e0b9a68a42f70f45e40c761545` |
| [CPython 3.12.8 Windows embeddable archive, AMD64](https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip) | `8d3f33be9eb810f23c102f08475af2854e50484b8e4e06275e937be61ce3d2fb` |

The SDK archive is a precompiled dependency. The project cannot rebuild its internals from this repository. If the upstream file changes, the checksum check stops the build. Obtain the matching input or review the new dependency before changing the pin. These versions reproduce the reviewed application. Review updates before distributing a new build.

## 03. Sample pictures

A source-only build starts with an empty `images` folder. To include the release samples, extract the official release ZIP separately and pass its fresh `RONDISPLAY` folder as an additional argument.

```powershell
py -3.12 tools/package.py --toolchain "C:\tools\pi32v2-llvm\bin" --samples "C:\samples\RONDISPLAY"
```

Choose one build command per output directory. Move previous artifacts out of `dist` before building again. The sample manifest lists 12 approved names, hashes and crop settings. The packager checks both the originals and their prepared previews. It constructs a new crop file and never copies a device read, queue, log, device names or welcome state. The sample pictures included in the release are available under the project's MIT license. Other user-supplied pictures are outside that grant.

## 04. Loader and UI

The packaging script compiles the loader sources in `src/loader`, links the SDK and emits the v10 binary via LLVM. The v08 filename suffix on several source files reflects their history. The chosen configuration uses stage 4, compact mode, single reads, clock divider 2 and sector sums mode 2. The packager checks the result against the [loader digest](USB.md). If you modify the loader, review the result and update both the packager and host checks deliberately.

The browser UI is `src/system/web/index.html`. After changing an icon, regenerate the sprite with `py -3.12 src/system/app/build_icons.py`. The distributed interface already includes the sprite.

## 05. Check the result

Verify the ZIP against its adjacent SHA-256 file, extract it to a new writable directory and inspect the three top-level entries inside `RONDISPLAY`. For a local UI check without USB, run the following from that extracted directory in a separate PowerShell window.

```powershell
$env:BEAMBOX_NO_USB = "1"
$env:BEAMBOX_PORT = "8876"
.\system\python\python.exe .\system\app\server.py
```

Open `http://127.0.0.1:8876/`. The first-run notice should appear and My Device should contain no cached badge pictures. Close the test process and discard the test extraction. Distribute the original ZIP. Never repack the folder used for testing.
