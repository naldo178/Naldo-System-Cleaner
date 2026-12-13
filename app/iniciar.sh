#!/bin/sh
set -e

cd "$SNAP/app"

export PYTHONHOME="$SNAP/usr"
export TCL_LIBRARY="$SNAP/usr/share/tcltk/tcl8.6"
export TK_LIBRARY="$SNAP/usr/share/tcltk/tk8.6"
export FONTCONFIG_PATH="$SNAP/etc/fonts"
export FONTCONFIG_FILE="$SNAP/etc/fonts/fonts.conf"

if [ "$1" = "--test-runtime" ]; then
    exec "$SNAP/usr/bin/python3.10" -c '
import tkinter as tk
import ssl
import encodings
import xml.parsers.expat
import shutil
from pathlib import Path

r = tk.Tk()
r.withdraw()
r.update()
r.destroy()

print("PYTHON: OK")
print("TKINTER: OK")
print("OPENSSL: OK")
print("XML: OK")
print("INTERFACE GRAFICA: OK")
print("DISCO:", shutil.disk_usage(Path.home()))
'
fi

exec "$SNAP/usr/bin/python3.10" \
    -X faulthandler naldo_system_cleaner.py "$@"
