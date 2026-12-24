# Entrega visivel do SMC Quant Pro no Windows.
# Regra do Josevan, 2026-12-23 11:26 e 12:10: restart autorizado termina
# com a janela principal restaurada, visivel e EM PRIMEIRO PLANO com foco,
# auxiliares do Tk ocultas, provado. Nao minimizada atras da Tradovate
# nao e entrega. Este script e a rota de entrega: espera a janela
# principal nascer, oculta auxiliares do mesmo processo, traz so a
# principal para frente com AttachThreadInput contra a trava de foco do
# Windows e grava a prova em Downloads\smc-frente-final.txt.
import ctypes
import re
import time
from ctypes import wintypes

TITULO_PRINCIPAL = "SMC Quant Pro - Trader Institucional AI"
TITULOS_AUXILIARES = frozenset({
    "TtkMonitorWindow", "TclNotifier", "EmbeddedMenuWindow",
    "MenuWindow", "MSCTFIME UI", "Default IME",
})
PROVA = r"C:\Users\Josevan\Downloads\smc-frente-final.txt"
# 2026-12-24 06:34: mostrar rodou na tela de licenca, esperou 60s pela
# principal que ainda nao existia e desistiu. Josevan colocou a licenca
# minutos depois e a principal nasceu atras. Entrega pos licenca espera
# a principal nascer, trazendo a ativacao para frente enquanto espera.
ESPERA_PRINCIPAL_S = 900
_RE_ATIVACAO = re.compile(r"^SMC Quant Pro\s+.\s+Ativa")


def eh_principal(titulo):
    return (titulo or "").strip() == TITULO_PRINCIPAL


def eh_auxiliar(titulo):
    return (titulo or "").strip() in TITULOS_AUXILIARES


def eh_ativacao(titulo):
    return bool(_RE_ATIVACAO.match((titulo or "").strip()))


def deve_continuar_esperando(titulos, decorrido_s):
    """Principal ausente com ativacao presente: continua esperando ela
    nascer pos licenca, bem alem dos 60s que falharam em 24/12."""
    if any(eh_principal(t) for t in titulos):
        return False
    return decorrido_s < ESPERA_PRINCIPAL_S


def _titulo(u, h):
    buf = ctypes.create_unicode_buffer(512)
    u.GetWindowTextW(h, buf, 512)
    return buf.value


def _janelas(u):
    achadas = []
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(h, _l):
        dono = wintypes.DWORD(0)
        tid = u.GetWindowThreadProcessId(h, ctypes.byref(dono))
        achadas.append((h, _titulo(u, h), dono.value, tid,
                        bool(u.IsWindowVisible(h)), bool(u.IsIconic(h))))
        return True

    u.EnumWindows(EnumProc(cb), 0)
    return achadas


def trazer_para_frente(u, main, main_tid):
    kernel32 = ctypes.windll.kernel32
    SW_RESTORE = 9
    if u.IsIconic(main):
        u.ShowWindow(main, SW_RESTORE)
    else:
        u.ShowWindow(main, 5)  # SW_SHOW
    # Topmost por um instante e volta, para sair de tras de qualquer janela.
    u.SetWindowPos(main, ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0043)
    time.sleep(0.2)
    u.SetWindowPos(main, ctypes.c_void_p(-2), 0, 0, 0, 0, 0x0043)
    u.BringWindowToTop(main)
    if u.SetForegroundWindow(main) and u.GetForegroundWindow() == main:
        return True
    # Trava de foco: anexa a thread da janela em foco e a da principal
    # a esta thread, ai SetForegroundWindow/SetActiveWindow/SetFocus valem.
    fg = u.GetForegroundWindow()
    fg_tid = u.GetWindowThreadProcessId(fg, None) if fg else 0
    meu_tid = kernel32.GetCurrentThreadId()
    anexadas = []
    for tid in (fg_tid, main_tid):
        if tid and tid != meu_tid and u.AttachThreadInput(meu_tid, tid, True):
            anexadas.append(tid)
    try:
        u.BringWindowToTop(main)
        u.SetForegroundWindow(main)
        u.SetActiveWindow(main)
        u.SetFocus(main)
        time.sleep(0.3)
        ok = u.GetForegroundWindow() == main
    finally:
        for tid in anexadas:
            u.AttachThreadInput(meu_tid, tid, False)
    return ok


def main():
    u = ctypes.windll.user32
    inicio = time.time()
    principal = None
    ativacao_trazida = False
    while True:
        janelas = _janelas(u)
        for h, titulo, pid, tid, vis, _ico in janelas:
            if eh_principal(titulo):
                principal = (h, pid, tid)
                break
        if principal:
            break
        if not deve_continuar_esperando([t for _h, t, *_r in janelas],
                                         time.time() - inicio):
            break
        if not ativacao_trazida:
            for h, titulo, pid, tid, vis, _ico in janelas:
                if eh_ativacao(titulo):
                    trazer_para_frente(u, h, tid)
                    ativacao_trazida = True
                    break
        time.sleep(0.5)
    linhas = [time.strftime("%Y-%m-%d %H:%M:%S")]
    if not principal:
        linhas.append("main=None fgIsMain=False erro=janela principal nao nasceu na espera pos licenca")
        open(PROVA, "w", encoding="utf-8").write("\n".join(linhas))
        return 1
    main_h, main_pid, main_tid = principal
    # Oculta auxiliares do mesmo processo, nunca a principal.
    for h, titulo, pid, _tid, _vis, _ico in _janelas(u):
        if pid == main_pid and eh_auxiliar(titulo) and not eh_principal(titulo):
            u.ShowWindow(h, 0)  # SW_HIDE
    ok = False
    for _tentativa in range(10):
        ok = trazer_para_frente(u, main_h, main_tid)
        if ok:
            break
        time.sleep(0.5)
    if not ok:
        # Ultimo recurso visivel: pisca na barra de tarefas ate ele olhar.
        class FLASHWINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND),
                        ("dwFlags", wintypes.DWORD), ("uCount", wintypes.UINT),
                        ("dwTimeout", wintypes.DWORD)]
        fi = FLASHWINFO(ctypes.sizeof(FLASHWINFO), main_h, 0x00000003, 0, 0)
        u.FlashWindowEx(ctypes.byref(fi))
    time.sleep(0.5)
    fg = u.GetForegroundWindow()
    aux_visiveis = [t for _h, t, pid, _tid, vis, _ico in _janelas(u)
                    if pid == main_pid and eh_auxiliar(t) and vis]
    linhas.append(f"main={main_h} pid={main_pid}")
    linhas.append(
        f"fg={fg} title={_titulo(u, fg)} fgIsMain={fg == main_h} "
        f"mainVisible={bool(u.IsWindowVisible(main_h))} "
        f"mainIconic={bool(u.IsIconic(main_h))} "
        f"auxVisiveis={aux_visiveis}")
    open(PROVA, "w", encoding="utf-8").write("\n".join(linhas))
    return 0 if fg == main_h else 2


if __name__ == "__main__":
    raise SystemExit(main())
