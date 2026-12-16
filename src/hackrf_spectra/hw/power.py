"""Gestion d'énergie du PC pendant la surveillance automatique (Windows).

Trois appels de l'API Windows, par ctypes (aucune dépendance) :

- ``SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)`` : empêche la mise en
  veille automatique tant que le logiciel en a besoin (l'écran, lui, peut s'éteindre) ;
- ``CreateWaitableTimerW`` + ``SetWaitableTimer(..., fResume=TRUE)`` : minuterie qui sort
  le PC de veille à une heure donnée. L'heure est ABSOLUE (FILETIME UTC) : depuis
  Windows 8, une heure relative ne décompte pas le temps passé en veille ;
- ``SetSuspendState(FALSE, FALSE, FALSE)`` (powrprof.dll) : mise en veille, avec les
  événements de réveil autorisés (dernier argument à FALSE).

Limites (documentation Microsoft) : le réveil n'a lieu que si « Autoriser les minuteurs
de réveil » est activé dans les options d'alimentation ; sur les PC en « veille moderne »
(Modern Standby, S0), ce réglage est souvent absent et le réveil n'est pas garanti.
Après un réveil automatique, Windows se rendort au bout d'environ 2 minutes si aucune
application ne demande à rester éveillée : le logiciel le demande avant chaque balayage.

Sous Linux et macOS, ces fonctions ne font rien et le disent (le PC doit rester allumé).
"""

from __future__ import annotations

import ctypes
import sys
from typing import Optional

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ERROR_NOT_SUPPORTED = 50
# Écart entre l'origine FILETIME (1601-01-01 UTC) et l'origine Unix, en pas de 100 ns.
FILETIME_UNIX_EPOCH = 116_444_736_000_000_000

NOT_WINDOWS = "veille programmée disponible sous Windows seulement : laissez le PC allumé"


def available() -> bool:
    return sys.platform == "win32"


def filetime_from_unix(ts: float) -> int:
    """Heure Unix (secondes) → FILETIME UTC (pas de 100 ns depuis 1601)."""
    return int(round(ts * 10_000_000)) + FILETIME_UNIX_EPOCH


def _kernel32():
    return ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]


def keep_awake(on: bool) -> str:
    """Empêche (``on``) ou de nouveau permet la mise en veille automatique. Renvoie une erreur ou ""."""
    if not available():
        return "" if not on else NOT_WINDOWS
    k32 = _kernel32()
    k32.SetThreadExecutionState.restype = ctypes.c_uint32
    k32.SetThreadExecutionState.argtypes = [ctypes.c_uint32]
    flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)
    if k32.SetThreadExecutionState(flags) == 0:
        return "SetThreadExecutionState a échoué"
    return ""


class WakeTimer:
    """Minuterie de réveil Windows (une seule à la fois)."""

    def __init__(self) -> None:
        self._handle: Optional[int] = None
        self.armed_for: Optional[float] = None

    def arm(self, ts: float) -> str:
        """Programme le réveil du PC à l'heure ``ts`` (secondes Unix). Renvoie une erreur ou ""."""
        if not available():
            return NOT_WINDOWS
        from ctypes import wintypes

        k32 = _kernel32()
        k32.CreateWaitableTimerW.restype = wintypes.HANDLE
        k32.CreateWaitableTimerW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        k32.SetWaitableTimer.restype = wintypes.BOOL
        k32.SetWaitableTimer.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_longlong), ctypes.c_long,
                                         ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL]
        if self._handle is None:
            h = k32.CreateWaitableTimerW(None, True, None)
            if not h:
                return f"CreateWaitableTimer a échoué (erreur {ctypes.get_last_error()})"
            self._handle = h
        due = ctypes.c_longlong(filetime_from_unix(ts))  # positif = heure absolue UTC
        ctypes.set_last_error(0)
        if not k32.SetWaitableTimer(self._handle, ctypes.byref(due), 0, None, None, True):
            return f"SetWaitableTimer a échoué (erreur {ctypes.get_last_error()})"
        if ctypes.get_last_error() == ERROR_NOT_SUPPORTED:
            self.armed_for = None
            return "ce PC ne sait pas se réveiller par minuterie (ERROR_NOT_SUPPORTED)"
        self.armed_for = ts
        return ""

    def cancel(self) -> None:
        self.armed_for = None
        if self._handle is None or not available():
            return
        k32 = _kernel32()
        k32.CancelWaitableTimer(self._handle)

    def close(self) -> None:
        self.cancel()
        if self._handle is not None and available():
            _kernel32().CloseHandle(self._handle)
        self._handle = None


def suspend() -> str:
    """Met le PC en veille (pas en veille prolongée), réveils autorisés. Renvoie une erreur ou ""."""
    if not available():
        return NOT_WINDOWS
    powrprof = ctypes.WinDLL("powrprof", use_last_error=True)  # type: ignore[attr-defined]
    powrprof.SetSuspendState.restype = ctypes.c_ubyte
    powrprof.SetSuspendState.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_ubyte]
    if not powrprof.SetSuspendState(0, 0, 0):
        return f"mise en veille refusée par Windows (erreur {ctypes.get_last_error()})"
    return ""
