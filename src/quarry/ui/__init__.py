"""PySide6 desktop UI. OWNER: UI agent. The only package (with quarry.app) that imports Qt.

Planned modules: main_window.py, widgets/ (drop zone, page viewer with bbox overlay,
results panes: text/tables/entities), workers.py (QRunnable wrapper around
pipeline.run_job emitting ProgressEvent via Qt signals), library_view.py,
settings_dialog.py, theme.py.
"""
