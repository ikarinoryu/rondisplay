# RONDISPLAY disclaimer

## 01. Scope

RONDISPLAY is an independent project by Ikarinoryu. Neither beambox nor JieLi makes, endorses or supports it. Product names identify the hardware and software discussed.

The desktop app was tested on a beambox Niji badge with a JieLi BR28 chip and 8 MiB of flash memory (ID 0x856017). Use it only with the tested model. Other hardware revisions may behave differently. A matching chip, connector or flash ID alone does not establish compatibility.

## 02. Device and data risks

The Windows app can write directly to the badge's memory. An interrupted transfer, a software error or incompatible hardware could erase pictures, damage stored data or leave the device unusable. Device changes can begin as soon as they enter the queue.

Keep independent copies of your original files. Before making changes, check the pictures shown in **My Device**, save a backup and verify its contents. The picture ZIP cannot restore the complete device. Keep the badge connected during writes and wait for **Safe to unplug**.

The browser demo simulates these operations. Its backup control creates no file. Reloading the page discards changes.

## 03. Research and reuse

The protocol notes describe observations from limited testing. Some behavior remains unknown. They are not a manufacturer specification or a guarantee that a separate implementation will work. Check applicable laws and device warranty terms before using or adapting the research.

## 04. Warranty, liability and support

RONDISPLAY is provided as is. The [MIT License](LICENSE) sets out the warranty disclaimer and limitation of liability for the original project code. These provisions apply to the extent permitted by applicable law. This document adds no restrictions to the license and does not exclude rights that cannot legally be waived.

Third-party components have [their own terms](THIRD_PARTY_NOTICES.md). No technical support, maintenance, recovery service or updates are promised. Read the [security policy](SECURITY.md) before running the desktop application.
