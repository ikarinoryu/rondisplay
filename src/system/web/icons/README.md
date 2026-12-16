# RONDISPLAY icons

The question mark is project artwork. The other ten icons are from Hugeicons Free, Stroke Rounded. See the [license and attribution](../../../../THIRD_PARTY_NOTICES.md).

These SVG files are the single source. `system/app/build_icons.py` turns them into one
`<symbol>` each inside `index.html` (between `<!-- icons:start -->` and `<!-- icons:end -->`).
Buttons use them with `<svg class="ico"><use href="#i-NAME"/></svg>`.
Colour, size and line width come from CSS tokens (`--iconSize`, `--iconStroke`), not from the files.

To add or swap an icon: copy the SVG here, add a line to `ICONS` in `build_icons.py`, run it.

| Symbol      | File               | Used by                     |
|-------------|--------------------|-----------------------------|
| i-help      | question.svg       | Help (the user's own, from Illustrator) |
| i-sort      | arrow-up-down.svg  | My Folder sort              |
| i-add       | plus-sign.svg      | My Folder add               |
| i-bin       | delete-02.svg      | Bin (My Folder, My Device)  |
| i-edit      | pencil-edit-01.svg | Preview edit picture        |
| i-rename    | text.svg           | Preview edit name           |
| i-send      | arrow-right-02.svg | Preview send to My Device   |
| i-backup    | download-04.svg    | My Device backup            |
| i-close     | cancel-01.svg      | Close cross (Help, Tokens)  |
| i-menu      | menu-01.svg        | Burger (narrow windows)     |
| i-duplicate | copy-01.svg        | Duplicate (My Folder)       |
