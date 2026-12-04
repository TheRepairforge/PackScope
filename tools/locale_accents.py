"""Per-key accent overrides for the generated Desk catalogs.

The firmware STRTAB is ASCII-only (embedded font can't render accents). The Desk
has no such limit, so `gen_locales.py` applies these overrides to restore proper
accents. This is RE-ACCENTUATION, not retranslation: the wording stays identical
to the firmware, we only add the diacritics the firmware had to drop — so the two
tools keep the same terminology ("no gap").

Only keys whose value differs from the firmware ASCII are listed; anything absent
is emitted verbatim. EN never needs overrides.

Confidence:
  * fr — complete, author-reviewed (JP is French).
  * de / es — best-effort mechanical restoration (umlaut/ß, tilde/acute). Flagged
    for a NATIVE review pass; `gen_locales.py --check` reports any still-ASCII
    strings so nothing is silently missed.
"""

ACCENTS = {
    # -------------------------------------------------------------------- French
    "fr": {
        "S_REPAIR": "Réparer",
        "S_ABOUT": "À propos",
        "S_SETTINGS": "Réglages",
        "S_FLIP": "Écran inversé",
        "S_UNLOCK": "DÉBLOQUER",
        "S_HARDWARE_FIX": "RÉPA MATÉRIEL",
        "S_SUSPECT_HW": "RÉPA MAT. POSS.",
        "S_HDR_HEALTH": "Santé",
        "S_HDR_IDENTITY": "Identité",
        "S_SPREAD": "Écart",
        "S_CONDITION": "État",
        "S_OVERDISCHARGE": "Sur-décharge",
        "S_MODEL": "Modèle",
        "S_CAPACITY": "Capacité",
        "S_PRODUCED": "Fabriqué",
        "S_ASSEMBLED": "Assemblé",
        "S_LATCHED_FAULT": "Défaut latché",
        "S_CELL_BALANCE": "Équilibre cell",
        "S_FAULTV": "défaut",
        "S_NOT_LOCKED": "NON VERROUILLÉ",
        "S_REPAIRS_FALSE_ONLY": "Répare un faux verrou seulement.",
        "S_AFTER": "Après",
        "S_RETRY_REINSERT": "Pour réessayer, retirer et remettre le pack.",
        "S_LOCKEDV": "VERROUILLÉ",
        "S_WORKING": "En cours...",
        "S_HW_SENSE": "Fil de mesure cassé",
        "S_HW_IMB": "Déséquilibre cellules",
        "S_ACT_SENSE": "Ressouder le fil du groupe %d",
        "S_ACT_WEAK": "Mesurer le groupe %d au multimètre",
        "S_ACT_IMB": "Groupe %d bas: charge lente, recontrôler",
        "S_ACT_THERM": "Relire à froid, puis contrôler NTC",
        "S_FIX_HW_FIRST": "RÉPARER LE MATÉRIEL",
        "S_BMS_MEMORISED": "Le BMS a mémorisé une faute",
        "S_WHY_OD": "Laissé à plat (sur-décharge).",
        "S_WHY_OL": "Utilisé en surcharge.",
        "S_WHY_WEAR": "Cohérent avec usure normale.",
        "S_WHY_UNCLEAR": "Cause floue - voir compteurs Santé.",
        "S_TOAST_FIXHW": "Réparer le matériel",
        "S_TOAST_NOTHING": "Rien à réparer",
        "S_FRAME_STORE_PC": "répare -> stocke -> power-cycle",
    },
    # ------------------------------------------------------------------- German
    # NEEDS NATIVE REVIEW. Mechanical ae/oe/ue -> ä/ö/ü and ss -> ß restoration.
    "de": {
        "S_PC_BRIDGE": "PC-Brücke",
        "S_BRIDGE_BOOT": "PC-Brücke b.Start",
        "S_HDR_IDENTITY": "Identität",
        "S_OVERLOAD": "Überlast",
        "S_CAPACITY": "Kapazität",
        "S_WILL_HOLD": "HÄLT",
        "S_WONT_HOLD": "HÄLT NICHT",
        "S_HW_THERM": "Temp-Wert auffällig",
        "S_ACT_SENSE": "Sense-Draht Gruppe %d löten",
        "S_ACT_THERM": "Kalt messen, dann NTC prüfen",
        "S_UNLIKELY_HOLD": "HÄLT WOHL NICHT",
        "S_WHY_OL": "Wohl überlastet.",
        "S_WHY_WEAR": "Normaler Verschleiß.",
        "S_WHY_UNCLEAR": "Ursache unklar - Zustand prüfen.",
    },
    # ------------------------------------------------------------------ Spanish
    # NEEDS NATIVE REVIEW. Mechanical acute/tilde restoration.
    "es": {
        "S_BATTERY": "Batería",
        "S_TOOLS": "Útiles",
        "S_NO_PACK": "SIN BATERÍA",
        "S_YES": "sí",
        "S_AFTER": "Después",
        "S_RETRY_REINSERT": "Reintentar: reinserta la batería.",
        "S_NO_DIAGNOSIS": "SIN DIAGNÓSTICO",
        "S_HW_WEAK": "Grupo débil / muerto",
        "S_HW_THERM": "Lectura temp anómala",
        "S_ACT_WEAK": "Mide grupo %d con multímetro",
        "S_ACT_THERM": "Medir en frío, luego revisar NTC",
        "S_SHOULD_HOLD": "DEBERÍA AGUANTAR",
        "S_BMS_MEMORISED": "El BMS memorizó un fallo",
        "S_PACK_HEALTHY": "Batería parece sana.",
        "S_UNLOCK_SHOULD_HOLD": "El desbloqueo debería aguantar.",
    },
}
