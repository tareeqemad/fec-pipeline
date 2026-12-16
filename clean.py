#!/usr/bin/env python3
"""Clean the raw FEC filings and match donors."""

from fec.clean import pipeline

if __name__ == "__main__":
    pipeline.main()
