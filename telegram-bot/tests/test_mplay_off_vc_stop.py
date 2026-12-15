import asyncio
import importlib.util
from pathlib import Path
import sys
import types
import unittest

_BOT_ROOT = Path(__file__).resolve().parents[1]
_UTILS_DIR = _BOT_ROOT / "LakshmanMusic" / "utils"

if str(_BOT_ROOT) not in sys.path:
    sys.path.insert(0, str(_BOT_ROOT))


def _load_module(mod_name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_mplay_guard = _load_module("LakshmanMusic.utils.mplay_guard", _UTILS_DIR / "mplay_guard.py")


class MplayOffVcStopBehaviorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._saved_modules = {}

    def tearDown(self):
        for name, orig in self._saved_modules.items():
            if orig is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = orig

    def _install_stub(self, name: str, module_obj: types.ModuleType):
        if name not in self._saved_modules:
            self._saved_modules[name] = sys.modules.get(name)
        sys.modules[name] = module_obj

    async def test_is_mplay_enabled_for_stream_checks_both_stream_and_origin_chat(self):
        statuses = {
            -100111: {"enabled": True},
            -100222: {"enabled": False, "disabled_by_name": "Admin"},
            -100333: {"enabled": True},
        }
        db_stub = types.ModuleType("LakshmanMusic.utils.database")

        async def _get_mplay_status(cid: int):
            return dict(statuses.get(int(cid), {"enabled": True}))

        db_stub.get_mplay_status = _get_mplay_status
        self._install_stub("LakshmanMusic.utils.database", db_stub)

        ok, st = await _mplay_guard.is_mplay_enabled_for_stream(-100111, -100333)
        self.assertTrue(ok)
        self.assertIsNone(st)

        # Direct chat disabled
        ok2, st2 = await _mplay_guard.is_mplay_enabled_for_stream(-100222, -100222)
        self.assertFalse(ok2)
        self.assertEqual(st2["disabled_by_name"], "Admin")

        # Linked channel (-100333) enabled, but originating group (-100222) disabled -> BLOCKED
        ok3, st3 = await _mplay_guard.is_mplay_enabled_for_stream(-100333, -100222)
        self.assertFalse(ok3)
        self.assertEqual(st3["disabled_by_name"], "Admin")

    async def test_enforce_mplay_off_stop_clears_group_cmode_and_active_cplay_sessions(self):
        events = []

        db_stub = types.ModuleType("LakshmanMusic.utils.database")

        async def _get_cmode(cid: int):
            return -100999 if int(cid) == -100100 else None

        async def _set_autoplay(cid: int, val: bool):
            events.append(("set_autoplay", cid, val))

        async def _set_loop(cid: int, val: int):
            events.append(("set_loop", cid, val))

        db_stub.get_cmode = _get_cmode
        db_stub.set_autoplay = _set_autoplay
        db_stub.set_loop = _set_loop
        self._install_stub("LakshmanMusic.utils.database", db_stub)

        misc_stub = types.ModuleType("LakshmanMusic.misc")
        misc_stub.db = {
            -100100: [{"chat_id": -100100, "title": "Main Song"}],
            -100888: [{"chat_id": -100100, "title": "Old Linked Channel Song"}],
            -100777: [{"chat_id": -100777, "title": "Unrelated Group"}],
        }
        self._install_stub("LakshmanMusic.misc", misc_stub)

        ap_stub = types.ModuleType("LakshmanMusic.utils.autoplay_prefetch")
        ap_stub.clear_preloaded_autoplay = lambda cid: events.append(("clear_preload", cid))
        self._install_stub("LakshmanMusic.utils.autoplay_prefetch", ap_stub)

        call_stub = types.ModuleType("LakshmanMusic.core.call")

        class _FakeLakshman:
            async def stop_stream(self, cid: int):
                events.append(("stop_stream", cid))

            async def stop_stream_force(self, cid: int):
                events.append(("stop_stream_force", cid))

        call_stub.Lakshman = _FakeLakshman()
        self._install_stub("LakshmanMusic.core.call", call_stub)

        bridge_stub = types.ModuleType("LakshmanMusic.utils.miniapp_bridge")

        async def _sync_chat_state(cid: int):
            events.append(("sync_chat_state", cid))

        bridge_stub.sync_chat_state = _sync_chat_state
        self._install_stub("LakshmanMusic.utils.miniapp_bridge", bridge_stub)

        stopped = await _mplay_guard.enforce_mplay_off_stop(-100100)
        self.assertEqual(stopped, [-100100, -100999, -100888])
        self.assertNotIn(-100777, stopped)

        for target in (-100100, -100999, -100888):
            self.assertIn(("clear_preload", target), events)
            self.assertIn(("set_autoplay", target, False), events)
            self.assertIn(("set_loop", target, 0), events)
            self.assertIn(("stop_stream", target), events)
            self.assertIn(("stop_stream_force", target), events)
            self.assertIn(("sync_chat_state", target), events)


class MplayOffStaticWiringTests(unittest.TestCase):
    def _read(self, rel_path: str) -> str:
        return (_BOT_ROOT / rel_path).read_text(encoding="utf-8")

    def test_all_mplay_off_entry_points_stop_active_vc(self):
        mplay_toggle = self._read("LakshmanMusic/plugins/misc/mplay_toggle.py")
        settings = self._read("LakshmanMusic/plugins/bot/settings.py")

        self.assertIn("enforce_mplay_off_stop", mplay_toggle)
        self.assertGreaterEqual(mplay_toggle.count("await enforce_mplay_off_stop("), 2)
        self.assertIn("await enforce_mplay_off_stop(chat_id)", settings)

    def test_call_stream_autoplay_and_skip_enforce_mplay_off(self):
        call_src = self._read("LakshmanMusic/core/call.py")
        stream_src = self._read("LakshmanMusic/utils/stream/stream.py")
        autoplay_src = self._read("LakshmanMusic/utils/autoplay_prefetch.py")
        skip_src = self._read("LakshmanMusic/plugins/admins/skip.py")

        # call.py: _safe_leave_call + stop_stream leaves before _clear_ + join_call & _change_stream_locked guards
        self.assertIn("async def _safe_leave_call(", call_src)
        self.assertIn("is_mplay_enabled_for_stream", call_src)
        self.assertGreaterEqual(call_src.count("is_mplay_enabled_for_stream("), 5)
        stop_idx = call_src.index("async def stop_stream(self, chat_id: int):")
        force_idx = call_src.index("async def stop_stream_force(self, chat_id: int):")
        stop_body = call_src[stop_idx:force_idx]
        self.assertLess(
            stop_body.index("_safe_leave_call"),
            stop_body.index("await _clear_(chat_id"),
        )

        # stream.py: guarded at entry, post-download, and _join_or_force_swap
        self.assertGreaterEqual(stream_src.count("is_mplay_enabled_for_stream("), 3)

        # autoplay_prefetch.py: guarded in _preload_worker and resolve_or_consume_autoplay
        self.assertGreaterEqual(autoplay_src.count("is_mplay_enabled_for_stream("), 4)

        # skip.py: guarded at start of _skip_locked
        self.assertIn("is_mplay_enabled_for_stream", skip_src)

    def test_callback_end_button_allows_desynced_live_vc_and_guards_playback_controls(self):
        cb_src = self._read("LakshmanMusic/plugins/admins/callback.py")
        admins_src = self._read("LakshmanMusic/utils/decorators/admins.py")

        self.assertIn("_has_live_assistant_call", cb_src)
        self.assertIn('if command in ("Stop", "End"):', cb_src)
        self.assertIn('if command in ("Skip", "Replay", "Resume", "Autoplay"):', cb_src)
        self.assertIn("is_mplay_enabled_for_stream", cb_src)
        self.assertIn('"active_calls"', admins_src)


if __name__ == "__main__":
    unittest.main()
