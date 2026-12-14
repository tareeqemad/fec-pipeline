#!/usr/bin/env python3
"""Find map points for the cleaned addresses.

Run: python geocode.py
     python geocode.py --cache-only   use the cache alone, ask no map service
"""

from fec.geocoding.pipeline import main

if __name__ == "__main__":
    main()
