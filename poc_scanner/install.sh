#!/bin/bash
# One-time installer. Run:  bash install.sh
set -e
DIR="$HOME/.poc_scanner"
HERE="$(cd "$(dirname "$0")" && pwd)"
command -v python3 >/dev/null || { echo "Python 3 not found. Install it from python.org first."; exit 1; }
mkdir -p "$DIR" "$HOME/.local/bin"
cp "$HERE/stock_scanner.py" "$DIR/"
echo "Creating environment and installing libraries (1-2 minutes)..."
python3 -m venv "$DIR/venv"
"$DIR/venv/bin/pip" install -q --upgrade pip
"$DIR/venv/bin/pip" install -q yfinance pandas numpy
cat > "$HOME/.local/bin/stock" <<LAUNCH
#!/bin/bash
exec "$DIR/venv/bin/python" "$DIR/stock_scanner.py" "\$@"
LAUNCH
chmod +x "$HOME/.local/bin/stock"
if ! grep -q '.local/bin' "$HOME/.zshrc" 2>/dev/null; then
  echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.zshrc"
fi
echo
echo "Installed. Close this Terminal window, open a new one, and type:  stock"
