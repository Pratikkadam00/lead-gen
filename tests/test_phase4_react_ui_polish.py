from __future__ import annotations

import json
import re
from pathlib import Path


FRONTEND = Path("frontend")


def read(path: str) -> str:
    return (FRONTEND / path).read_text(encoding="utf-8")


def read_src() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in (FRONTEND / "src").rglob("*.js*"))


def test_phase4_design_tokens_and_dark_theme_are_defined():
    css = read("src/styles.css").lower()

    for token in [
        "--bg: #0e1116",
        "--surface: #171b22",
        "--surface-raised: #1e232b",
        "--border: #262c36",
        "--accent: #00d4a8",
        "--success: #22c55e",
        "--warning: #f59e0b",
        "--danger: #ef4444",
        "--tier1: #f0b429",
        "--meta: #a855f7",
        "color-scheme: dark",
    ]:
        assert token in css
    assert "background: var(--bg)" in css
    assert "letter-spacing: -" not in css


def test_phase4_uses_lucide_and_split_page_structure():
    package = json.loads((FRONTEND / "package.json").read_text(encoding="utf-8"))
    source = read_src()

    assert "lucide-react" in package["dependencies"]
    assert 'from "lucide-react"' in source
    for folder_file in [
        "src/components/ui.jsx",
        "src/hooks/useToast.js",
        "src/hooks/useKeyboardShortcuts.js",
        "src/pages/Dashboard.jsx",
        "src/pages/FindLeads.jsx",
        "src/pages/Review.jsx",
        "src/pages/Pipeline.jsx",
        "src/pages/Export.jsx",
        "src/pages/Settings.jsx",
        "src/pages/HealthReport.jsx",
    ]:
        assert (FRONTEND / folder_file).exists()


def test_phase4_buttons_have_handlers_or_disabled_reason():
    source = read_src()

    assert "disabledReason" in source
    assert "pushToast" in source
    assert "onClick={}" not in source
    assert "onClick={() => {}}" not in source
    assert "No outreach is sent by this app." in source


def test_phase4_keyboard_shortcuts_are_opt_in_and_ignore_inputs():
    hook = read("src/hooks/useKeyboardShortcuts.js")
    settings = read("src/pages/Settings.jsx")

    assert "if (!enabled)" in hook
    assert "isTypingTarget" in hook
    assert "g d" in settings
    assert "Enable keyboard shortcuts" in settings
    assert "setPage(targetPage)" in hook


def test_phase4_tables_are_sortable_and_responsive():
    component = read("src/components/ui.jsx")
    css = read("src/styles.css")

    assert "setSortKey" in component
    assert "setSortDir" in component
    assert "tableSort" in component
    assert "@media (max-width: 1280px)" in css
    assert "@media (max-width: 1024px)" in css
    assert "overflow: auto" in css


def test_phase4_wcag_core_color_pairs_have_reasonable_contrast():
    css = read("src/styles.css").lower()
    hex_values = dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-f]{6})", css))

    def luminance(hex_color: str) -> float:
      r, g, b = [int(hex_color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
      linear = []
      for channel in (r, g, b):
          linear.append(channel / 12.92 if channel <= 0.03928 else ((channel + 0.055) / 1.055) ** 2.4)
      return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    def contrast(left: str, right: str) -> float:
      l1, l2 = sorted([luminance(left), luminance(right)], reverse=True)
      return (l1 + 0.05) / (l2 + 0.05)

    assert contrast(hex_values["text"], hex_values["bg"]) >= 4.5
    assert contrast(hex_values["text-secondary"], hex_values["surface"]) >= 4.5
