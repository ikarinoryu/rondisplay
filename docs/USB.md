# USB communication with the beambox Niji

[Project overview](../README.md) · [Gallery and file formats](GALLERY.md) · [Bluetooth observations](BLUETOOTH.md)

## 01. Scope and evidence

This reference describes the Windows desktop implementation in RONDISPLAY 2.183 and the v10 RAM loader. It draws on the USB helper, storage parser, loader records and tests on one Niji badge. The manufacturer has not validated this document.

The tested hardware used a JieLi BR28 and 8 MiB of SPI NOR flash. A matching USB ID alone does not establish compatibility. **Start with offline parsing.** Device writes can destroy data or leave the badge unusable. Review the [disclaimer](../DISCLAIMER.md) before hardware work.

## 02. Connection states

| State | USB VID:PID | Observed behavior |
| --- | --- | --- |
| Normal | `4C4A:4155` | BR28 UDISK, with mass storage, audio and HID interfaces |
| Transfer | `4C4A:3442` | BR28 UBOOT1.00, with a dark display during transfer |

The Windows helper uses SCSI pass-through on the badge disk and requires administrator privileges. It waits for the device to reappear when switching modes. A handle from the previous mode cannot be assumed to remain valid.

1. In normal mode, the helper sends `FC0A` to request the transition. It waits for the transfer identity.
2. It checks the local loader against the expected SHA-256, transfers it in blocks to RAM starting at `0x120000`, then starts it with argument `0x0001` for SPI NOR.
3. It requests flash information again. The expected type is `3` and the ID is `0x856017`. The application stops on a mismatch.
4. It reads the gallery, handles queued work and requests a restart. The device normally reappears in normal mode. The restart request can lose its reply during disconnection.

The build reviewed uses `rondis-loader-v10-s-div2-sums2.bin`, SHA-256 `c86b8b1cce1c5a5eb0a19aac4ef09c8c48e5ea7f80a00525deba2fb1cbf0d6d1`. This digest identifies one build only.

## 03. Command encoding

A command descriptor block (CDB) is 16 bytes. The first two bytes encode the command in big-endian order. Arguments follow. Unused bytes are `FF`. In the table, `u16` and `u32` are unsigned integers of 2 and 4 bytes. Arguments are big-endian except where marked LE (little-endian). Lengths are byte counts.

For a standard 16-byte reply the first two bytes echo the command. Payload byte 0 is therefore raw byte 2. Raw data reads have a different format. Data sent to the device travels separately from the CDB.

| Command | Arguments in wire order | Transfer or result |
| --- | --- | --- |
| `FB06` | RAM address u32, length u16, 00, CRC16 LE | Loader bytes, up to 512 per block. The MengLi transform restarts per block. CRC covers the transformed bytes. |
| `FB08` | RAM address u32, argument u16 | Start the RAM loader. Standard reply. |
| `FC0A` | None | Flash type in raw byte 2 and ID in raw bytes 4–7 LE after the loader starts. |
| `FD05` | Flash address u32, length u16 | Raw bytes, up to 4096 per read in this build. |
| `FC20` | Sector address u32, result length u16, mode u8 | RONDISPLAY extension. Mode `12` hex returns four bytes per sector. |
| `FB01` | Sector address u32 | Erase one 4096-byte sector. Standard reply with status at payload byte 0. |
| `FB04` | Flash address u32, length u16, 00, CRC16 LE | Send up to 512 bytes. No immediate status reply. |
| `FC03` | None | Status of the previous write in payload byte 0. |
| `FC0C` | Value 1 as u32 | Restart the badge. |

The CRC is CRC-16/XMODEM with polynomial `0x1021` and initial value 0. The ASCII check string `123456789` gives `0x31C3`, encoded as `C3 31` in the CDB. For the block transform, see the [upstream cipher implementation](https://github.com/kagaimiq/jl-uboot-tool/blob/main/jltech/cipher.py) and [attribution](../THIRD_PARTY_NOTICES.md).

An offline decoding example for a 4096-byte read at the gallery FAT offset follows.

    FD 05 00 18 00 00 10 00 FF FF FF FF FF FF FF FF

Here `00 18 00 00` is the address and `10 00` is the length. The response is the raw sector. Its first three bytes are expected to be `F8 FF FF` on the tested layout.

## 04. Incremental reads

The application's `FC20` mode `0x12` requests at most 512 sector results at once. For N sectors, request 4 × N result bytes. Treat each 4096-byte sector as 1024 little-endian unsigned 32-bit words. Reset both accumulators for each sector. Arithmetic wraps at 32 bits.

    a = 0
    b = 0
    for each word w in address order:
        a = (a + w) modulo 2^32
        b = (b + a) modulo 2^32
    result = a XOR rotate_left_32(b, 16)

A zero sector gives zero. A sector whose only nonzero word is the last word, equal to 1, gives `0x00010001`. Sector sums can collide. Use them for change detection only.

The initial read falls back to a full image when no usable cache exists. Reconnection reads the settings and directory structures and checks the sectors occupied by files. Unused sectors can still contain cached bytes. Before a batch of changes, the helper checks the full address range and makes a local backup. The **Backup** button separately exports pictures from the last read.

## 05. Write boundaries and errors

The desktop planner permits whole sectors in the settings banks and gallery range listed in the [storage map](GALLERY.md). Keep unrelated records and files intact. The helper checks status after each write block and compares written data with a readback. A successful command status alone cannot verify the final gallery.

| Status | Meaning in this loader |
| --- | --- |
| 0 | Success |
| 1 | Protected or out-of-range address |
| 2 | Flash unavailable |
| 3 | CRC mismatch |
| 4 | Flash I/O error |
| 5 | Invalid length |
| 6 | Invalid alignment |
| 7 | Invalid transport |
| 8 | Transport unavailable |
| 9 | Operation unavailable at this loader stage |

Do not continue a write on a mismatched identity, unexpected response, ambiguous settings bank, or failed verification. An interrupted update can leave file contents and display order inconsistent. A picture ZIP does not restore settings or firmware.

## 06. Open questions

The cause of intermittent Windows transfer-mode failures and the difference between charging and USB screens remain unresolved. The sector-sum command belongs to this project's loader. Its presence on other loaders or devices has not been established.
