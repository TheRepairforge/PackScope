"""Display scale for cell bars and the printed health card — shared by every gamme.

These are presentation values (the bar range and the warn / bad spread bands the UI colours
by), not verdict rules: each gamme keeps its own verdict thresholds next to its decoder, and
they are mirrored from that gamme's firmware.
"""

CELL_V_MIN = 2.5     # bottom of the bar scale
CELL_V_MAX = 4.2     # top of the bar scale (full cell)
DIFF_WARN = 0.15     # spread band: warn
DIFF_BAD = 0.30      # spread band: bad
