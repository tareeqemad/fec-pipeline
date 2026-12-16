#!/usr/bin/env python3
"""Load the cleaned data into PostgreSQL."""

from fec.database.pipeline import main

if __name__ == "__main__":
    main()
