# Bluetooth Low Energy observations

[Project overview](../README.md) · [USB reference](USB.md) · [Media formats](GALLERY.md)

## 01. What was tested

RONDISPLAY 2.183 manages pictures over USB. This page records separate Bluetooth Low Energy (BLE) experiments on one beambox Niji. The standalone web demo simulates the badge and does not use Bluetooth.

The project tested a type 5 animation transfer. The other message types below were identified during research. A successful transfer of one type does not establish support for another.

| Type, decimal | Reported purpose | Evidence |
| --- | --- | --- |
| 5 | Animation | Tested with a prepared binary animation |
| 6 | Album still | Identified but untested |
| 3 | Startup animation | Identified but untested |
| 13 | Brightness or device information | Information fields documented in research. Setting brightness or switching the display off remains unverified. |

## 02. GATT endpoints

The badge advertised as `E-badge` when disconnected from USB with Bluetooth enabled. The name alone does not identify a particular physical badge. The UUIDs below are shared protocol identifiers. No individual device address is needed in this reference.

| Role | UUID | Operation |
| --- | --- | --- |
| Service | `000001f0-0000-1000-8000-00805f9b34fb` | Service discovery |
| Data | `000001f1-0000-1000-8000-00805f9b34fb` | Write without response |
| Events | `000001f2-0000-1000-8000-00805f9b34fb` | Notifications |

The recorded MTU was 512. The test used packets of up to 409 bytes including framing. Confirm the actual write limit on the host before assuming this size works. Behavior with smaller packets was not established.

## 03. Type 5 body and packet layout

The body consists of three consecutive byte sequences.

1. The ASCII prefix `{"type":5,"data":`
2. The raw [animation container](GALLERY.md#04-animations), including its binary header and JPEG frames
3. The ASCII closing brace `}`

The binary portion is unquoted. Do not treat this as ordinary JSON, a base64 value or an original GIF file. The experiment split the entire assembled body into chunks of up to 400 bytes.

All multibyte **packet** fields are big-endian. The enclosed animation still uses little-endian fields.

| Byte offset | Size | Meaning |
| --- | --- | --- |
| 0 | 1 | Marker `F1` |
| 1 | 1 | Message type, `05` for animation |
| 2 | 2 | Total packet count N, repeated in every packet |
| 4 | 2 | Remaining count, `N - 1 - i` for zero-based packet i |
| 6 | 2 | Payload length L in bytes |
| 8 | L | Body fragment |
| 8 + L | 1 | Two's complement of the sum of the preceding bytes, reduced to eight bits |

For an 801-byte body, the three payload lengths are 400, 400 and 1. Their remaining counts are 2, 1 and 0. A parser can check that each complete packet has length `9 + L` and that the sum of all its bytes modulo 256 is zero.

### Offline framing example

    F1 05 00 01 00 00 00 03 01 02 04 FF

This synthetic packet has one fragment, zero remaining, three payload bytes and checksum `FF`. It tests framing only. The three payload bytes do not constitute a valid animation. Do not send this example to hardware.

## 04. Timing, notifications and incomplete transfers

The test client subscribed to notifications before writing. It spaced writes by about 120 ms and checked for notifications in groups of four packets, including the final partial group. The client waited up to three seconds for a notification for each group. These are test settings, not confirmed timing requirements.

Some groups received no notification within the test window. The recorded client could continue after a timeout. That behavior does not establish a reliable retry strategy. A write without response only describes the GATT operation. A device notification is separate.

- `{GetPacketSuccess}` appeared during transfer. It does not establish that every frame was saved or that the gallery was updated.
- `{GetFileFail}` was associated with a picture-number collision. Other causes are possible.
- Research notes describe type 13 information containing `allspace`, `freespace` and a size value of `"368,368"`. Units and control behavior have not been independently established.

## 05. Interaction with the USB gallery

On the tested badge, the Bluetooth file number followed the counter at settings key `0x0A`. A counter of 15 implies the next candidate is `PIC16.BIN`. If that file already exists, the observed transfer can fail even when storage is available. The USB gallery planner does not synchronize that Bluetooth counter. Do not assume that switching between tools preserves numbering.

A transferred animation used a display row of `(1, n, 1, 360, 360, 0)`, where n is the picture number. The BLE message type 5 and the gallery row's third field 1 serve different purposes.

After an uncertain transfer, check the badge display and gallery before considering another write. Notification semantics, partial-transfer recovery, and compatibility with other firmware revisions remain open questions. Keep device addresses, personal media and raw logs out of public reports.
