#!/usr/bin/env python3
"""Sinaps'ı kurulum yapmadan çalıştırır: python3 sinaps.py <komut>"""

import sys

if sys.version_info < (3, 11):
    sys.exit("Sinaps için Python 3.11 ya da yenisi gerekli.")

from sinaps.komut import ana

if __name__ == "__main__":
    raise SystemExit(ana())
