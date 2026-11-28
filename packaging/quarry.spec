# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Quarry (one-folder build).

Produces, in ``dist/``:

* macOS:   ``Quarry.app`` (GUI executable ``Contents/MacOS/Quarry`` plus the console CLI
           ``Contents/MacOS/quarry-cli``)
* Windows: ``Quarry/`` folder with ``Quarry.exe`` (windowed) and ``quarry-cli.exe``
           (console), sharing one set of libraries.

The CLI is called ``quarry-cli`` because macOS and Windows file systems are
case-insensitive: ``Quarry`` and ``quarry`` would be the same file.

Run from the repo root:  ``uv run --group build pyinstaller packaging/quarry.spec``
(see packaging/README.md and the build_* scripts).
"""

import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

SPEC_DIR = Path(SPECPATH).resolve()  # noqa: F821 - injected by PyInstaller
ROOT = SPEC_DIR.parent
ASSETS = ROOT / "assets"
BRAND = ASSETS / "brand"
IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"


def _version() -> str:
    text = (ROOT / "src" / "quarry" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    return m.group(1) if m else "0.0.0"


VERSION = _version()

# Quarry loads engines/pipeline stages by module name (importlib), so collect all of it.
hiddenimports = collect_submodules("quarry")

datas = [
    # icons.py looks in sys._MEIPASS/assets first.
    (str(ASSETS), "assets"),
    # AGPL-3.0-or-later: ship the licence text (Contents/Resources/LICENSE, _internal\\LICENSE).
    (str(ROOT / "LICENSE"), "."),
    # rapidocr: config.yaml + the bundled ONNX models (det/cls/rec).
    *collect_data_files("rapidocr_onnxruntime"),
]
# dist-info metadata so `quarry doctor` (importlib.metadata.version) can report versions.
for _dist in (
    "numpy",
    "opencv-python",
    "pymupdf",
    "onnxruntime",
    "rapidocr-onnxruntime",
    "pillow",
    "PySide6",
    "shiboken6",
    "openpyxl",
    "python-docx",
    "platformdirs",
):
    try:
        datas += copy_metadata(_dist)
    except Exception as exc:  # missing on this platform: report, don't fail the build
        print(f"quarry.spec: no metadata for {_dist}: {exc}")

# Keep the bundle lean: Quarry only uses QtCore/QtGui/QtWidgets/QtSvg. PyInstaller's
# PySide6 hooks only collect plugins for the Qt modules that end up imported, so
# excluding the big ones also drops their plugins (webengine, multimedia, 3D, QML...).
excludes = [
    "tkinter",
    "_tkinter",
    "matplotlib",
    "IPython",
    "pytest",
    "pytesseract",
    # optional `handwriting` extra; not shipped in the desktop build
    "torch",
    "transformers",
    # unused Qt modules
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebChannel",
    "PySide6.QtWebSockets",
    "PySide6.QtWebView",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQuick3D",
    "PySide6.QtQuickControls2",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DExtras",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtSpatialAudio",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtGraphs",
    "PySide6.QtGraphsWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtLocation",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSerialBus",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtRemoteObjects",
    "PySide6.QtScxml",
    "PySide6.QtStateMachine",
    "PySide6.QtTextToSpeech",
    "PySide6.QtHttpServer",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtUiTools",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtNetworkAuth",
    "PySide6.QtAxContainer",
    "PySide6.QtCanvasPainter",
    # pymupdf's optional layout-analysis package (~50 MB of ONNX models); unused.
    "pymupdf.layout",
]

# Files the hooks still drag in that Quarry never loads. Matched against the
# destination path with "/" separators.
_TRIM = re.compile(
    r"(^|/)("
    r"pymupdf/layout/|pymupdf/mupdf-devel/"
    # Qt plugins that would pull in QtQuick/QtQml/QtPdf/QtNetwork frameworks
    r"|PySide6/Qt/plugins/(platforminputcontexts/[^/]*virtualkeyboard|imageformats/[^/]*qpdf"
    r"|tls/|networkinformation/)"
    r"|PySide6/plugins/(platforminputcontexts/[^/]*virtualkeyboard|imageformats/[^/]*qpdf"
    r"|tls/|networkinformation/)"
    r"|PySide6/Qt/lib/Qt(Quick|Qml|QmlMeta|QmlModels|QmlWorkerScript|VirtualKeyboard"
    r"|VirtualKeyboardQml|Pdf)\.framework/"
    r"|PySide6/Qt6(Quick|Qml|QmlMeta|QmlModels|QmlWorkerScript|VirtualKeyboard"
    r"|VirtualKeyboardQml|Pdf)\.dll"
    r")",
    re.IGNORECASE,
)


def _trim(toc):
    return [e for e in toc if not _TRIM.search(e[0].replace("\\", "/"))]


def _analysis(script: str):
    return Analysis(  # noqa: F821
        [str(SPEC_DIR / script)],
        pathex=[str(ROOT / "src")],
        binaries=[],
        datas=datas,
        hiddenimports=hiddenimports,
        hookspath=[],
        runtime_hooks=[],
        excludes=excludes,
        noarchive=False,
        optimize=0,
    )


a_gui = _analysis("entry_gui.py")
a_cli = _analysis("entry_cli.py")

icon = str(BRAND / ("quarry.icns" if IS_MAC else "quarry.ico"))

exe_gui = EXE(  # noqa: F821
    PYZ(a_gui.pure),  # noqa: F821
    a_gui.scripts,
    [],
    exclude_binaries=True,
    name="Quarry",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    # macOS: off, because quarry.ui.file_open handles QFileOpenEvent directly
    # (Finder "Open with", Dock drops), both at launch and while running.
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
)

exe_cli = EXE(  # noqa: F821
    PYZ(a_cli.pure),  # noqa: F821
    a_cli.scripts,
    [],
    exclude_binaries=True,
    name="quarry-cli",
    debug=False,
    strip=False,
    upx=False,
    console=True,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
)

coll = COLLECT(  # noqa: F821
    exe_gui,
    exe_cli,
    _trim(a_gui.binaries + a_cli.binaries),
    _trim(a_gui.datas + a_cli.datas),
    strip=False,
    upx=False,
    name="Quarry",
)

if IS_MAC:
    _doc_types = [
        {
            "CFBundleTypeName": "Image",
            "CFBundleTypeRole": "Viewer",
            "LSHandlerRank": "Alternate",
            "LSItemContentTypes": [
                "public.image",
                "public.png",
                "public.jpeg",
                "public.tiff",
                "com.microsoft.bmp",
                "org.webmproject.webp",
            ],
        },
        {
            "CFBundleTypeName": "PDF Document",
            "CFBundleTypeRole": "Viewer",
            "LSHandlerRank": "Alternate",
            "LSItemContentTypes": ["com.adobe.pdf"],
        },
    ]
    app = BUNDLE(  # noqa: F821
        coll,
        name="Quarry.app",
        icon=icon,
        bundle_identifier="app.quarry.desktop",
        version=VERSION,
        info_plist={
            "CFBundleName": "Quarry",
            "CFBundleDisplayName": "Quarry",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "LSMinimumSystemVersion": "14.0",
            "LSApplicationCategoryType": "public.app-category.productivity",
            "NSHighResolutionCapable": True,
            # COLLECT inherits console=True from the CLI exe, which makes PyInstaller set
            # LSBackgroundOnly (no Dock icon, no menu bar). The app is a regular GUI app.
            "LSBackgroundOnly": False,
            # Follow the system light/dark appearance.
            "NSRequiresAquaSystemAppearance": False,
            "NSSupportsAutomaticGraphicsSwitching": True,
            "NSHumanReadableCopyright": "Quarry contributors. Licensed under AGPL-3.0-or-later.",
            "CFBundleDocumentTypes": _doc_types,
        },
    )
