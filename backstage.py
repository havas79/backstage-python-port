#!/usr/bin/env python3
"""Backstage (LIVECLUB / The Art Department, 1993) - Python port.

Usage:  python backstage.py [GAME_FOLDER] [--scale N] [--level N]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from bsport.app import main  # noqa: E402

if __name__ == '__main__':
    sys.exit(main())
