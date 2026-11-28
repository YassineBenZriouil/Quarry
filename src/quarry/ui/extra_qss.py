"""Small stylesheet additions for UI-specific widgets (appended after the theme QSS).

Only uses palette tokens; the theme package itself stays untouched.
"""

from __future__ import annotations

from quarry.ui.theme import RADIUS, TYPOGRAPHY, get_theme


def extra_qss(theme: str, scale: float = 1.0) -> str:
    p = get_theme(theme).palette

    def px(v: float) -> str:
        return f"{round(v * scale)}px"

    return f"""
QFrame#QuarryToast {{
    background-color: {p.surface_raised};
    border: 1px solid {p.border};
    border-radius: {px(RADIUS.lg)};
}}
QFrame#QuarryToast QLabel {{ background: transparent; }}
QPushButton[tone="accent"] {{ color: {p.accent}; font-weight: 600; }}

QFrame#CommandPalette {{
    background-color: {p.surface_raised};
    border: 1px solid {p.border};
    border-radius: {px(RADIUS.xl)};
}}
QFrame#CommandPalette QLineEdit {{
    border: none; border-bottom: 1px solid {p.border}; border-radius: 0;
    background: transparent; min-height: {px(44)}; font-size: {px(TYPOGRAPHY.body_large)};
    padding: 0 {px(12)};
}}
QFrame#CommandPalette QListWidget {{ border: none; background: transparent; }}
QFrame#CommandPalette QListWidget::item {{
    min-height: {px(34)}; padding: 0 {px(10)}; border-radius: {px(RADIUS.md)};
}}
QFrame#CommandPalette QListWidget::item:selected {{
    background-color: {p.accent_subtle}; color: {p.text};
}}

QPushButton#SearchPill {{
    text-align: left; background-color: {p.surface_raised};
    border: 1px solid {p.border}; color: {p.text_muted}; font-weight: 400;
    padding: {px(4)} {px(10)};
}}
QPushButton#SearchPill:hover {{
    border-color: {p.border_strong}; background-color: {p.surface_raised};
}}
QPushButton#SearchPill:focus {{ border: 2px solid {p.focus_ring}; padding: {px(3)} {px(9)}; }}

QLabel#NavCount {{
    color: {p.text_muted}; font-size: {px(TYPOGRAPHY.caption)}; font-weight: 600;
    background: transparent;
}}
QLabel#SectionLabel {{
    color: {p.text_muted}; font-size: {px(TYPOGRAPHY.caption)}; font-weight: 600;
    padding: 0 {px(10)};
}}
QLabel#StatusLink {{ color: {p.accent}; }}
QLabel#Snippet {{ color: {p.text_muted}; }}

QFrame[role="card"] QLabel, QFrame[role="panel"] QLabel,
QFrame[role="dropzone"] QLabel, QWidget[role="inspector"] QLabel {{
    background: transparent;
}}
QFrame#QueueRow {{
    background-color: {p.surface};
    border: 1px solid {p.border};
    border-radius: {px(RADIUS.lg)};
}}
QFrame#QueueRow[selected="true"] {{ border-color: {p.accent}; }}
QFrame#QueueRow QLabel {{ background: transparent; }}
QFrame#ErrorWell {{
    background-color: {p.danger_subtle}; border: none; border-radius: {px(RADIUS.md)};
}}
QFrame#ErrorWell QLabel {{ color: {p.danger}; background: transparent; }}
QFrame#ThumbStrip {{ background-color: {p.surface_alt}; border: none;
    border-right: 1px solid {p.border}; }}
QListWidget#ThumbList {{ background: transparent; border: none; }}
QListWidget#ThumbList::item {{ border: 2px solid transparent; border-radius: {px(RADIUS.md)};
    padding: {px(4)}; color: {p.text_muted}; }}
QListWidget#ThumbList::item:selected {{ border-color: {p.accent}; background: {p.accent_subtle};
    color: {p.accent}; }}
QGraphicsView#PageCanvas {{ background-color: {p.surface_sunken}; border: none; }}
QFrame#PresetCard {{
    background-color: {p.surface}; border: 1px solid {p.border};
    border-radius: {px(RADIUS.lg)};
}}
QFrame#PresetCard:hover {{ border-color: {p.border_strong}; }}
QFrame#PresetCard[selected="true"] {{
    border: 1px solid {p.accent}; background-color: {p.accent_subtle};
}}
QFrame#PresetCard:focus {{ border: 2px solid {p.focus_ring}; }}
QFrame#PresetCard QLabel {{ background: transparent; }}
QFrame#PreviewWell {{ background-color: {p.surface_sunken}; border: 1px solid {p.border};
    border-radius: {px(RADIUS.md)}; }}
QScrollArea#ViewScroll, QScrollArea#ViewScroll > QWidget > QWidget {{
    background: transparent; border: none;
}}
QWidget#SettingsNav QPushButton {{ text-align: left; }}
QFrame#LangPopup {{ background-color: {p.surface_raised}; border: 1px solid {p.border};
    border-radius: {px(RADIUS.lg)}; }}
QLabel#Brandline {{ color: {p.text_muted}; font-size: {px(TYPOGRAPHY.caption)}; }}
"""
