"""Stylesheet additions for Quarry-specific widgets (appended after the theme QSS).

Everything generic (buttons, inputs, cards, badges, tabs, progress, menus) comes from
``quarry.ui.theme.qss``. This file only styles widgets the theme has no hook for,
using the ybz design system tokens (LTB ``--c-*``):

* LTB sidebar parts: wordmark title, group headers, ⌘K pill, queue count, version;
* LTB ``TabSwitcher`` (``#Segmented``) and ``CopyButton`` done state;
* LTB command palette; flat toasts (``surface_1``, ``border_sub``, radius 10);
* FlipClock dialogs (``QDialog#Sheet``: frameless, the card draws the radius);
* queue rows, the error well, viewer thumbnails, canvas, library list card.
"""

from __future__ import annotations

from quarry.ui.theme import RADIUS, TYPOGRAPHY, get_theme


def extra_qss(theme: str, scale: float = 1.0) -> str:
    p = get_theme(theme).palette

    def px(v: float) -> str:
        return f"{max(1, round(v * scale))}px" if v else "0px"

    return f"""
/* ---- Page chrome ------------------------------------------------------ */
QWidget#PageHeader {{ background: transparent; }}
QScrollArea#ViewScroll, QScrollArea#ViewScroll > QWidget > QWidget {{
    background: transparent; border: none;
}}
QSplitter#HomeSplitter::handle, QSplitter#ViewerSplitter::handle {{ background: transparent; }}

/* ---- Sidebar (LTB Sidebar) ------------------------------------------- */
QLabel#SidebarTitle {{ font-weight: 600; }}
QFrame#NavGroup {{
    background: transparent; border: 1px solid transparent; border-radius: {px(RADIUS.tab)};
}}
QFrame#NavGroup:hover {{ background-color: {p.hover}; }}
QFrame#NavGroup:focus {{ border: 2px solid {p.focus_ring}; }}
QFrame#NavGroup QLabel {{ font-weight: 600; }}
QFrame#SidebarDivider {{ background-color: {p.border_sub}; border: none;
    min-height: 1px; max-height: 1px; }}
QLabel#NavCount {{
    color: {p.text_4}; font-size: {px(TYPOGRAPHY.caption)}; background: transparent;
}}
QPushButton[role="nav"][collapsed="true"] {{ padding: 0 {px(15)}; }}
QPushButton[role="nav"][collapsed="true"]:focus {{ padding: 0 {px(14)}; }}
QLabel#SidebarVersion {{ color: {p.text_4}; font-size: {px(11)}; }}
QPushButton#KbdButton {{
    min-height: {px(18)}; max-height: {px(18)}; padding: 0 {px(5)};
    border: 1px solid {p.border_in}; border-radius: {px(5)};
    background: transparent; color: {p.text_4};
    font-size: {px(TYPOGRAPHY.label)}; font-weight: 500;
}}
QPushButton#KbdButton:hover {{ color: {p.text_1}; border-color: {p.text_1}; }}
QPushButton#KbdButton:focus {{ border: 1px solid {p.focus_ring}; color: {p.text_1}; }}

/* ---- Segmented control (LTB TabSwitcher / FlipClock option rows) ------ */
QFrame#Segmented {{
    background-color: {p.surface_1};
    border: 1px solid {p.border_sub};
    border-radius: {px(RADIUS.md)};
}}
QPushButton#SegmentButton {{
    min-height: {px(28)}; max-height: {px(28)};
    padding: 0 {px(12)};
    border: 1px solid transparent; border-radius: {px(RADIUS.tab)};
    background: transparent; color: {p.text_4};
    font-size: {px(TYPOGRAPHY.body)}; font-weight: 500;
}}
QPushButton#SegmentButton:hover {{ color: {p.text_2}; border-color: transparent; }}
QPushButton#SegmentButton:checked {{
    background-color: {p.active}; border-color: {p.active}; color: {p.text_1};
}}
QPushButton#SegmentButton:focus {{ border: 2px solid {p.focus_ring}; padding: 0 {px(11)};
    min-height: {px(26)}; max-height: {px(26)}; color: {p.text_1}; }}
QPushButton#SegmentButton:disabled {{ color: {p.text_6}; }}

/* ---- Copy button (LTB CopyButton: "Copied" for 1.5 s) ----------------- */
QPushButton#CopyButton[done="true"] {{ border-color: {p.text_1}; color: {p.text_1}; }}

/* ---- Toasts: flat, surface_1, border_sub, radius 10 ------------------- */
QFrame#QuarryToast {{
    background-color: {p.surface_1};
    border: 1px solid {p.border_sub};
    border-radius: {px(RADIUS.md)};
}}
QFrame#QuarryToast QLabel {{ background: transparent; color: {p.text_2}; }}
QFrame#QuarryToast QPushButton[tone="accent"] {{ color: {p.text_1}; font-weight: 600; }}

/* ---- Command palette (LTB CommandPalette) ----------------------------- */
QFrame#CommandPalette {{
    background-color: {p.surface_1};
    border: 1px solid {p.border_main};
    border-radius: {px(RADIUS.xl)};
}}
QFrame#PaletteInputRow {{ background: transparent; border: none;
    border-bottom: 1px solid {p.border_sub}; border-radius: 0; }}
QFrame#CommandPalette QLineEdit {{
    border: none; border-radius: 0; background: transparent;
    min-height: {px(50)}; max-height: {px(50)}; padding: 0;
    font-size: {px(TYPOGRAPHY.input)};
}}
QFrame#CommandPalette QListWidget {{ border: none; background: transparent; }}

/* ---- FlipClock dialogs ------------------------------------------------ */
QDialog#Sheet {{ background: transparent; }}
QFrame#SheetFrame {{
    background-color: {p.surface_2};
    border: 1px solid {p.border_sub};
    border-radius: {px(RADIUS.lg)};
}}

/* ---- Import ----------------------------------------------------------- */
QFrame[role="dropzone"] {{ background-color: transparent; }}
QFrame[role="dropzone"][active="true"] {{ background-color: transparent; }}
QFrame#StagedRow {{ background: transparent; border: none;
    border-bottom: 1px solid {p.border_sub}; border-radius: 0; }}
QFrame#StagedRow[last="true"] {{ border-bottom: none; }}
QFrame#FormatCard {{
    background: transparent; border: 1px solid {p.border_in}; border-radius: {px(RADIUS.md)};
}}
QFrame#FormatCard:hover {{ border-color: {p.text_4}; }}
QFrame#FormatCard[selected="true"] {{ background-color: {p.active}; border-color: {p.text_1}; }}
QFrame#FormatCard:focus {{ border: 2px solid {p.focus_ring}; }}
QFrame#FormatCard QLabel {{ background: transparent; }}

/* ---- Queue ------------------------------------------------------------ */
QListWidget#QueueList {{ background: transparent; border: none; }}
QListWidget#QueueList::item, QListWidget#QueueList::item:selected,
QListWidget#QueueList::item:hover {{ background: transparent; border: none; }}
QFrame#QueueRow {{
    background: transparent; border: 1px solid transparent; border-radius: {px(RADIUS.md)};
}}
QFrame#QueueRow[selected="true"] {{ background-color: {p.active}; border-color: {p.active}; }}
QFrame#QueueRow QLabel {{ background: transparent; }}
/* Error well: legible copy (error_text) beside a red border and icon. */
QFrame#ErrorWell {{
    background: transparent; border: 1px solid {p.error}; border-radius: {px(RADIUS.md)};
}}
QFrame#ErrorWell QLabel {{ background: transparent; }}

/* ---- Viewer ----------------------------------------------------------- */
QListWidget#ThumbList {{ background: transparent; border: none; }}
QListWidget#ThumbList::item {{
    border: 1px solid transparent; border-radius: {px(RADIUS.md)};
    padding: {px(4)}; color: {p.text_4};
}}
QListWidget#ThumbList::item:hover {{ background: {p.hover}; }}
QListWidget#ThumbList::item:selected {{
    border-color: {p.text_1}; background: {p.active}; color: {p.text_1};
}}
QGraphicsView#PageCanvas {{ background-color: {p.bg}; border: none; border-radius: 0; }}
QTabWidget#ResultTabs::pane {{ border: none; top: 0; }}

/* ---- Library ---------------------------------------------------------- */
QListView#LibraryList {{ background: transparent; border: none; }}
QListView#LibraryList[mode="list"] {{
    background-color: {p.surface_2}; border: 1px solid {p.border_sub};
    border-radius: {px(RADIUS.lg)};
}}
QListView#LibraryList::item, QListView#LibraryList::item:selected,
QListView#LibraryList::item:hover {{ background: transparent; border: none; }}
QTreeWidget#HistoryTree {{ border-radius: {px(RADIUS.lg)}; padding: {px(8)}; }}

/* ---- Small bits ------------------------------------------------------- */
QFrame#LangPopup {{ background-color: {p.surface_1}; border: 1px solid {p.border_main};
    border-radius: {px(RADIUS.md)}; }}
QLabel#StatusLink {{ color: {p.text_1}; }}
"""
