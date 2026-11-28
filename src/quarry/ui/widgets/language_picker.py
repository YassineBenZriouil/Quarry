"""Multi-select language picker: a button that opens a searchable checklist."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QWidget,
)

from quarry.ui.presets import language_name, languages_summary
from quarry.ui.widgets.common import apply_shadow, label, vbox

INSTALL_HELP = (
    "More languages: on macOS run brew install tesseract-lang; on Windows re-run "
    "the Tesseract installer and tick extra languages. Then reopen this list."
)


class _Popup(QFrame):
    def __init__(self, picker: LanguagePicker) -> None:
        super().__init__(picker, Qt.WindowType.Popup)
        self.setObjectName("LangPopup")
        self.picker = picker
        self.setAccessibleName("Choose languages")
        lay = vbox(self, (8, 8, 8, 8), 6)
        self.search = QLineEdit()
        self.search.setProperty("role", "search")
        self.search.setPlaceholderText("Filter languages")
        self.search.setAccessibleName("Filter languages")
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)
        self.list = QListWidget()
        self.list.setAccessibleName("Languages")
        self.list.setMinimumHeight(220)
        self.list.itemChanged.connect(self._changed)
        lay.addWidget(self.list)
        self.help = label(INSTALL_HELP, "caption", wrap=True, selectable=True)
        self.help.setTextFormat(Qt.TextFormat.PlainText)
        self.help.setMaximumWidth(300)
        lay.addWidget(self.help)
        self.setFixedWidth(320)
        apply_shadow(self, 2)

    def populate(self, available: list[str], selected: list[str]) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        order = sorted(available, key=lambda c: (c not in selected, language_name(c)))
        for code in order:
            it = QListWidgetItem(f"{language_name(code)}  ·  {code}")
            it.setData(Qt.ItemDataRole.UserRole, code)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if code in selected
                             else Qt.CheckState.Unchecked)
            self.list.addItem(it)
        self.list.blockSignals(False)
        self.search.clear()

    def _filter(self, text: str) -> None:
        t = text.strip().lower()
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setHidden(bool(t) and t not in it.text().lower())

    def _changed(self, _it: QListWidgetItem) -> None:
        codes = [self.list.item(i).data(Qt.ItemDataRole.UserRole)
                 for i in range(self.list.count())
                 if self.list.item(i).checkState() == Qt.CheckState.Checked]
        self.picker.set_selected(codes, emit=True)

    def keyPressEvent(self, e: object) -> None:  # noqa: N802
        if getattr(e, "key", lambda: None)() == Qt.Key.Key_Escape:
            self.close()
            self.picker.setFocus()
            return
        super().keyPressEvent(e)  # type: ignore[arg-type]


class LanguagePicker(QComboBox):
    """Looks like a combo box; its popup is a searchable multi-select checklist."""

    changed = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Languages")
        self.setToolTip("Languages in the document. Pick every language that appears.")
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)
        self.addItem("")
        self._available: list[str] = ["eng"]
        self._selected: list[str] = ["eng"]
        self._popup: _Popup | None = None
        self._help = INSTALL_HELP
        self._sync()

    def set_help(self, text: str) -> None:
        self._help = text
        if self._popup is not None:
            self._popup.help.setText(text)

    def showPopup(self) -> None:  # noqa: N802
        self.open_popup()

    def hidePopup(self) -> None:  # noqa: N802
        if self._popup is not None:
            self._popup.close()

    def set_available(self, codes: list[str]) -> None:
        self._available = list(dict.fromkeys(codes or ["eng"]))
        keep = [c for c in self._selected if c in self._available]
        self.set_selected(keep or [self._available[0]])

    def available(self) -> list[str]:
        return list(self._available)

    def selected(self) -> list[str]:
        return list(self._selected)

    def set_selected(self, codes: list[str], emit: bool = False) -> None:
        codes = [c for c in dict.fromkeys(codes) if c]
        if not codes:
            codes = [self._available[0]] if self._available else ["eng"]
        self._selected = codes
        self._sync()
        if emit:
            self.changed.emit(list(codes))

    def _sync(self) -> None:
        text = languages_summary(self._selected)
        self.setItemText(0, text)
        self.setAccessibleDescription(", ".join(language_name(c) for c in self._selected))

    def open_popup(self) -> None:
        if self._popup is None:
            self._popup = _Popup(self)
            self._popup.help.setText(self._help)
        self._popup.populate(self._available, self._selected)
        self._popup.move(self.mapToGlobal(QPoint(0, self.height() + 4)))
        self._popup.show()
        self._popup.search.setFocus()
