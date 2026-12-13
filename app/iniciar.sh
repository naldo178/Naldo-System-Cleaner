#!/bin/sh
cd "$SNAP/app"
export PYTHONHOME="$SNAP/usr"
export TCL_LIBRARY="$SNAP/usr/share/tcltk/tcl8.6"
export TK_LIBRARY="$SNAP/usr/share/tcltk/tk8.6"
exec "$SNAP/usr/bin/python3" naldo_system_cleaner.py "$@"
