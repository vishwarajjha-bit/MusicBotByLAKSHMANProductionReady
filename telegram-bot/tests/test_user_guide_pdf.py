import importlib.util
from pathlib import Path
import sys
import unittest

_UTILS_DIR = Path(__file__).resolve().parents[1] / "LakshmanMusic" / "utils"
_spec = importlib.util.spec_from_file_location(
    "LakshmanMusic.utils.user_guide", str(_UTILS_DIR / "user_guide.py")
)
assert _spec and _spec.loader
_guide_mod = importlib.util.module_from_spec(_spec)
sys.modules["LakshmanMusic.utils.user_guide"] = _guide_mod
_spec.loader.exec_module(_guide_mod)

build_user_guide_pdf = _guide_mod.build_user_guide_pdf
build_user_guide_text = _guide_mod.build_user_guide_text


class UserGuideTests(unittest.TestCase):
    def test_guide_text_contains_user_features_and_zero_admin_or_owner_commands(self):
        txt = build_user_guide_text("Ondine Music", "OndineMusicBot")
        lower = txt.lower()

        # Must document normal-user commands & recent features
        for expected in (
            "/start",
            "/help",
            "/ping",
            "/play",
            "/vplay",
            "/queue",
            "/recents",
            "/grouprecents",
            "/playlist",
            "saved tab",
            "my recents",
            "group recents",
            "live time-synced lyrics",
            "mini app",
            "equalizer",
            "voice chat invite",
            "10 seconds",
        ):
            self.assertIn(expected, lower, f"Expected '{expected}' in user guide")

        # Must strictly exclude ALL admin, moderation, sudo, and owner commands
        forbidden = (
            "/pause",
            "/resume",
            "/skip",
            "/stop",
            "/end",
            "/seek",
            "/speed",
            "/slow",
            "/loop",
            "/shuffle",
            "/auth",
            "/unauth",
            "/playforce",
            "/cplay",
            "/channelplay",
            "/broadcast",
            "/gban",
            "/blacklistchat",
            "/block",
            "/autoend",
            "/addsudo",
            "/rmsudo",
            "/sudolist",
            "/logs",
            "/maintenance",
            "/activevoice",
            "/activevideo",
            "/clean",
            "/invite on",
            "/invite off",
            "/reboot",
            "/settings",
        )
        for cmd in forbidden:
            self.assertNotIn(cmd, lower, f"Forbidden admin/owner command leaked into user guide: {cmd}")

    def test_guide_pdf_is_valid_multipage_pdf14(self):
        pdf = build_user_guide_pdf("Ondine Music", "OndineMusicBot")
        self.assertIsInstance(pdf, bytes)
        self.assertTrue(pdf.startswith(b"%PDF-1.4\n"))
        self.assertTrue(pdf.rstrip().endswith(b"%%EOF"))
        self.assertIn(b"/Type /Catalog", pdf)
        self.assertIn(b"/Type /Pages", pdf)
        self.assertIn(b"/BaseFont /Helvetica", pdf)
        self.assertIn(b"xref", pdf)
        self.assertIn(b"startxref", pdf)
        self.assertGreater(len(pdf), 3000)

        # Ensure PDF text also contains zero admin/owner commands
        pdf_lower = pdf.decode("latin-1", errors="ignore").lower()
        self.assertIn("/play", pdf_lower)
        self.assertIn("/vplay", pdf_lower)
        for forbidden in ("/broadcast", "/autoend", "/addsudo", "/gban", "/pause", "/skip"):
            self.assertNotIn(forbidden, pdf_lower)

    def test_resolve_guide_role_and_sudo_owner_editions(self):
        resolve_guide_role = _guide_mod.resolve_guide_role
        self.assertEqual(resolve_guide_role(100, 100, {100, 200}), "owner")
        self.assertEqual(resolve_guide_role(200, 100, {100, 200}), "sudo")
        self.assertEqual(resolve_guide_role(300, 100, {100, 200}), "user")
        self.assertEqual(resolve_guide_role(None, 100, {100, 200}), "user")

        sudo_txt = build_user_guide_text("Ondine Music", "OndineMusicBot", role="sudo").lower()
        sudo_pdf = build_user_guide_pdf("Ondine Music", "OndineMusicBot", role="sudo")
        self.assertTrue(sudo_pdf.startswith(b"%PDF-1.4\n"))
        self.assertTrue(sudo_pdf.rstrip().endswith(b"%%EOF"))
        sudo_pdf_lower = sudo_pdf.decode("latin-1", errors="ignore").lower()

        for expected_sudo in ("/broadcast", "/gban", "/blacklistchat", "/autoend", "/clean", "/fx", "/sleep"):
            self.assertIn(expected_sudo, sudo_txt)
            self.assertIn(expected_sudo, sudo_pdf_lower)
        # Sudo edition must NOT expose owner-exclusive or removed commands
        for excluded in ("/ownerpanel", "/ownergroups", "/vcbroadcast", "/apipref", "/addsudo", "/rmsudo"):
            self.assertNotIn(excluded, sudo_txt)
            self.assertNotIn(excluded, sudo_pdf_lower)

        owner_txt = build_user_guide_text("Ondine Music", "OndineMusicBot", role="owner").lower()
        owner_pdf = build_user_guide_pdf("Ondine Music", "OndineMusicBot", role="owner")
        self.assertTrue(owner_pdf.startswith(b"%PDF-1.4\n"))
        self.assertTrue(owner_pdf.rstrip().endswith(b"%%EOF"))
        owner_pdf_lower = owner_pdf.decode("latin-1", errors="ignore").lower()
        for expected_owner in (
            "/addsudo",
            "/rmsudo",
            "/links",
            "/setupdates",
            "/setsupport",
            "/setcustom",
            "/broadcast",
            "/play",
        ):
            self.assertIn(expected_owner, owner_txt)
            self.assertIn(expected_owner, owner_pdf_lower)
        for removed in ("/ownerpanel", "/ownergroups", "/vcbroadcast", "/apipref"):
            self.assertNotIn(removed, owner_txt)
            self.assertNotIn(removed, owner_pdf_lower)


if __name__ == "__main__":
    unittest.main()
