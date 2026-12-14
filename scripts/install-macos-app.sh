#!/usr/bin/env bash
# Install this checkout as ~/Applications/Harbor.app: a real app name and icon
# in the Dock and the menu bar, running the checkout's own environment.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
uv_bin="$(command -v uv)"
python="$root/.venv/bin/python"
app="${HARBOR_APP:-$HOME/Applications/Harbor.app}"

if [[ ! -x "$python" ]]; then
  echo "harbor: run 'uv sync' in $root first" >&2
  exit 1
fi

rm -rf "$app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
"$python" "$root/scripts/make_icon.py" "$app/Contents/Resources/Harbor.icns"

cat > "$app/Contents/MacOS/Harbor" <<EOF
#!/bin/bash
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
exec "$uv_bin" run --project "$root" harbor gui
EOF
chmod +x "$app/Contents/MacOS/Harbor"

cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Harbor</string>
  <key>CFBundleDisplayName</key><string>Harbor</string>
  <key>CFBundleIdentifier</key><string>dev.tacoda.harbor</string>
  <key>CFBundleExecutable</key><string>Harbor</string>
  <key>CFBundleIconFile</key><string>Harbor</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.9.1</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSPrincipalClass</key><string>NSApplication</string>
</dict>
</plist>
PLIST

echo "Installed $app"
