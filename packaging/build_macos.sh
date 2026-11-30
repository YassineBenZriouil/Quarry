#!/usr/bin/env bash
# Build dist/Quarry.app and dist/Quarry-mac-AppleSilicon.dmg (arm64) or
# dist/Quarry-mac-Intel.dmg (x86_64). The .dmg names carry no version on purpose: the
# website links to https://github.com/<repo>/releases/latest/download/<name>.
#
# Usage: packaging/build_macos.sh [--no-tesseract] [--no-dmg]
#
# Environment:
#   CODESIGN_IDENTITY   "Developer ID Application: ..." to sign for distribution.
#                       Default "-" = ad-hoc signature (runs locally, Gatekeeper warns).
#   NOTARIZE_PROFILE    notarytool keychain profile; when set (and a real identity is
#                       used) the .dmg is notarized and stapled.
#   TESS_LANGS          space-separated tessdata languages to bundle (default "eng osd").
set -euo pipefail

cd "$(dirname "$0")/.."
ROOT=$(pwd)

BUNDLE_TESS=1
MAKE_DMG=1
for arg in "$@"; do
  case "$arg" in
    --no-tesseract) BUNDLE_TESS=0 ;;
    --no-dmg) MAKE_DMG=0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

IDENTITY=${CODESIGN_IDENTITY:--}
ARCH=$(uname -m)
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' src/quarry/__init__.py)
APP="dist/Quarry.app"
case "$ARCH" in
  arm64) DMG="dist/Quarry-mac-AppleSilicon.dmg" ;;
  x86_64) DMG="dist/Quarry-mac-Intel.dmg" ;;
  *) echo "unsupported architecture: $ARCH" >&2; exit 2 ;;
esac

echo "==> Quarry ${VERSION} (${ARCH})"
uv sync --locked --group build

echo "==> PyInstaller"
rm -rf build/quarry dist/Quarry dist/Quarry.app
uv run --group build pyinstaller --noconfirm --clean \
  --distpath dist --workpath build/quarry packaging/quarry.spec

# PyInstaller's one-folder COLLECT output is redundant once the .app exists.
rm -rf dist/Quarry

if [[ $BUNDLE_TESS == 1 ]]; then
  echo "==> Bundling Tesseract into Contents/Resources/tesseract"
  LANG_ARGS=()
  for l in ${TESS_LANGS:-eng osd}; do LANG_ARGS+=(--lang "$l"); done
  uv run python packaging/macos/bundle_tesseract.py "$APP/Contents/Resources" "${LANG_ARGS[@]}"
fi

# The spec trims unused Qt frameworks (QML, Quick, Pdf, VirtualKeyboard), but
# PyInstaller still writes symlinks to them. Dangling links make
# `codesign --verify --deep --strict` fail, so remove them before signing.
echo "==> Removing dangling symlinks"
find "$APP" -type l ! -exec test -e {} \; -print -delete | sed 's/^/    /'

echo "==> Codesign (identity: ${IDENTITY})"
SIGN_ARGS=(--force --timestamp=none --sign "$IDENTITY")
if [[ "$IDENTITY" != "-" ]]; then
  SIGN_ARGS=(--force --timestamp --options runtime
             --entitlements packaging/macos/entitlements.plist --sign "$IDENTITY")
fi
# Sign nested Mach-O files first (bundled tesseract), then the app itself.
if [[ -d "$APP/Contents/Resources/tesseract" ]]; then
  find "$APP/Contents/Resources/tesseract" -type f \( -name '*.dylib' -o -perm -u+x \) \
    -exec codesign "${SIGN_ARGS[@]}" {} \;
fi
codesign "${SIGN_ARGS[@]}" --deep "$APP"
if ! codesign --verify --deep --strict "$APP"; then
  echo "error: signature verification failed" >&2
  exit 1
fi
echo "    signature OK"

if [[ $MAKE_DMG == 1 ]]; then
  echo "==> DMG"
  STAGE=$(mktemp -d)
  trap 'rm -rf "$STAGE"' EXIT
  cp -R "$APP" "$STAGE/"
  ln -s /Applications "$STAGE/Applications"
  cp LICENSE "$STAGE/LICENSE.txt"
  rm -f "$DMG"
  hdiutil create -volname "Quarry ${VERSION}" -srcfolder "$STAGE" \
    -fs HFS+ -format UDZO -imagekey zlib-level=9 -ov "$DMG" >/dev/null
  if [[ "$IDENTITY" != "-" ]]; then
    codesign --force --timestamp --sign "$IDENTITY" "$DMG"
    if [[ -n "${NOTARIZE_PROFILE:-}" ]]; then
      echo "==> Notarizing"
      xcrun notarytool submit "$DMG" --keychain-profile "$NOTARIZE_PROFILE" --wait
      xcrun stapler staple "$DMG"
    fi
  fi
fi

echo "==> Done"
du -sh "$APP"
[[ $MAKE_DMG == 1 ]] && du -sh "$DMG"
exit 0
