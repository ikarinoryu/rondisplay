# RONDISPLAY changelog

## Unreleased

This is the first public changelog. It summarizes the desktop application prepared for release. Version numbers below identify development builds. No public release date has been set.

### Windows desktop 2.183 · 16 December 2026

- Included nine sample characters and three animated GIFs with preset edits. No previous device session is included.
- Added **Credits & Licenses** below **Components** in the menu. License texts are available offline.
- The portable Windows app runs from an extracted folder and opens a local browser interface. It manages the tested beambox Niji badge over USB.
- **My Folder** supports importing, sorting, renaming, duplicating and editing pictures. Crop settings are stored separately from the original files.
- **Preview** shows the circular display area and plays prepared animations. The app accepts JPG, PNG, BMP, GIF and WebP files.
- **My Device** supports sending, reordering and deleting pictures. Changes enter a queue automatically. Waiting operations can be cancelled.
- The app reports storage use and provides a picture ZIP export. It also makes a separate local backup before device changes and verifies written data.
- The current USB implementation uses the project's v10 RAM loader with a sector comparison command to reduce repeat reads.

### Web demo 0.11

The standalone demo has its own version sequence. It simulates the badge and transfer queue, includes English, Japanese and French interfaces, and provides mobile controls in Preview. Its ZIP download is simulated. Reloading clears session changes.

### Known limits

- Hardware observations cover one Niji badge. Other models and revisions are unverified.
- The gallery has up to 120 slots. Storage may run out sooner.
- Animated GIF preparation depends on browser support. The app limits animations to 60 frames and uses a uniform interval.
- Bluetooth is documented as research. The desktop app uses USB. Mixing tools can leave picture numbers out of sync.

See the [USB reference](docs/USB.md), [Bluetooth notes](docs/BLUETOOTH.md) and [device and data risks](DISCLAIMER.md).
