#!/usr/bin/env python3
"""Give each new occupation a category with Claude, as a row of the reviewed table.

Run: python categorize.py   (after clean.py, then run clean.py again)
"""

from fec.categorize.pipeline import main

if __name__ == "__main__":
    main()
