#!/bin/sh
set -eu
TAG="${TAG:-$GITHUB_REF_NAME}"
STAGE="portatile-${TAG}-macos"
rm -rf "$STAGE" "${STAGE}.dmg"
mkdir -p "$STAGE"
cp portatile.py "$STAGE/portatile.py"
printf '%s\n' '#!/bin/sh' 'cd "$(dirname "$0")"' 'exec python3 portatile.py "$@"' > "$STAGE/avvia.sh"
chmod +x "$STAGE/avvia.sh"
hdiutil create -volname "Portatile" -srcfolder "$STAGE" -ov -format UDZO "portatile-${TAG}-macos.dmg"
