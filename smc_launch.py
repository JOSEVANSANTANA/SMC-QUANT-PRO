"""Lancador do SMC Quant Pro no Windows (autostart com motor ligado).

Instrumentacao de queda corrigida em 23/12/2026: antes este lancador
armava faulthandler.dump_traceback_later(45, repeat=True), que despejava
a pilha de todas as threads a cada 45 segundos no mesmo arquivo, sem
carimbo de hora, sobrescrito a cada abertura. Na queda das 12:19:07 o
ultimo despejo ficou truncado no meio da escrita, as 12:19:06, e o
arquivo nao provava causa nenhuma. Dump periodico nao e diagnostico,
e ruido com risco proprio.

Agora: faulthandler habilitado so para falha fatal, arquivo datado por
abertura em logs\\crash-AAAAMMDD-HHMMSS-pid.log, com linha de inicio e
de saida. Se cair de novo, a pilha do instante fatal fica gravada com
hora, e o codigo de saida continua no resultado da tarefa.
"""
import datetime
import faulthandler
import os
import runpy
import sys
import traceback

BASE = r"C:\SMC_QUANT_PRO"
sys.path.insert(0, BASE)
os.chdir(BASE)

_pasta_logs = os.path.expandvars(r"%APPDATA%\SMC_Quant_Pro\logs")
os.makedirs(_pasta_logs, exist_ok=True)
_carimbo = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
_caminho_crash = os.path.join(
    _pasta_logs, "crash-%s-%d.log" % (_carimbo, os.getpid()))
_f = open(_caminho_crash, "a", encoding="utf-8")
_f.write("inicio %s pid=%d argv=%r\n" % (
    datetime.datetime.now().isoformat(timespec="seconds"),
    os.getpid(), sys.argv))
_f.flush()
faulthandler.enable(file=_f, all_threads=True)
os.environ["SMC_CRASH_LOG_ATIVO"] = _caminho_crash

try:
    sys.argv = [os.path.join(BASE, "main_app.py"), "--autostart-motor"]
    runpy.run_path(os.path.join(BASE, "main_app.py"), run_name="__main__")
except BaseException:
    traceback.print_exc(file=_f)
    _f.write("saida com excecao %s\n" % datetime.datetime.now().isoformat(
        timespec="seconds"))
    _f.flush()
    raise
else:
    _f.write("saida normal %s\n" % datetime.datetime.now().isoformat(
        timespec="seconds"))
    _f.flush()
