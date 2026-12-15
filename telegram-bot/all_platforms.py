#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import os

# Single Music API configuration loaded strictly from environment (.env)
API_URL = (os.getenv("API_URL") or "").strip().rstrip("/")
API_KEY = (os.getenv("API_KEY") or "").strip()

DEFAULT_API_URL = API_URL
DEFAULT_API_KEY = API_KEY
