#!/bin/sh
# Costruisce il pacchetto Debian di Portatile. Autore: Danilo D'Auria - licenza MIT.
set -eu
TAG="${TAG:-${GITHUB_REF_NAME:-v1.3.0}}"
VER="${TAG#v}"
PKG="portatile_${VER}_all"
rm -rf "$PKG" portatile-*-linux.deb
mkdir -p "$PKG/DEBIAN" \
         "$PKG/usr/bin" \
         "$PKG/usr/share/portatile" \
         "$PKG/usr/share/applications" \
         "$PKG/usr/share/icons/hicolor/512x512/apps" \
         "$PKG/usr/share/doc/portatile"

cp portatile.py "$PKG/usr/share/portatile/portatile.py"
cp guida.py "$PKG/usr/share/portatile/guida.py"
cp libretto-portatile.html "$PKG/usr/share/portatile/libretto-portatile.html"
cp LICENSE "$PKG/usr/share/doc/portatile/copyright"
cp LICENZA-CONTENUTI.md "$PKG/usr/share/doc/portatile/LICENZA-CONTENUTI.md"
cp README.md "$PKG/usr/share/doc/portatile/README.md"
cp icon-512.png "$PKG/usr/share/icons/hicolor/512x512/apps/portatile.png"

printf '%s\n' '#!/bin/sh' 'exec python3 /usr/share/portatile/portatile.py "$@"' > "$PKG/usr/bin/portatile"
chmod 755 "$PKG/usr/bin/portatile"

cat > "$PKG/usr/share/applications/portatile.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Portatile
GenericName=GitHub offline
Comment=Clone del sito su un supporto esterno, apertura offline e aggiornamenti
Exec=portatile --gui
Icon=portatile
Terminal=false
Categories=Utility;Development;
Keywords=git;backup;offline;clone;portatile;
StartupNotify=true
DESKTOP

{
  printf '%s\n' "Package: portatile"
  printf '%s\n' "Version: ${VER}"
  printf '%s\n' "Section: utils"
  printf '%s\n' "Priority: optional"
  printf '%s\n' "Architecture: all"
  printf '%s\n' "Depends: python3 (>= 3.8), git"
  printf '%s\n' "Recommends: python3-tk"
  printf '%s\n' "Installed-Size: $(du -sk "$PKG" | cut -f1)"
  printf '%s\n' "Maintainer: Danilo D'Auria <danilodauria.site@gmail.com>"
  printf '%s\n' "Homepage: https://danilodauria.github.io/portatile/"
  printf '%s\n' "Description: Il tuo GitHub a casa, su un supporto esterno"
  printf '%s\n' " Portatile prepara un clone di Git del sito su un disco esterno, con uno"
  printf '%s\n' " specchio completo da clonare senza Internet, lo apre con un server locale"
  printf '%s\n' " e lo aggiorna da GitHub. Usa le credenziali Git del computer."
} > "$PKG/DEBIAN/control"

dpkg-deb --root-owner-group --build "$PKG"
mv "${PKG}.deb" "portatile-${TAG}-linux.deb"
echo "Creato: portatile-${TAG}-linux.deb"
