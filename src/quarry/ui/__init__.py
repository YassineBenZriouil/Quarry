"""PySide6 desktop UI. The only package (with ``quarry.app``) that imports Qt.

Module map:

* ``services`` / ``services_fake`` - the single adapter onto quarry.core (+ simulator)
* ``app_state`` - settings wrapper with change signals, theme switching
* ``workers`` - QThreadPool job queue and generic background tasks
* ``history_store`` - persisted job history (JSON in the data dir)
* ``main_window`` - shell: sidebar, stacked views, menus, status bar, toasts
* ``views/`` - home (import + job setup), queue, viewer, library, history, settings
* ``widgets/`` - shared building blocks (drop zone, canvas, toasts, palette, ...)
* ``dialogs/`` - export dialog, crash dialog
"""
