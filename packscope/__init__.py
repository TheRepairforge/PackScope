"""PackScope — companion PC app for the PocketOBI standalone reader.

Reads battery packs (Makita LXT, HiKOKI MultiVolt) through a PocketOBI unit in USB-serial
bridge mode, reusing each firmware's own decode/verdict logic (ported here), and
historizes every reading locally in SQLite. One "gamme" package per battery family
(see docs/ARCHITECTURE.md).
"""

__version__ = "2.0.1"
