# Changelog

All notable changes to **LakshmanMusic** are documented in this file.

## [2.0.0]
### Added
- Customizable 3-second `/start` startup intro (standard emoji, Telegram Premium custom emoji, or sticker) managed by Owner & Sudoers via `/setstart`.
- Colourless `DEVELOPER` button (`@LakshmanX`) at the bottom of the `/start` menu.
- Complete public deployment, VPS 24/7, MongoDB, free HTTPS domain, and Mini App sync handbook (`LAKSHMANMUSIC_GUIDE.md`).

### Changed
- Rebranded entire codebase, package, sessions, and MongoDB default database to `LakshmanMusic`.
- Standardized on a single `.env`-driven Music API (`API_URL` + `API_KEY`) with zero hardcoded URLs or secrets.
- Restored standard Owner & Sudo model (`/addsudo`, `/delsudo`, `/sudolist`) with public Help & Commands visibility.
- Locked the Support button title while keeping Updates and Custom Link button titles customizable via `/links`.
