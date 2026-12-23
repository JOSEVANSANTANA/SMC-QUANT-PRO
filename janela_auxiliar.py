# Janelas auxiliares internas do Tk no Windows.
# TtkMonitorWindow, TclNotifier, EmbeddedMenuWindow e MenuWindow sao
# janelas internas do Tk, nao sao telas do SMC. Elas nascem ocultas e
# tem que continuar ocultas: quem traz o app para frente mira so a
# janela principal pelo titulo, nunca todas as janelas do processo.
# Incidente 2026-12-23 11:29: um ShowWindow em todas as janelas do
# processo expos a TtkMonitorWindow branca na frente do app.

TITULO_PRINCIPAL = "SMC Quant Pro - Trader Institucional AI"

TITULOS_AUXILIARES = frozenset({
    "TtkMonitorWindow",
    "TclNotifier",
    "EmbeddedMenuWindow",
    "MenuWindow",
    "MSCTFIME UI",
    "Default IME",
})


def eh_principal(titulo):
    return (titulo or "").strip() == TITULO_PRINCIPAL


def eh_auxiliar(titulo):
    return (titulo or "").strip() in TITULOS_AUXILIARES


def ocultar_auxiliares_do_processo(pid=None):
    """Oculta as janelas auxiliares do Tk do proprio processo (Windows).

    Nunca toca na janela principal nem em janela de outro processo.
    Retorna a lista de titulos ocultados. Fora do Windows, retorna [].
    """
    import os
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes
    if pid is None:
        pid = os.getpid()
    user32 = ctypes.windll.user32
    ocultadas = []
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lparam):
        dono = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(dono))
        if dono.value != pid:
            return True
        buf = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, buf, 512)
        titulo = buf.value
        if eh_auxiliar(titulo) and not eh_principal(titulo):
            user32.ShowWindow(hwnd, 0)  # SW_HIDE
            ocultadas.append(titulo)
        return True

    user32.EnumWindows(EnumProc(_cb), 0)
    return ocultadas
