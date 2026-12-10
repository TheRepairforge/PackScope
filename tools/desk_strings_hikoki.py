"""Desk strings for the HiKOKI MultiVolt gamme (keys prefixed HK_*).

Hand-authored, like the DESK_* keys — not derived from any firmware table (the BSL firmware
has its own ASCII-only STRTAB whose key names collide with PocketOBI's). Merged into the
catalogs by gen_locales.py through desk_strings.py.

Each entry: HK_KEY -> (en, fr, de, es).
"""

_S = {
    # pages
    "HK_PAGE_SUMMARY": ("Summary", "Résumé", "Übersicht", "Resumen"),
    "HK_PAGE_FAULTS": ("Faults", "Défauts", "Fehler", "Fallos"),
    "HK_PAGE_USAGE": ("Usage", "Usage", "Nutzung", "Uso"),
    "HK_PAGE_IDENTITY": ("Identity", "Identité", "Kennung", "Identidad"),
    "HK_CHECK": ("CHECK", "À VÉRIFIER", "PRÜFEN", "REVISAR"),
    # banks / cells
    "HK_BANK_L": ("Bank L", "Banc L", "Bank L", "Banco L"),
    "HK_BANK_H": ("Bank H", "Banc H", "Bank H", "Banco H"),
    "HK_TOTAL_ONLY": ("total only", "total seul", "nur Summe", "solo total"),
    "HK_DEAD": ("DEAD", "MORTE", "TOT", "MUERTA"),
    "HK_SUM_OK": ("sum OK", "somme OK", "Summe OK", "suma OK"),
    "HK_SUM_BAD": ("sum MISMATCH", "somme FAUSSE", "Summe FALSCH", "suma MAL"),
    "HK_SINGLE": ("18V · single bank", "18V · banc unique", "18V · Einzelbank", "18V · banco único"),
    "HK_DUAL": ("36V · dual bank", "36V · double banc", "36V · Doppelbank", "36V · doble banco"),
    "HK_NOMINAL": ("%dS Li-ion per bank", "%dS Li-ion par banc", "%dS Li-Ion pro Bank", "%dS Li-ion por banco"),
    # summary metrics
    "HK_CHARGES": ("Charges", "Charges", "Ladungen", "Cargas"),
    "HK_TEMP": ("Temperature", "Température", "Temperatur", "Temperatura"),
    "HK_CURRENT": ("Current (raw)", "Courant (brut)", "Strom (roh)", "Corriente (bruta)"),
    "HK_FIRST_TRIP": ("First trip", "1er déclenchement", "Erste Auslösung", "Primer disparo"),
    "HK_LOCKOUT": ("Lockout flag", "Drapeau de verrou", "Sperrflag", "Indicador de bloqueo"),
    "HK_LOCKOUT_SET": ("SET", "ACTIF", "GESETZT", "ACTIVO"),
    "HK_LOCKOUT_CLEAR": ("clear", "aucun", "frei", "libre"),
    "HK_FUSE": ("Fuse", "Fusible", "Sicherung", "Fusible"),
    "HK_FUSE_OK": ("OK", "OK", "OK", "OK"),
    "HK_FUSE_BLOWN": ("FLAG SET", "DRAPEAU", "FLAG GESETZT", "INDICADOR"),
    "HK_ERR_CODES": ("Logged codes", "Codes enregistrés", "Gespeicherte Codes", "Códigos guardados"),
    # verdict reasons
    "HK_NO_FAULT": ("No fault detected", "Aucun défaut", "Kein Fehler", "Sin fallos"),
    "HK_FAULT_FUSE": ("Fuse flag set", "Drapeau fusible", "Sicherungs-Flag", "Indicador fusible"),
    "HK_FAULT_OVERCHG": ("Over-charge (critical)", "Surcharge (critique)", "Überladung (kritisch)", "Sobrecarga (crítica)"),
    "HK_FAULT_DEAD": ("Dead cell", "Cellule morte", "Tote Zelle", "Celda muerta"),
    "HK_FAULT_IMB": ("Cell imbalance", "Déséquilibre", "Zell-Ungleichgewicht", "Desequilibrio"),
    "HK_FAULT_SHORT": ("Internal short", "Court-circuit interne", "Interner Kurzschluss", "Cortocircuito interno"),
    "HK_FAULT_SENSOR": ("Temp sensor fault", "Défaut sonde temp.", "Temp-Sensor defekt", "Fallo de sonda de temp."),
    "HK_FAULT_CODE": ("Fault code logged", "Code défaut enregistré", "Fehlercode gespeichert", "Código de fallo guardado"),
    "HK_FAULT_RELOCK": ("Re-locked after reset", "Re-verrouillé après reset", "Nach Reset erneut gesperrt", "Re-bloqueo tras reset"),
    "HK_FAULT_LOCK": ("Locked (hard)", "Verrou dur", "Gesperrt (hart)", "Bloqueo duro"),
    "HK_REPAIR_LOCK": ("Possible false lockout", "Faux verrou possible", "Mögliche Fehlsperre", "Posible bloqueo falso"),
    "HK_REPAIR_OD": ("Over-discharge, recoverable", "Sur-décharge récupérable", "Tiefentladung, rettbar", "Sobredescarga recuperable"),
    "HK_SUSPECT_TEMP": ("Temperature event, re-check cold", "Événement thermique, revérifier à froid", "Temperaturereignis, kalt prüfen", "Evento térmico, revisar en frío"),
    "HK_SUSPECT_CURRENT": ("Over-current event logged", "Sur-courant enregistré", "Überstrom gespeichert", "Sobrecorriente registrada"),
    "HK_SUSPECT_UNBAL": ("Unbalance logged", "Déséquilibre enregistré", "Ungleichgewicht gespeichert", "Desequilibrio registrado"),
    "HK_SUSPECT_CHECK": ("Check the error log", "Consulter le journal", "Fehlerlog prüfen", "Revisar el registro"),
    "HK_SUSPECT_LOCK": ("Unknown lock flag", "Verrou inconnu", "Unbekannte Sperre", "Bloqueo desconocido"),
    # lock-bit classes (SUSPECT reason and the Faults rows), pack lock / maker mask lines, SOC.
    # The lock-reason, pack-lock, maker and charge-estimate strings (wording of the BSL firmware).
    "HK_LC_OVERVOLT": ("Over-voltage latch", "Verrou surtension", "Sperre Überspannung", "Bloqueo sobretensión"),
    "HK_LC_CELL": ("Cell fault latch", "Verrou défaut cellule", "Sperre Zellfehler", "Bloqueo fallo celda"),
    "HK_LC_IMBALANCE": ("Imbalance latch", "Verrou déséquilibre", "Sperre Ungleichgewicht", "Bloqueo desequilibrio"),
    "HK_LC_OVERDISCH": ("Over-discharge latch", "Verrou sur-décharge", "Sperre Tiefentladung", "Bloqueo sobredescarga"),
    "HK_LC_CHARGE": ("Charge latch", "Verrou de charge", "Sperre Laden", "Bloqueo de carga"),
    "HK_LC_CURRENT": ("Over-current latch", "Verrou surintensité", "Sperre Überstrom", "Bloqueo sobrecorriente"),
    "HK_LC_THERMAL": ("Temperature latch", "Verrou température", "Sperre Temperatur", "Bloqueo temperatura"),
    "HK_FLT_MAKER": ("Maker check: broken", "Contrôle fabricant : défaut", "Herstellerprüfung: defekt", "Control del fabricante: avería"),
    "HK_FLT_PACKLOCK": ("Pack lock active", "Verrou du pack actif", "Pack-Sperre aktiv", "Bloqueo del pack activo"),
    "HK_CTX_CLEARABLE": ("bench-cleared", "effacé au banc", "am Prüfstand gelöscht", "borrado en banco"),
    "HK_SOC_EST": ("Charge (est.)", "Charge (est.)", "Ladung ca.", "Carga (est.)"),
    "HK_LOCK_BYTES": ("Lock bytes", "Octets de verrou", "Sperr-Bytes", "Bytes de bloqueo"),
    # actions
    "HK_ACT_USE": ("Ready to use", "Prête à l'emploi", "Einsatzbereit", "Lista para usar"),
    "HK_ACT_UNLOCK": ("Try the reset (unlock)", "Tenter le reset (déblocage)", "Reset versuchen (entsperren)", "Probar el reset (desbloqueo)"),
    "HK_ACT_RECHARGE": ("Recharge the pack", "Recharger le pack", "Akku aufladen", "Recargar la batería"),
    "HK_ACT_INVESTIGATE": ("Re-read / check the log", "Relire / consulter le journal", "Neu lesen / Log prüfen", "Releer / revisar el registro"),
    "HK_ACT_REPAIR_SENSOR": ("Repair the temp sensor", "Réparer la sonde de température", "Temperatursensor reparieren", "Reparar la sonda de temperatura"),
    "HK_ACT_REPLACE_CELL": ("Replace the cell group", "Remplacer le groupe de cellules", "Zellgruppe ersetzen", "Cambiar el grupo de celdas"),
    "HK_ACT_REBALANCE": ("Slow-charge, then re-check", "Charge lente puis revérifier", "Langsam laden, dann prüfen", "Carga lenta y revisar"),
    "HK_ACT_CHECK_FUSE": ("Re-read; if set, open", "Relire; si actif, ouvrir", "Neu lesen; bleibt es, öffnen", "Releer; si sigue, abrir"),
    "HK_ACT_MEASURE_H": ("Measure bank H cells", "Mesurer cellules banc H", "Zellen Bank H messen", "Medir celdas banco H"),  # #91, BSL wording
    "HK_ACT_SCRAP": ("Likely unrecoverable", "Probablement irrécupérable", "Wahrscheinlich nicht rettbar", "Probablemente irrecuperable"),
    # reset advice (the reset itself is device-side only)
    "HK_RESET_LIKELY": ("Reset: should clear", "Reset : devrait effacer", "Reset: sollte löschen", "Reset: debería borrar"),
    "HK_RESET_NA": ("Reset: no lockout to clear", "Reset : aucun verrou à effacer", "Reset: keine Sperre", "Reset: sin bloqueo"),
    "HK_RESET_FUTILE": ("Reset won't clear this", "Le reset n'effacera pas ça", "Reset hilft hier nicht", "El reset no lo borrará"),
    "HK_RESET_POSSIBLE": ("Reset: may clear, may re-lock", "Reset : peut effacer, peut re-verrouiller", "Reset: kann löschen, kann neu sperren", "Reset: puede borrar, puede rebloquear"),
    "HK_RESET_ON_DEVICE": (
        "The reset runs on the PocketOBI-BSL. From the PC it works only if that device has it enabled (see the button below).",
        "Le reset s'exécute sur le PocketOBI-BSL. Depuis le PC, il ne marche que si l'appareil l'a activé (voir le bouton ci-dessous).",
        "Der Reset läuft am PocketOBI-BSL. Vom PC aus nur, wenn das Gerät ihn aktiviert hat (siehe Schaltfläche unten).",
        "El reset se ejecuta en el PocketOBI-BSL. Desde el PC solo funciona si ese dispositivo lo tiene activado (ver el botón de abajo)."),
"HK_FUTILE_WARN": (
        "Over-charge / over-voltage is not cleared by the lockout reset.",
        "Une surcharge / surtension n'est pas effacée par le reset de verrou.",
        "Überladung / Überspannung wird vom Sperr-Reset nicht gelöscht.",
        "Una sobrecarga / sobretensión no se borra con el reset de bloqueo."),
    # findings
    "HK_FIND_DEAD": ("Dead cell", "Cellule morte", "Tote Zelle", "Celda muerta"),
    "HK_FIND_DEAD_OBS": ("Cell %d of bank L reads %.2f V.", "La cellule %d du banc L lit %.2f V.", "Zelle %d von Bank L misst %.2f V.", "La celda %d del banco L marca %.2f V."),
    "HK_FIND_SPREAD": ("Cell imbalance", "Déséquilibre des cellules", "Zell-Ungleichgewicht", "Desequilibrio de celdas"),
    "HK_FIND_SPREAD_OBS": ("Spread %.2f V within bank L.", "Écart de %.2f V dans le banc L.", "Spanne %.2f V in Bank L.", "Rango de %.2f V en el banco L."),
    "HK_FIND_B2B": ("Bank-to-bank imbalance", "Déséquilibre entre bancs", "Bank-zu-Bank-Ungleichgewicht", "Desequilibrio entre bancos"),
    "HK_FIND_B2B_OBS": ("Per-cell average: bank L %.2f V, bank H %.2f V.", "Moyenne par cellule : banc L %.2f V, banc H %.2f V.", "Mittel pro Zelle: Bank L %.2f V, Bank H %.2f V.", "Media por celda: banco L %.2f V, banco H %.2f V."),
    "HK_FIND_FUSE": ("Fuse flag set", "Drapeau fusible", "Sicherungs-Flag", "Indicador fusible"),
    "HK_FIND_LOCK": ("Lockout flag set", "Drapeau de verrou actif", "Sperrflag gesetzt", "Indicador de bloqueo activo"),
    "HK_FIND_LOCK_OBS": ("The pack reports its lockout flag (0x%02X).", "Le pack signale son drapeau de verrou (0x%02X).", "Der Akku meldet sein Sperrflag (0x%02X).", "La batería indica su indicador de bloqueo (0x%02X)."),
    "HK_SEV_CRITICAL": ("Critical", "Critique", "Kritisch", "Crítico"),
    "HK_SEV_WARNING": ("Warning", "Alerte", "Warnung", "Aviso"),
    "HK_FIND_CODES": ("Error log", "Journal d'erreurs", "Fehlerlog", "Registro de errores"),
    "HK_FIND_NONE": ("No error codes logged.", "Aucun code d'erreur enregistré.", "Keine Fehlercodes gespeichert.", "Sin códigos de error."),
    "HK_FIND_HISTORY": ("Lifetime error counters are non-zero (see Identity).", "Les compteurs d'erreurs à vie sont non nuls (voir Identité).", "Lebenszeit-Fehlerzähler ungleich null (siehe Kennung).", "Los contadores de errores de por vida no son cero (ver Identidad)."),
    "HK_CODE_LINE": ("code %d · %s", "code %d · %s", "Code %d · %s", "código %d · %s"),
    # usage / identity
    "HK_COL_NUM": ("#", "#", "#", "#"),
    "HK_COL_CATEGORY": ("Category", "Catégorie", "Kategorie", "Categoría"),
    "HK_COL_ID": ("ID", "ID", "ID", "ID"),
    "HK_COL_USES": ("Uses", "Utilisations", "Nutzungen", "Usos"),
    "HK_NO_USAGE": ("No tool usage recorded.", "Aucun usage d'outil enregistré.", "Keine Werkzeugnutzung gespeichert.", "Sin uso de herramientas registrado."),
    "HK_TOOLS": ("Tools used", "Outils utilisés", "Verwendete Werkzeuge", "Herramientas usadas"),
    "HK_WORKTIME": ("Time on tools", "Temps sur outils", "Zeit an Werkzeugen", "Tiempo en herramientas"),
    "HK_WAKE_TIME": ("Wake time", "Temps d'éveil", "Weckzeit", "Tiempo despierto"),
    "HK_WORK_36V": ("Work 36V", "Travail 36V", "Arbeit 36V", "Trabajo 36V"),
    "HK_WORK_18_BL": ("Work 18V brushless", "Travail 18V brushless", "Arbeit 18V bürstenlos", "Trabajo 18V sin escobillas"),
    "HK_WORK_18_BRUSH": ("Work 18V brushed", "Travail 18V à balais", "Arbeit 18V Bürste", "Trabajo 18V con escobillas"),
    "HK_SERIAL": ("Serial", "N° de série", "Seriennr.", "N.º de serie"),
    "HK_MODEL_ID": ("Model id", "Id modèle", "Modell-ID", "Id de modelo"),
    "HK_PRODUCED": ("Produced", "Fabriqué", "Hergestellt", "Fabricado"),
    "HK_LED_CODE": ("Pack LED code", "Code LED du pack", "LED-Code des Akkus", "Código LED"),
    "HK_HISTORY": ("Lifetime counters", "Compteurs à vie", "Lebenszeit-Zähler", "Contadores de por vida"),
    "HK_H_OVERCHARGE": ("Over-charge", "Surcharge", "Überladung", "Sobrecarga"),
    "HK_H_OVERDISCHARGE": ("Over-discharge", "Sur-décharge", "Tiefentladung", "Sobredescarga"),
    "HK_H_OVERCURRENT": ("Over-current", "Sur-courant", "Überstrom", "Sobrecorriente"),
    "HK_H_HIGHTEMP": ("High temperature", "Température haute", "Hohe Temperatur", "Temperatura alta"),
    "HK_H_UNBALANCE": ("Unbalance", "Déséquilibre", "Ungleichgewicht", "Desequilibrio"),
    "HK_H_DETECT": ("Detect errors", "Erreurs de détection", "Erkennungsfehler", "Errores de detección"),
    # lockout reset from the PC (bridge opcode 0x11; the device keeps it disabled by default)
    "HK_RST_BUTTON": ("Reset lockout", "Réinitialiser le verrou", "Sperre zurücksetzen", "Reiniciar bloqueo"),
    "HK_RST_HINT_READY": (
        "The device is ready to reset the lockout.",
        "L'appareil est prêt à réinitialiser le verrou.",
        "Das Gerät ist bereit, die Sperre zurückzusetzen.",
        "El dispositivo está listo para reiniciar el bloqueo."),
    "HK_RST_HINT_DISABLED": (
        "Reset is disabled on this PocketOBI-BSL (firmware option). Reset on the device itself.",
        "Le reset est désactivé sur ce PocketOBI-BSL (option du firmware). Le faire sur l'appareil.",
        "Der Reset ist an diesem PocketOBI-BSL deaktiviert (Firmware-Option). Am Gerät selbst ausführen.",
        "El reset está desactivado en este PocketOBI-BSL (opción del firmware). Hacerlo en el propio dispositivo."),
    "HK_RST_HINT_UNSUPPORTED": (
        "This PocketOBI-BSL firmware cannot reset from the PC (update it).",
        "Ce firmware PocketOBI-BSL ne sait pas réinitialiser depuis le PC (à mettre à jour).",
        "Diese PocketOBI-BSL-Firmware kann nicht vom PC zurücksetzen (aktualisieren).",
        "Este firmware del PocketOBI-BSL no puede reiniciar desde el PC (actualizar)."),
    "HK_RST_HINT_NOLINK": (
        "Could not ask the device whether it can reset.",
        "Impossible de demander à l'appareil s'il peut réinitialiser.",
        "Das Gerät konnte nicht gefragt werden, ob es zurücksetzen kann.",
        "No se pudo preguntar al dispositivo si puede reiniciar."),
    "HK_RST_CONFIRM_TITLE": ("Reset lockout?", "Réinitialiser le verrou ?", "Sperre zurücksetzen?", "¿Reiniciar el bloqueo?"),
    "HK_RST_CONFIRM": (
        "The PocketOBI-BSL will write the reset sequence to the pack (up to 4 attempts, up to a minute). Keep everything connected until it finishes. Continue?",
        "Le PocketOBI-BSL va écrire la séquence de reset dans le pack (jusqu'à 4 essais, jusqu'à une minute). Ne rien débrancher avant la fin. Continuer ?",
        "Das PocketOBI-BSL schreibt die Reset-Sequenz in den Akku (bis zu 4 Versuche, bis zu einer Minute). Bis zum Ende nichts trennen. Fortfahren?",
        "El PocketOBI-BSL escribirá la secuencia de reset en la batería (hasta 4 intentos, hasta un minuto). No desconectar nada hasta terminar. ¿Continuar?"),
    "HK_RST_RUNNING": (
        "Resetting… this can take up to a minute, do not unplug.",
        "Reset en cours… jusqu'à une minute, ne rien débrancher.",
        "Reset läuft… das kann bis zu einer Minute dauern, nichts trennen.",
        "Reiniciando… puede tardar hasta un minuto, no desconectar."),
    "HK_RST_CLEARED": (
        "Lockout cleared (flag 0x%02X → 0x%02X). Re-reading the pack…",
        "Verrou effacé (drapeau 0x%02X → 0x%02X). Relecture du pack…",
        "Sperre gelöscht (Flag 0x%02X → 0x%02X). Akku wird neu gelesen…",
        "Bloqueo borrado (indicador 0x%02X → 0x%02X). Releyendo la batería…"),
    "HK_RST_RELOCKS_H": ("Re-locks: a bank H cell may be low", "Reverrouille: cellule banc H basse?", "Sperrt erneut: Zelle Bank H zu tief?", "Se rebloquea: ¿celda banco H baja?"),  # #91, BSL wording
    "HK_RST_SURVIVED": (
        "The lockout flag was still set after 4 attempts: likely a real fault, not a false lockout.",
        "Le drapeau de verrou est toujours là après 4 essais : probablement un vrai défaut, pas un faux verrou.",
        "Das Sperrflag war nach 4 Versuchen noch gesetzt: wahrscheinlich ein echter Defekt, keine Fehlsperre.",
        "El indicador de bloqueo seguía activo tras 4 intentos: probablemente una avería real, no un bloqueo falso."),
    "HK_RST_NOTHING": (
        "No lockout flag was set: nothing was written.",
        "Aucun drapeau de verrou : rien n'a été écrit.",
        "Kein Sperrflag gesetzt: nichts wurde geschrieben.",
        "Ningún indicador de bloqueo: no se escribió nada."),
    "HK_RST_NO_PACK": (
        "The pack did not answer: nothing was written. Check the connection and wake the pack.",
        "Le pack n'a pas répondu : rien n'a été écrit. Vérifier la connexion et réveiller le pack.",
        "Der Akku antwortete nicht: nichts wurde geschrieben. Verbindung prüfen und Akku wecken.",
        "La batería no respondió: no se escribió nada. Revisar la conexión y despertar la batería."),
    "HK_RST_DISABLED_NOW": (
        "The device refused: the reset is disabled in its firmware.",
        "L'appareil a refusé : le reset est désactivé dans son firmware.",
        "Das Gerät lehnte ab: Der Reset ist in seiner Firmware deaktiviert.",
        "El dispositivo lo rechazó: el reset está desactivado en su firmware."),
    "HK_RST_BAD": (
        "The device did not accept the request (status %d). Nothing was changed.",
        "L'appareil n'a pas accepté la demande (statut %d). Rien n'a été modifié.",
        "Das Gerät akzeptierte die Anfrage nicht (Status %d). Nichts wurde geändert.",
        "El dispositivo no aceptó la solicitud (estado %d). No se cambió nada."),
    # PROVISIONAL (2026-11-12): HK_RST_REFUSED and HK_RST_MUTE_AFTER in DE and ES are machine-assisted,
    # not reviewed by a native speaker.
    "HK_RST_REFUSED": (
        "The device refused the reset and wrote nothing: one just ran (wait a minute and retry), this pack already resisted a full run (refused until the device restarts), or the device's own fresh reading of the pack does not call for a reset (a hardware fault, or no lockout to clear: re-read it). Nothing was changed.",
        "L'appareil a refusé le reset et n'a rien écrit : un reset vient d'être fait (attendre une minute et réessayer), ce pack a déjà résisté à un passage complet (refusé jusqu'au redémarrage de l'appareil), ou la relecture du pack par l'appareil ne justifie pas de reset (défaut matériel, ou aucun verrou à effacer : le relire). Rien n'a été modifié.",
        "Das Gerät lehnte den Reset ab und schrieb nichts: Gerade lief einer (eine Minute warten und erneut versuchen), dieser Akku widerstand bereits einem vollen Durchlauf (abgelehnt bis zum Neustart des Geräts), oder die frische Messung des Geräts rechtfertigt keinen Reset (Hardwarefehler oder keine Sperre zu löschen: neu lesen). Nichts wurde geändert.",
        "El dispositivo rechazó el reset y no escribió nada: acaba de hacerse uno (esperar un minuto y reintentar), esta batería ya resistió una pasada completa (rechazado hasta reiniciar el dispositivo), o la nueva lectura del dispositivo no justifica un reset (fallo de hardware o ningún bloqueo que borrar: releerla). No se cambió nada."),
    "HK_RST_MUTE_AFTER": (
        " The outcome is unknown: the pack went silent after the reset, or another pack answered; re-read it to see where it stands.",
        " Résultat inconnu : le pack s'est tu après le reset, ou un autre pack a répondu ; le relire pour voir son état.",
        " Ergebnis unbekannt: Der Akku verstummte nach dem Reset, oder ein anderer Akku antwortete; neu lesen, um den Zustand zu sehen.",
        " Resultado desconocido: la batería enmudeció tras el reset, u otra batería respondió; releerla para ver su estado."),
}

HIKOKI = {k: {"en": v[0], "fr": v[1], "de": v[2], "es": v[3]} for k, v in _S.items()}
