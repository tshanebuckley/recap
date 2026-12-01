#!/bin/sh
# recap @VERSION@: offline installer for Linux and macOS.
#   ./install.sh [folder]     default: ~/Applications/recap-@VERSION@ (Mac), ~/.local/share/recap/@VERSION@ (Linux)
# Set RECAP_NO_ICON=1 to skip the desktop icon.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
case "$(uname -s)" in
  Darwin) DEFAULT="$HOME/Applications/recap-@VERSION@" ;;
  *) DEFAULT="${XDG_DATA_HOME:-$HOME/.local/share}/recap/@VERSION@" ;;
esac
TARGET="${1:-$DEFAULT}"
echo "Installing recap @VERSION@ into $TARGET (a few minutes)..."
mkdir -p "$TARGET"
"$HERE/recap-env.sh" -o "$TARGET" -s bash -q

# the pretrained StarDist model, so the first run needs no internet (kept if already there:
# StarDist may have cached it differently, and copying over it fails)
if [ -e "$HOME/.keras/models/StarDist2D/2D_versatile_fluo" ]; then
  echo "StarDist model already in $HOME/.keras/models (kept)"
else
  mkdir -p "$HOME/.keras/models"
  cp -R "$HERE/stardist-models/StarDist2D" "$HOME/.keras/models/"
fi

# the assistant's built-in model, if this bundle carries it (built with --with-ai-model)
if [ -d "$HERE/ai-models" ]; then
  case "$(uname -s)" in
    Darwin) AIDEST="$HOME/Library/Application Support/recap/ai-models" ;;
    *) AIDEST="${XDG_DATA_HOME:-$HOME/.local/share}/recap/ai-models" ;;
  esac
  mkdir -p "$AIDEST"
  for f in "$HERE"/ai-models/*.gguf; do
    [ -e "$f" ] || continue
    if [ -e "$AIDEST/$(basename "$f")" ]; then echo "AI model $(basename "$f") already installed (kept)"
    else echo "Copying the AI model (about 3 GB)..."; cp "$f" "$AIDEST/"; fi
  done
fi

# ... or the release's parts of it (downloaded next to the bundle's zip, or put in this folder)
AIPART=""
for d in "$HERE" "$(dirname "$HERE")"; do
  for f in "$d"/*.gguf.part1of*; do [ -e "$f" ] && AIPART="$f" && break 2; done
done

cat > "$TARGET/recap" <<EOS
#!/bin/bash
# recap launcher: activates the installed environment and runs recap.
. "$TARGET/activate.sh"
export RECAP_LAUNCHER="$TARGET/recap"
exec python -m recap "\$@"
EOS
chmod +x "$TARGET/recap"
"$TARGET/recap" --version
if [ -n "$AIPART" ]; then
  if [ -n "$("$TARGET/recap" ai model status | grep '^file: /')" ]; then echo "AI model already installed (kept)"
  else echo "Installing the AI model from $(dirname "$AIPART") (about 3 GB)..."
    "$TARGET/recap" ai model install "$AIPART" || echo "The AI model was not installed (see above); recap works without it."
  fi
fi
echo "Checking the assistant's built-in AI (a minute or two when the model is installed)..."
"$TARGET/recap" ai model check || echo "WARNING: the assistant's built-in AI does not work on this computer (see above)."
if [ "${RECAP_NO_ICON:-0}" != "1" ]; then "$TARGET/recap" desktop-icon; fi
echo
echo "Done. Open recap from its desktop icon, or run:  $TARGET/recap --help"
echo "Fiji is not included: install it from https://fiji.sc, then run:  $TARGET/recap fiji set <Fiji folder>"
