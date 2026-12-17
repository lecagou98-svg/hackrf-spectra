"""Mode discret de la surveillance automatique (Windows) : rien de visible sur le PC.

Trois actions, par ctypes (aucune dépendance) :

- capot rabattu sans mise en veille : la valeur « Fermeture du capot » du mode
  d'alimentation actif passe à « Ne rien faire » (secteur et batterie), avec
  ``PowerReadACValueIndex``/``PowerWriteACValueIndex``/``PowerWriteDCValueIndex`` puis
  ``PowerSetActiveScheme`` (sans lui, Windows n'applique pas le changement). L'ancienne
  valeur est notée et remise à la fin de la surveillance. Réglage documenté par Microsoft :
  « Lid switch close action », GUID 5ca83367-6e45-459f-a27b-476b1d01c936 (alias powercfg
  LIDACTION), sous-groupe « Boutons d'alimentation et capot » (SUB_BUTTONS) ;
  0 = ne rien faire, 1 = veille, 2 = veille prolongée, 3 = arrêt ;
- verrouillage de la session : ``LockWorkStation`` (comme Windows + L). Le mot de passe
  ou le code PIN du compte Windows est alors demandé pour revoir l'écran. Le logiciel
  continue de tourner, session verrouillée. Si le compte n'a NI mot de passe NI code PIN,
  le verrouillage ne protège rien : c'est à régler dans Windows, le logiciel ne peut pas
  le vérifier ;
- écran éteint : message ``WM_SYSCOMMAND / SC_MONITORPOWER`` (2 = éteint). Le premier
  mouvement de souris ou la première touche le rallume (sur l'écran de verrouillage).

Ce que AUCUN logiciel ne peut éteindre : voyants d'alimentation et de charge du PC,
LED 3V3, 1V8 et RF du HackRF, voyant de charge du Flipper Zero branché en USB. Il faut
les masquer (adhésif opaque) ou débrancher l'appareil. Voir docs/mode-discret.md.

Sous Linux et macOS, ces fonctions ne font rien et le disent.
"""

from __future__ import annotations

import ctypes
import sys
from typing import Optional

NOT_WINDOWS = "mode discret du PC disponible sous Windows seulement"

WM_SYSCOMMAND = 0x0112
SC_MONITORPOWER = 0xF170
MONITOR_OFF = 2
HWND_BROADCAST = 0xFFFF

# Sous-groupe « Boutons d'alimentation et capot » et réglage « Fermeture du capot ».
SUB_BUTTONS = "4f971e89-eebd-4455-a8de-9e59040e7347"
LID_ACTION = "5ca83367-6e45-459f-a27b-476b1d01c936"
LID_NOTHING = 0
LID_LABELS = {0: "ne rien faire", 1: "veille", 2: "veille prolongée", 3: "arrêt"}


def available() -> bool:
    return sys.platform == "win32"


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8)]


def guid_from_str(text: str) -> _GUID:
    """« xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx » → structure GUID Windows."""
    parts = text.strip("{}").split("-")
    if len(parts) != 5:
        raise ValueError(f"GUID invalide : {text}")
    tail = bytes.fromhex(parts[3] + parts[4])
    g = _GUID(int(parts[0], 16), int(parts[1], 16), int(parts[2], 16))
    for i, b in enumerate(tail):
        g.Data4[i] = b
    return g


def _powrprof():
    from ctypes import wintypes

    pp = ctypes.WinDLL("powrprof", use_last_error=True)  # type: ignore[attr-defined]
    gp = ctypes.POINTER(_GUID)
    pp.PowerGetActiveScheme.restype = wintypes.DWORD
    pp.PowerGetActiveScheme.argtypes = [wintypes.HANDLE, ctypes.POINTER(gp)]
    for name in ("PowerReadACValueIndex", "PowerReadDCValueIndex"):
        fn = getattr(pp, name)
        fn.restype = wintypes.DWORD
        fn.argtypes = [wintypes.HANDLE, gp, gp, gp, ctypes.POINTER(wintypes.DWORD)]
    for name in ("PowerWriteACValueIndex", "PowerWriteDCValueIndex"):
        fn = getattr(pp, name)
        fn.restype = wintypes.DWORD
        fn.argtypes = [wintypes.HANDLE, gp, gp, gp, wintypes.DWORD]
    pp.PowerSetActiveScheme.restype = wintypes.DWORD
    pp.PowerSetActiveScheme.argtypes = [wintypes.HANDLE, gp]
    return pp


