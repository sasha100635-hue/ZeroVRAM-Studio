from __future__ import annotations

import unittest
from pathlib import Path


class SidebarProfileHeaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.sidebar = (
            root / "ui" / "sidebar.py"
        ).read_text(encoding="utf-8")
        cls.theme = (
            root / "app" / "theme.py"
        ).read_text(encoding="utf-8")

    def test_old_brand_header_is_removed(self) -> None:
        self.assertNotIn('logo = QLabel("🐈")', self.sidebar)
        self.assertNotIn('brand.setObjectName("Brand")', self.sidebar)
        self.assertNotIn("brand_row = QHBoxLayout()", self.sidebar)

    def test_profile_is_created_before_navigation(self) -> None:
        profile_pos = self.sidebar.index(
            'profile.setObjectName("SidebarProfile")'
        )
        group_pos = self.sidebar.index(
            "self.group = QButtonGroup(self)"
        )
        self.assertLess(profile_pos, group_pos)

    def test_bottom_profile_duplicate_is_gone(self) -> None:
        self.assertEqual(
            self.sidebar.count(
                'profile.setObjectName("SidebarProfile")'
            ),
            1,
        )
        stretch_pos = self.sidebar.index("layout.addStretch(1)")
        profile_pos = self.sidebar.index(
            'profile.setObjectName("SidebarProfile")'
        )
        self.assertLess(profile_pos, stretch_pos)

    def test_profile_has_compact_styling(self) -> None:
        self.assertIn("profile.setFixedHeight(64)", self.sidebar)
        self.assertIn("QFrame#SidebarProfile", self.theme)
        self.assertIn("QLabel#SidebarProfileName", self.theme)


if __name__ == "__main__":
    unittest.main()
