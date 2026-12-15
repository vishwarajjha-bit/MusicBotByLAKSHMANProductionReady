#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

# Re-export from root all_platforms.py (strictly env-driven, zero hardcoded credentials)
try:
    from all_platforms import API_KEY, API_URL, DEFAULT_API_KEY, DEFAULT_API_URL
except Exception:
    import os

    API_URL = (os.getenv("API_URL") or "").strip().rstrip("/")
    API_KEY = (os.getenv("API_KEY") or "").strip()
    DEFAULT_API_URL = API_URL
    DEFAULT_API_KEY = API_KEY

__all__ = ["API_URL", "API_KEY", "DEFAULT_API_URL", "DEFAULT_API_KEY"]
