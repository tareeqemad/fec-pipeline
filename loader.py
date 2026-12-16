#!/usr/bin/env python3
"""Load the cleaned data into PostgreSQL."""

from fec.database import load

if __name__ == "__main__":
    load.main()
