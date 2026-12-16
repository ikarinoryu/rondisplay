# RONDISPLAY for beambox Niji Badge

**A free, open-source Windows alternative to the official mobile app**

Transfer pictures and animated GIFs from your Windows PC to your beambox Niji Badge over USB. Use RONDISPLAY in your browser to crop images, change their order and back up the pictures on your badge. The portable app runs locally without a smartphone, a vendor account or a separate Python installation.

**日本語のご紹介**

RONDISPLAY は、ビームボックス（beambox）Niji Badge 向けの無料のオープンソース Windows アプリです。スマートフォンを使わずに、パソコンから USB 経由で画像やアニメーション GIF をバッジに転送できます。ブラウザーで画像の切り抜きや並べ替え、バックアップもできます。

> [!WARNING]
> **Use only with the beambox Niji badge.** The tested badge has a JieLi BR28 chip and 8 MiB of flash memory (ID `0x856017`). Other models and hardware revisions are unverified. Writing to flash can cause data loss or leave the badge unusable. Keep your originals and back up the badge before making changes. Only unplug when RONDISPLAY says it is safe.

[Changelog](CHANGELOG.md) · [Disclaimer](DISCLAIMER.md) · [Security policy](SECURITY.md) · [Feedback and forks](CONTRIBUTING.md)

## Choose how to use it

- **Windows application** — manages the physical badge over USB. The Windows helper needs administrator permission.
- **[Try the live web demo](https://ikarinoryu.com/portfolio/rondisplay/index.html)** on desktop or mobile. It simulates the badge and transfer queue without hardware. Pictures you add stay in browser memory. Reloading resets the demo. The backup button simulates a download and creates no file.

## Getting started on Windows

These instructions apply to the portable release ZIP. GitHub's automatic source archives do not include a ready-to-run installation.

1. Extract the entire portable ZIP into a writable folder. Keep `RONDISPLAY.bat`, `system\` and `images\` together. The images folder includes nine sample characters and three animated GIFs with their saved edits. These pictures are local examples. The app sends them to a badge only when you request it.
2. Double-click `RONDISPLAY.bat`. Approve the Windows administrator prompt only if you trust the downloaded package. The launcher starts the local helper and opens `http://127.0.0.1:8765/` in your browser.
3. Read the first-launch notice, check **I understand** and select **Start**. Connect the Niji using a USB data cable. Wait for the connection check to finish. Verify that **My Device** shows the expected pictures.
4. Before editing the badge, use **Backup** in **My Device**. Check the dated ZIP in `backups\`. It contains pictures from the last device read and is not a full recovery image.
5. In **My Folder**, click **+** or drop a picture onto the page. Choose a picture and use **Preview** to crop, zoom or change the background. **Save** keeps the edit in the app.
6. Click the arrow in **Preview** to send the picture. Watch **Queue** and wait for **Safe to unplug** before disconnecting.

## Managing pictures

| Task | How it works |
| --- | --- |
| Add pictures | Use JPG, PNG, BMP, GIF or WebP. The app asks before importing files over 20 MB and rejects files over 50 MB. |
| Select several | Use Ctrl + click for individual pictures or Shift + click for a range in one panel. |
| Duplicate | Select one picture in **My Folder** and use the copy button. |
| Reorder the badge | Drag pictures into the desired order in **My Device**. |
| Remove from the badge | Drag a device picture to its Bin. This queues a deletion and leaves the folder copy alone. |
| Remove from the folder | Drag a folder picture to its Bin. This removes the local copy and leaves the badge copy alone. |
| Cancel a waiting operation | Open **Queue** and choose **Cancel** before the operation starts. |

Device changes run automatically. There is no separate Apply step. Check the panel before dragging a picture to its Bin.

## Limits and troubleshooting

- The badge shows a circular 360 × 360 area. The gallery has up to 120 picture slots. Available memory may run out first.
- For animated GIFs, use a recent Chrome or Edge browser. The app samples longer animations down to 60 frames and uses one average frame delay. Browsers without the required decoder may keep only the first frame.
- If the browser does not open, check that the launcher is running and open the local address above. Run one copy at a time.
- If the badge is missing, check the USB data cable and the administrator prompt. A charging-only cable cannot transfer pictures.
- If an operation fails, check **Queue** and the connection status before retrying. Do not disconnect during a write.
- Bluetooth observations are documented for developers. The desktop app uses USB for picture management.

## Privacy and security

The desktop helper listens on the local computer. Keep it local and do not forward its port. Close the app when finished. Treat the entire working folder as private. It may contain pictures, logs, crop settings, backups and a saved copy of device memory. Review screenshots and remove identifying details before posting publicly.

## For developers

[Build the Windows ZIP and USB loader](docs/BUILD.md) from the source distribution. The sample artwork is supplied in the portable ZIP. The standalone demo is linked separately.

The `rondisplay-beambox-niji` repository includes USB and Bluetooth protocol documentation for developers building their own tools.

- [USB communication](docs/USB.md) covers connection states, command fields and sector checks.
- [Gallery and media formats](docs/GALLERY.md) explains how to read a saved image and interpret picture order, JPEGs and animations.
- [Bluetooth observations](docs/BLUETOOTH.md) covers the tested animation transfer, packet examples and unresolved behavior.

Open **Menu → Protocol** for notes on USB communication, gallery storage, image formats and Bluetooth observations. The notes distinguish tested behavior from open questions. They come from independent work on a Niji badge and are not a manufacturer specification. A matching connector or chip does not establish compatibility with another device.

## Feedback and forks

Bug reports are welcome in **Issues**. Use **Discussions** for feedback or to share your own work. Both are public and may go unread indefinitely. Please keep private data, device dumps and sensitive security details out of public posts.

This project is provided as-is, with no technical support or commitment to maintenance, replies or fixes. Please develop changes in your own fork. Pull requests are not solicited.

## Credits and license

Created by **Ikarinoryu** with assistance from Claude Code, ChatGPT and Codex. RONDISPLAY is an independent project. It is not made, endorsed or supported by beambox or JieLi.

The 12 included sample pictures and original project code are available under the [MIT License](LICENSE), which permits private and commercial use subject to its terms. Keep the copyright and permission notice with copies or substantial portions. See [Third-party notices](THIRD_PARTY_NOTICES.md) and **Menu → Credits & Licenses** for the other components and their terms.
