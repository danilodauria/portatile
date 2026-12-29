#!/bin/sh
# Costruisce Portatile.app e il .dmg. Autore: Danilo D'Auria - licenza MIT.
set -eu
TAG="${TAG:-${GITHUB_REF_NAME:-v1.3.0}}"
VER="${TAG#v}"
APP="Portatile.app"
STAGE="portatile-${TAG}-macos"

rm -rf "$APP" "$STAGE" "${STAGE}.dmg"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

cp portatile.py "$APP/Contents/Resources/portatile.py"
cp guida.py "$APP/Contents/Resources/guida.py"
cp libretto-portatile.html "$APP/Contents/Resources/libretto-portatile.html"

# icona .icns dall'immagine 512
if command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
  ICONSET="icon.iconset"
  rm -rf "$ICONSET"; mkdir -p "$ICONSET"
  for misura in 16 32 128 256 512; do
    sips -z $misura $misura icon-512.png --out "$ICONSET/icon_${misura}x${misura}.png" >/dev/null
    doppia=$((misura * 2))
    sips -z $doppia $doppia icon-512.png --out "$ICONSET/icon_${misura}x${misura}@2x.png" >/dev/null
  done
  iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/Portatile.icns"
  rm -rf "$ICONSET"
fi

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Portatile</string>
  <key>CFBundleDisplayName</key><string>Portatile</string>
  <key>CFBundleIdentifier</key><string>it.danilodauria.portatile</string>
  <key>CFBundleVersion</key><string>${VER}</string>
  <key>CFBundleShortVersionString</key><string>${VER}</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleExecutable</key><string>Portatile</string>
  <key>CFBundleIconFile</key><string>Portatile</string>
  <key>LSMinimumSystemVersion</key><string>10.13</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST

cat > "$APP/Contents/MacOS/Portatile" <<'AVVIO'
#!/bin/sh
# Avvia la finestra grafica di Portatile; senza tkinter apre il terminale.
DOVE="$(cd "$(dirname "$0")/../Resources" && pwd)"
cd "$DOVE" || exit 1
if python3 -c "import tkinter" >/dev/null 2>&1; then
  exec python3 portatile.py --gui
fi
exec python3 portatile.py --aiuto
AVVIO
chmod +x "$APP/Contents/MacOS/Portatile"

mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
cp README.md LICENZA-CONTENUTI.md LICENSE "$STAGE/"
hdiutil create -volname "Portatile ${VER}" -srcfolder "$STAGE" -ov -format UDZO "${STAGE}.dmg"
echo "Creato: ${STAGE}.dmg"
