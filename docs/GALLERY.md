# Niji gallery and media formats

[USB reference](USB.md) · [Bluetooth observations](BLUETOOTH.md) · [Project overview](../README.md)

## 01. Reading a saved image

The desktop parser expects exactly 8,388,608 bytes. Offsets in the map are relative to the start of that image. All multibyte fields in this document are little-endian. This layout describes one tested device. Work on a private copy and never publish a device dump.

| Inclusive byte range | Observed contents |
| --- | --- |
| `0x000000–0x139FFF` | Includes the JL701N header and firmware. Outside the gallery. |
| `0x13A000–0x141FFF` | Settings log, bank A |
| `0x142000–0x149FFF` | Settings log, bank B |
| `0x14A000–0x17FFFF` | Outside the gallery. A record at `0x17D000` has unknown purpose. |
| `0x180000–0x180FFF` | FAT12 allocation table |
| `0x181000–0x181FFF` | Root directory |
| `0x182000–0x7FFFFF` | Gallery data in 4096-byte clusters |

The gallery has no conventional boot sector. The FAT begins with `F8 FF FF`. In a 32-byte directory entry, bytes 0–7 contain the base name, bytes 8–10 the extension, bytes 26–27 the starting cluster and bytes 28–31 the file size. A first byte of `00` marks the end and `E5` marks a deleted entry.

For cluster c, the data offset is `0x182000 + (c - 2) × 0x1000`. Cluster 2 begins at `0x182000`. For a FAT entry, read a 16-bit value at byte offset `floor(3 × c / 2)` within the FAT. Use the low 12 bits for even c or the high 12 bits for odd c. Values `0xFF8` through `0xFFF` end a chain and `0xFF7` marks an unavailable cluster. Reject cycles, truncated chains and out-of-range offsets. Trim the accumulated data to the directory size.

The badge looks up `PIC<n>.BIN` by number. Preserve unrelated files such as `JB`, `JC`, `JD` and `TEST1.BIN`. Their purpose is not fully understood. Free bytes alone do not determine whether a new picture fits. Each file occupies whole clusters and each displayed picture needs a slot.

## 02. Settings and display order

Each bank contains eight 4096-byte sectors. The parser expects exactly one bank beginning with `55 AA AA 55`. The badge has been observed copying active records to the other bank when the current one fills.

A record contains a one-byte checksum, one-byte key, two-byte length field and the payload. The low four bits of the length field are zero. Shift right by four to get the payload length. The checksum is the low byte of CRC-16/XMODEM over the payload. The desktop parser takes the last valid record per key in the active bank and rejects records crossing the sector boundary.

| Key | Payload size | Meaning |
| --- | --- | --- |
| `0x15` | 1440 bytes | 120 display rows of 12 bytes each |
| `0x16` | 2 bytes | Number of active rows |
| `0x17` | 4 bytes | Current picture position. An out-of-range value can produce a black display at startup. |
| `0x0A` | 4 bytes | Last picture number assigned by Bluetooth |
| `0x0E`, `0x18` | Unconfirmed | Change when badge buttons are used |

Each row contains six unsigned 16-bit fields. RONDISPLAY encodes them as `(animation, picture_number, 1, 360, 360, 0)`. Use the first active rows in order. A missing picture file can produce a blank slot. The animation flag is 1 for an animation and 0 for a still. A valid animation file with a zero flag can appear as a single still.

For example, `01 00 07 00 01 00 68 01 68 01 00 00` describes an animated entry for `PIC7.BIN`. Its position comes from the row index. The filename does not imply seventh place.

## 03. Still pictures

A still starts with a 36-byte IMB header followed by a baseline JPEG. RONDISPLAY draws the visible 360 × 360 area at the top left and pads the right and bottom edges with black to 368 × 368. The physical display masks the image to a circle.

| Offset | Field | Value written by the app |
| --- | --- | --- |
| 0 | 4 bytes | `49 4D 42 00` |
| 4 | u32 | 36 |
| 8 | u32 | Total file length including the header |
| 12 | u32 | 11 for JPEG |
| 16, 18 | Two u16 | Width and height, both 368 |
| 20 | u32 | JPEG offset, 36 |
| 24 | u32 | JPEG length in bytes |
| 28 | 8 bytes | Zero padding |

## 04. Animations

RONDISPLAY converts GIFs to a sequence of JPEG frames in a binary container. There is no outer IMB header. An animation has a 32-byte file header, a 16-byte table entry per frame, then the frame records. Offsets below are absolute from the beginning of the file unless explicitly marked as relative.

| Header offset | Field |
| --- | --- |
| 0 | u32 magic `0x12345678` |
| 4 | u32 value `16 × n + 24` |
| 8 | u32 frame count n |
| 12 | u32 uniform interval in milliseconds |
| 16 | 12-byte name derived from `output/<interval>ms`, truncated or zero padded |
| 28 | u32 total file length minus one |

Table entry i begins at `32 + 16 × i` for zero-based i. Its 12-byte name uses one-based numbering such as `frame_00001.`. The following u32 points to the frame header. For two frames, the first frame header begins at byte 64 and its JPEG at byte 96.

| Relative frame offset | Field |
| --- | --- |
| 0, 4 | u32 current and next frame header offsets. The last points back to the first. |
| 8, 9 | Format byte `0x0B` and a zero byte |
| 10 | u16 zero |
| 12, 14 | u16 width and height, both 368 |
| 16, 20 | u32 JPEG offset and JPEG byte length |
| 24 | Eight zero bytes |
| 32 | JPEG data |

Bound traversal by the declared count and file size. The final pointer deliberately loops. The tested badge displayed animations when frame dimensions were declared as 368 × 368. Declaring 360 × 360 did not animate in the tests. The app's limit of 60 frames is a software choice. The hardware maximum remains unknown.