class LidSetting:
    """Lit et écrit l'action « Fermeture du capot » du mode d'alimentation actif."""

    def __init__(self) -> None:
        self.saved: Optional[tuple[int, int]] = None   # (secteur, batterie) avant le mode discret

    def _scheme(self, pp):
        from ctypes import wintypes

        ptr = ctypes.POINTER(_GUID)()
        rc = pp.PowerGetActiveScheme(None, ctypes.byref(ptr))
        if rc != 0:
            raise OSError(f"PowerGetActiveScheme a échoué (erreur {rc})")
        scheme = _GUID.from_buffer_copy(ptr.contents)
        k32 = ctypes.WinDLL("kernel32")  # type: ignore[attr-defined]
        k32.LocalFree.argtypes = [wintypes.HLOCAL]
        k32.LocalFree(ptr)
        return scheme

    def read(self) -> tuple[int, int]:
        from ctypes import wintypes

        pp = _powrprof()
        scheme, sub, lid = self._scheme(pp), guid_from_str(SUB_BUTTONS), guid_from_str(LID_ACTION)
        values = []
        for fn in (pp.PowerReadACValueIndex, pp.PowerReadDCValueIndex):
            v = wintypes.DWORD()
            rc = fn(None, ctypes.byref(scheme), ctypes.byref(sub), ctypes.byref(lid), ctypes.byref(v))
            if rc != 0:
                raise OSError(f"lecture du réglage du capot impossible (erreur {rc})")
            values.append(int(v.value))
        return values[0], values[1]

    def write(self, ac: int, dc: int) -> None:
        pp = _powrprof()
        scheme, sub, lid = self._scheme(pp), guid_from_str(SUB_BUTTONS), guid_from_str(LID_ACTION)
        for fn, value in ((pp.PowerWriteACValueIndex, ac), (pp.PowerWriteDCValueIndex, dc)):
            rc = fn(None, ctypes.byref(scheme), ctypes.byref(sub), ctypes.byref(lid), value)
            if rc != 0:
                raise OSError(f"écriture du réglage du capot refusée (erreur {rc})")
        rc = pp.PowerSetActiveScheme(None, ctypes.byref(scheme))  # applique le changement
        if rc != 0:
            raise OSError(f"PowerSetActiveScheme a échoué (erreur {rc})")

    def keep_running_when_closed(self) -> str:
        """Capot rabattu = ne rien faire. Renvoie une erreur ou ""."""
        if not available():
            return NOT_WINDOWS
        try:
            current = self.read()
            if self.saved is None:
                self.saved = current
            if current != (LID_NOTHING, LID_NOTHING):
                self.write(LID_NOTHING, LID_NOTHING)
        except OSError as exc:
            return str(exc)
        return ""

    def restore(self) -> str:
        """Remet l'action du capot d'avant le mode discret. Renvoie une erreur ou ""."""
        if self.saved is None or not available():
            self.saved = None
            return ""
        ac, dc = self.saved
        try:
            self.write(ac, dc)
        except OSError as exc:
            return str(exc)
        self.saved = None
        return ""


def lock_session() -> str:
    """Verrouille la session Windows (mot de passe ou PIN pour revoir l'écran)."""
    if not available():
        return NOT_WINDOWS
    user32 = ctypes.WinDLL("user32", use_last_error=True)  # type: ignore[attr-defined]
    if not user32.LockWorkStation():
        return f"verrouillage refusé par Windows (erreur {ctypes.get_last_error()})"
    return ""  # asynchrone : la demande est partie, Windows verrouille dans l'instant


def screen_off() -> str:
    """Éteint l'écran (il se rallume au premier mouvement de souris ou appui de touche)."""
    if not available():
        return NOT_WINDOWS
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)  # type: ignore[attr-defined]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    # PostMessage et non SendMessage : une fenêtre bloquée ne doit pas figer le logiciel.
    if not user32.PostMessageW(HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER, MONITOR_OFF):
        return f"extinction de l'écran refusée (erreur {ctypes.get_last_error()})"
    return ""
