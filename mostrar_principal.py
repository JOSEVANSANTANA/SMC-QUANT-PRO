
import ctypes, time
from ctypes import wintypes
u=ctypes.windll.user32
main=None
EnumProc=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
def cb(h,l):
    global main
    buf=ctypes.create_unicode_buffer(512); u.GetWindowTextW(h,buf,512)
    if buf.value=="SMC Quant Pro - Trader Institucional AI": main=h
    return True
u.EnumWindows(EnumProc(cb),0)
lines=[time.strftime("%Y-%m-%d %H:%M:%S"), f"main={main}"]
if main:
    u.ShowWindow(main,9)
    u.SetWindowPos(main,ctypes.c_void_p(-1),0,0,0,0,0x0043)
    time.sleep(0.3)
    u.SetWindowPos(main,ctypes.c_void_p(-2),0,0,0,0,0x0043)
    lines.append(f"setfg={bool(u.SetForegroundWindow(main))}")
time.sleep(0.7)
fg=u.GetForegroundWindow(); buf=ctypes.create_unicode_buffer(512); u.GetWindowTextW(fg,buf,512)
lines.append(f"fg={fg} title={buf.value} fgIsMain={fg==main} mainVisible={bool(u.IsWindowVisible(main))} mainIconic={bool(u.IsIconic(main))}")
open(r"C:\Users\Josevan\Downloads\smc-frente-final.txt","w",encoding="utf-8").write("\n".join(lines))
