# -*- coding: utf-8 -*-
"""
CAMADA DE PLATAFORMA — o único lugar do SMC Quant Pro que sabe em qual
sistema operacional ele está rodando.

POR QUE ESTE ARQUIVO EXISTE
---------------------------
Até a v2.13 o `main_app.py` chamava a API do Windows direto no meio da lógica
de trading: `win32gui.EnumWindows` para listar janelas, `PrintWindow` para
capturar o gráfico, `win32crypt` (DPAPI) para guardar a chave da Gemini,
`winsound` para o bipe do alerta. Isso amarrava o programa inteiro ao Windows —
não dava para rodar no Mac sem reescrever o miolo.

Agora existe UMA fronteira. O `main_app.py` pede "capture a janela do gráfico"
e é ESTE arquivo que sabe se isso significa `PrintWindow` (Windows) ou
`screencapture -l` (macOS). A lógica de SMC, o motor, o plano de trading e a
TIGER não mudam uma linha entre os dois sistemas.

REGRA DA CASA QUE VALE AQUI TAMBÉM
-----------------------------------
Nada aqui pode INVENTAR resultado. Se a captura falhar no Mac, a função devolve
None e quem chamou avisa o trader — jamais devolve uma imagem antiga, uma tela
preta ou um "deu certo" sem ter dado. Ausência de dado legível nunca é conclusão.

O QUE MUDA DE VERDADE ENTRE OS DOIS SISTEMAS
--------------------------------------------
    Recurso                  Windows                 macOS
    -----------------------  ----------------------  -------------------------
    Guardar a chave da API   DPAPI (win32crypt)      Chaveiro (security CLI)
    Listar janelas abertas   win32gui.EnumWindows    Quartz CGWindowList
    Capturar janela de fundo PrintWindow             screencapture -l <id>
    Recortar região da tela  ImageGrab(bbox)         screencapture -R
    Bipe do alerta           winsound.MessageBeep    afplay (som do sistema)
    Abrir a pasta de dados   os.startfile            open
    Pasta de dados           %APPDATA%               ~/Library/Application Support
    Esconder console do node CREATE_NO_WINDOW        (não precisa)

LIMITAÇÃO REAL DO macOS, DITA NA CARA
--------------------------------------
No macOS, ler o TÍTULO de uma janela de outro aplicativo e capturar o conteúdo
dela exigem a permissão **Gravação de Tela**. Sem ela o sistema devolve a lista
de janelas SEM os títulos (só o nome do aplicativo) e a captura sai preta. Isso
é do macOS, não do programa. O passo a passo de instalação cobre como conceder,
e `diagnostico()` diz em uma linha se a permissão está valendo.
"""
import base64
import os
import re
import signal
import subprocess
import sys
import tempfile
import time

# --------------------------------------------------------------------
# QUAL SISTEMA
# --------------------------------------------------------------------
if sys.platform.startswith("win"):
    SISTEMA = "windows"
elif sys.platform == "darwin":
    SISTEMA = "macos"
else:
    SISTEMA = "linux"

E_WINDOWS = (SISTEMA == "windows")
E_MACOS = (SISTEMA == "macos")

NOME_SISTEMA = {"windows": "Windows", "macos": "macOS", "linux": "Linux"}[SISTEMA]

# --------------------------------------------------------------------
# DEPENDÊNCIAS NATIVAS (importadas com guarda: faltando uma, o programa
# continua de pé e o recurso correspondente se explica em vez de estourar)
# --------------------------------------------------------------------
PYWIN32_DISPONIVEL = False
QUARTZ_DISPONIVEL = False
APPKIT_DISPONIVEL = False

if E_WINDOWS:
    try:
        import ctypes
        import win32gui
        import win32crypt
        PYWIN32_DISPONIVEL = True
    except Exception:
        PYWIN32_DISPONIVEL = False
elif E_MACOS:
    try:
        import Quartz
        QUARTZ_DISPONIVEL = True
    except Exception:
        QUARTZ_DISPONIVEL = False
    try:
        import AppKit
        APPKIT_DISPONIVEL = True
    except Exception:
        APPKIT_DISPONIVEL = False

try:
    from PIL import Image, ImageGrab
    PIL_DISPONIVEL = True
except Exception:
    PIL_DISPONIVEL = False


def _sem_console():
    """Opções de subprocess que impedem uma janela preta de piscar na tela.
    Só o Windows precisa disso; no macOS o parâmetro nem existe."""
    if not E_WINDOWS:
        return {}
    try:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = subprocess.SW_HIDE
        return {"startupinfo": si, "creationflags": subprocess.CREATE_NO_WINDOW}
    except Exception:
        return {}


def opcoes_subprocess():
    """Use isto em TODO subprocess.Popen/run do app. No Windows esconde o
    console; no macOS devolve dicionário vazio (nada a esconder)."""
    return _sem_console()


def _rodar(args, timeout=10, entrada=None, com_erro=False):
    """Executa um comando e devolve (ok, saída). Nunca levanta exceção — em
    troca, devolve ok=False, para quem chamou poder avisar o trader.

    `com_erro=True` devolve (ok, saída, stderr). ISSO FALTAVA E CUSTOU UM DIA:
    o `screencapture` escreve o motivo da recusa no STDERR, e esta função
    jogava o stderr fora. Com ele no lixo, "não consegui a imagem" era tudo o
    que sobrava — sem jeito de distinguir permissão negada de janela fora da
    área de trabalho atual, que são problemas diferentes com soluções
    diferentes."""
    try:
        r = subprocess.run(args, capture_output=True, timeout=timeout,
                           input=entrada, **_sem_console())
        saida = (r.stdout or b"").decode("utf-8", "ignore").strip()
        erro = (r.stderr or b"").decode("utf-8", "ignore").strip()
        if com_erro:
            return (r.returncode == 0), saida, erro
        return (r.returncode == 0), saida
    except Exception as e:
        return (False, str(e), str(e)) if com_erro else (False, str(e))


# ====================================================================
# 1. PASTA DE DADOS
# ====================================================================
def pasta_dados():
    """Onde ficam config, histórico, lições e o último print.

    Windows: %APPDATA%\\SMC_Quant_Pro
    macOS:   ~/Library/Application Support/SMC_Quant_Pro
             (é o lugar canônico do sistema; não é pasta escondida improvisada)
    """
    if E_MACOS:
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    else:
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    pasta = os.path.join(base, "SMC_Quant_Pro")
    os.makedirs(pasta, exist_ok=True)
    return pasta


def quem_pede_a_permissao():
    """QUEM o macOS vai listar na tela de permissões — e é nele que o trader
    precisa marcar o visto.

    Isto não é detalhe: se o programa é aberto pelo Terminal (ou por um
    `.command`, que abre o Terminal), quem pede microfone e gravação de tela é
    o TERMINAL, não o 'SMC Quant Pro'. O trader procura pelo nome do programa
    na lista, não acha, conclui que já autorizou tudo — e continua sem áudio.
    """
    if not E_MACOS:
        return "SMC Quant Pro"
    try:
        pai = os.environ.get("__CFBundleIdentifier", "")
        if "Terminal" in pai:
            return "Terminal"
        if "iTerm" in pai:
            return "iTerm"
        if pai:
            return "SMC Quant Pro"
    except Exception:
        pass
    # Sem a variável do bundle, o programa foi aberto por um shell — logo, quem
    # aparece na lista de permissões é o terminal que o abriu.
    return "Terminal (ou o app que você usou para abrir o programa)"


# --------------------------------------------------------------------
# A PERMISSÃO DE MICROFONE QUE NUNCA APARECE NA LISTA
# --------------------------------------------------------------------
# Queixa dele, 13/08: "o microfone ainda não está sendo captado pelo Olá
# Tiger, NÃO APARECE NA LISTA DE PERMISSÃO DO MAC".
#
# Essa é a chave do problema, e ela é do macOS, não do programa: um aplicativo
# só ENTRA na lista de Microfone depois de PEDIR a permissão pela API do
# sistema (TCC). O PortAudio abre o dispositivo por baixo, num caminho que nem
# sempre dispara esse pedido — então não aparece prompt, não aparece na lista,
# e o sistema devolve SILÊNCIO. Sem erro. Sem nada.
#
# A saída é pedir explicitamente, pela AVFoundation, e SABER o estado real em
# vez de adivinhar. São quatro estados, e cada um pede uma conversa diferente.
_ESTADOS_MIC = {0: "nunca_pedido", 1: "restrito", 2: "negado", 3: "autorizado"}


def estado_permissao_microfone():
    """O que o macOS REALMENTE diz sobre o microfone deste processo.

    Devolve um destes:
      'autorizado'   — pode gravar
      'negado'       — o trader (ou o sistema) recusou; só ele reverte
      'nunca_pedido' — nunca foi pedido: por isso NÃO APARECE na lista
      'restrito'     — bloqueado por política do sistema
      'desconhecido' — não deu para consultar (falta o pyobjc-AVFoundation)
    """
    if not E_MACOS:
        return "autorizado"
    try:
        import AVFoundation
        codigo = AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(
            AVFoundation.AVMediaTypeAudio)
        return _ESTADOS_MIC.get(int(codigo), "desconhecido")
    except Exception:
        return "desconhecido"


def pedir_permissao_microfone(espera=8.0):
    """DISPARA o pedido de permissão — é isto que faz o app entrar na lista.

    Sem esta chamada, o macOS nunca mostra o prompt e nunca lista o programa
    em Ajustes → Privacidade → Microfone. Devolve o estado depois de pedir."""
    if not E_MACOS:
        return "autorizado"
    estado = estado_permissao_microfone()
    if estado != "nunca_pedido":
        return estado          # já pedido: pedir de novo não reabre o prompt
    try:
        import AVFoundation
        import threading as _th
        pronto = _th.Event()

        def respondeu(_concedido):
            pronto.set()

        AVFoundation.AVCaptureDevice.requestAccessForMediaType_completionHandler_(
            AVFoundation.AVMediaTypeAudio, respondeu)
        pronto.wait(espera)
    except Exception:
        pass
    return estado_permissao_microfone()


def abrir_permissao_microfone():
    """Abre a tela de permissão de Microfone do macOS direto no painel certo.

    Mandar o trader navegar por Ajustes → Privacidade e Segurança → Microfone
    no meio do pregão é pedir para ele desistir. O macOS aceita uma URL que
    abre exatamente esse painel."""
    if not E_MACOS:
        return False
    try:
        subprocess.Popen([
            "open",
            "x-apple.systempreferences:com.apple.preference.security"
            "?Privacy_Microphone"])
        return True
    except Exception:
        return False


def notificacao_do_sistema(titulo, texto, subtitulo=""):
    """Notificação NATIVA do sistema — a que NUNCA rouba o foco.

    POR QUE ISTO EXISTE: a janelinha de aviso desenhada pelo próprio programa
    (um Toplevel do Tk) ATIVA o aplicativo no macOS. O trader está na corretora
    e a tela pula para cá a cada sugestão. Tentar convencer o Tk a não ativar é
    lutar contra o comportamento do sistema; a Central de Notificações do macOS
    já faz exatamente o que se quer: aparece no canto, não tira o foco de
    ninguém, e some sozinha.

    Devolve True quando a notificação saiu. False significa "não consegui" — e
    quem chamou precisa cair de volta na janela desenhada, nunca ficar calado.
    """
    if not E_MACOS:
        return False
    try:
        def _limpo(t):
            # Aspas e barras quebram o AppleScript. Nada de escapar na mão: o
            # texto vem de análise de mercado e pode conter qualquer coisa.
            return str(t or "").replace("\\", " ").replace('"', "'").replace("\n", " ")
        partes = [f'display notification "{_limpo(texto)}"',
                  f'with title "{_limpo(titulo)}"']
        if subtitulo:
            partes.append(f'subtitle "{_limpo(subtitulo)}"')
        partes.append('sound name "Submarine"')
        r = subprocess.run(["osascript", "-e", " ".join(partes)],
                           capture_output=True, timeout=8)
        return r.returncode == 0
    except Exception:
        return False


def janela_sem_roubar_foco(janela):
    """Faz uma janela de aviso APARECER sem trazer o programa para a frente.

    O DEFEITO (macOS, relatado em 11/08): a cada nova sugestão o aviso surgia e
    o Mac trocava o aplicativo ativo — o trader estava na corretora e a tela
    pulava para o SMC Quant Pro sozinha. No meio do pregão isso é inaceitável:
    quem decide quando olhar o programa é ele.

    A CAUSA é do Tk no macOS: criar um `Toplevel` ATIVA o aplicativo, mesmo com
    `overrideredirect(True)`. Não é o programa chamando `focus_force` — é o
    sistema respondendo ao nascimento da janela.

    O CONSERTO é o estilo de janela `help` com o atributo `noActivates`, que é
    o mecanismo do próprio Tk-macOS para janelas flutuantes que não roubam o
    foco (é o que barra de ferramentas e tooltip usam). No Windows não existe
    esse problema — janela nova não ativa o app —, então lá isto não faz nada.

    Devolve True quando conseguiu aplicar; False quando não havia o que aplicar
    (ou a versão do Tk não conhece o comando). Nunca levanta exceção: um aviso
    na tela não pode derrubar o programa.
    """
    if E_WINDOWS:
        # WS_EX_NOACTIVATE: a janela aparece sem virar janela ativa e sem
        # tirar o foco de quem esta usando o PC. Sem isto, o Toplevel do Tk
        # no Windows ativa o SMC a cada analise (relato de Josevan 20/12).
        try:
            janela.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(janela.winfo_id()) or janela.winfo_id()
            GWL_EXSTYLE = -20
            WS_EX_NOACTIVATE = 0x08000000
            WS_EX_TOOLWINDOW = 0x00000080
            atual = ctypes.windll.user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongPtrW(
                hwnd, GWL_EXSTYLE, atual | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
            return True
        except Exception:
            return False
    if not E_MACOS:
        return False
    try:
        janela.tk.call("::tk::unsupported::MacWindowStyle", "style",
                       janela._w, "help", "noActivates")
        return True
    except Exception:
        return False


def mostrar_sem_ativar(janela):
    """Mostra a janela SEM ativar: SW_SHOWNOACTIVATE no Windows."""
    if E_WINDOWS:
        try:
            janela_sem_roubar_foco(janela)
            hwnd = ctypes.windll.user32.GetParent(janela.winfo_id()) or janela.winfo_id()
            ctypes.windll.user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
            return True
        except Exception:
            return False
    try:
        janela.deiconify()
        return True
    except Exception:
        return False


def abrir_arquivo(caminho):
    """Abre um arquivo no programa padrão do sistema (imagem no visualizador,
    PDF no leitor). É o mesmo mecanismo de `abrir_pasta`, com outro nome porque
    é outra intenção: 'me mostre o print' abre a IMAGEM, não a pasta dela."""
    return abrir_pasta(caminho)


def abrir_pasta(caminho):
    """Abre a pasta no explorador de arquivos do sistema."""
    try:
        if E_WINDOWS:
            os.startfile(caminho)            # noqa: pylint - só existe no Windows
        elif E_MACOS:
            subprocess.Popen(["open", caminho])
        else:
            subprocess.Popen(["xdg-open", caminho])
        return True
    except Exception:
        return False


# ====================================================================
# 2. SEGREDO (a chave da API da Gemini)
# ====================================================================
# No Windows era DPAPI: amarra o segredo à conta do usuário, sem precisar
# guardar outra chave. O equivalente exato no macOS é o CHAVEIRO (Keychain),
# que amarra do mesmo jeito à conta do Mac. Ambos têm a mesma propriedade que
# interessa: copiar o arquivo de config para outra máquina NÃO leva a chave.
_KC_SERVICO = "SMC_Quant_Pro"
_KC_CONTA = "gemini_api_key"
_MARCA_CHAVEIRO = "keychain:"       # o config guarda só um ponteiro, não o segredo
_MARCA_CLARO = "texto:"             # último recurso, declarado como tal


# CADA SEGREDO NO SEU PRÓPRIO SLOT — e esta linha é a correção de 20/08.
#
# O QUE ACONTECIA: `_KC_CONTA` era uma CONSTANTE, "gemini_api_key", e as três
# funções abaixo a usavam sem perguntar. Ou seja: o Chaveiro tinha UM slot para
# TODAS as chaves do programa. Gravar a do OpenRouter APAGAVA a da Gemini e
# escrevia a nova no lugar dela; gravar a da OpenAI apagava a do OpenRouter. E
# na leitura, `chave_openrouter_enc`, `chave_openai_enc` e `gemini_api_key_enc`
# apontavam todos para o mesmo slot, devolvendo a última chave salva.
#
# O sintoma no log dele foi exatamente esse: o campo do OpenRouter e o da
# OpenAI, os dois, devolvendo uma chave que começa com 'AQ.Ab8RN6...' — o
# formato da Gemini. Seis 401 seguidos porque a chave certa nunca chegou a ser
# enviada: ela tinha sido sobrescrita no cofre.
#
# O desenho já previa o slot por nome (o config guarda "keychain:<nome>", e não
# "keychain:" seco). Faltava passar o nome — de um lado e do outro.
def _keychain_gravar(segredo, nome=_KC_CONTA):
    ok, _ = _rodar(["security", "add-generic-password", "-U",
                    "-s", _KC_SERVICO, "-a", nome, "-w", segredo])
    return ok


def _keychain_ler(nome=_KC_CONTA):
    ok, saida = _rodar(["security", "find-generic-password",
                        "-s", _KC_SERVICO, "-a", nome, "-w"])
    return saida if ok else ""


def _keychain_apagar(nome=_KC_CONTA):
    _rodar(["security", "delete-generic-password",
            "-s", _KC_SERVICO, "-a", nome])


def proteger_segredo(texto, nome=_KC_CONTA):
    """Devolve o que deve ser GRAVADO no config — nunca o segredo em claro,
    quando houver cofre disponível.

    `nome` é o SLOT no Chaveiro. Sem ele, todas as chaves do programa dividiam
    o mesmo espaço e se sobrescreviam — ver o comentário longo lá em cima. No
    Windows não existe esse problema: o DPAPI devolve um blob que carrega o
    próprio conteúdo, e cada campo do config guarda o seu."""
    if not texto:
        return texto
    if E_WINDOWS and PYWIN32_DISPONIVEL:
        try:
            blob = win32crypt.CryptProtectData(
                texto.encode("utf-8"), "SMC_Quant_Pro_APIKey", None, None, None, 0)
            return base64.b64encode(blob).decode("utf-8")
        except Exception:
            pass
    if E_MACOS:
        # Apaga antes de gravar: sem isso, trocar de chave deixava a antiga
        # no chaveiro e o `find` podia devolver a errada. Agora só apaga o
        # slot DESTE segredo — apagar todos era metade do defeito de 20/08.
        _keychain_apagar(nome)
        if _keychain_gravar(texto, nome):
            return _MARCA_CHAVEIRO + nome
    # Sem cofre: guarda codificado e DECLARADO como tal. Não é criptografia e
    # o programa não vai fingir que é — quem lê o config vê a marca "texto:".
    return _MARCA_CLARO + base64.b64encode(texto.encode("utf-8")).decode("utf-8")


def revelar_segredo(guardado):
    """Inverso de proteger_segredo(). Devolve "" se não der para recuperar —
    nunca um palpite."""
    if not guardado:
        return ""
    if guardado.startswith(_MARCA_CHAVEIRO):
        # O NOME DO SLOT VEM ESCRITO NO PRÓPRIO PONTEIRO, e era ele que estava
        # sendo ignorado: lia-se sempre o slot fixo da Gemini, qualquer que
        # fosse o campo. Ponteiro antigo, gravado antes desta correção, vem
        # sem nome — cai no padrão, que é o comportamento de antes.
        nome = guardado[len(_MARCA_CHAVEIRO):].strip() or _KC_CONTA
        return _keychain_ler(nome) if E_MACOS else ""
    if guardado.startswith(_MARCA_CLARO):
        try:
            return base64.b64decode(guardado[len(_MARCA_CLARO):]).decode("utf-8")
        except Exception:
            return ""
    if E_WINDOWS and PYWIN32_DISPONIVEL:
        try:
            blob = base64.b64decode(guardado)
            _, dados = win32crypt.CryptUnprotectData(blob, None, None, None, 0)
            return dados.decode("utf-8")
        except Exception:
            return ""
    # Config antigo, do tempo em que a chave ia em claro. Aceita e segue.
    return guardado


def onde_fica_o_segredo():
    """Frase curta para a interface dizer ao trader onde a chave está guardada."""
    if E_WINDOWS and PYWIN32_DISPONIVEL:
        return "criptografada pelo Windows (DPAPI), presa à sua conta"
    if E_MACOS:
        return "no Chaveiro do macOS, preso à sua conta do Mac"
    return "codificada no arquivo de configuração (sem cofre do sistema aqui)"


# ====================================================================
# 3. JANELAS — listar, encontrar, capturar
# ====================================================================
# O "handle" é opaco de propósito: no Windows é um HWND (int), no macOS é o
# número da janela do Quartz (int). Quem chama nunca precisa saber a diferença.

# Aplicativos que NÃO são aplicativos do usuário. Só entram em cena quando o
# AppKit não está disponível — com ele, o critério é bem melhor (ver abaixo).
_DONOS_DE_SISTEMA = {
    "accessibility services", "window server", "windowserver", "dock",
    "control center", "controlcenter", "notification center",
    "notificationcenter", "spotlight", "systemuiserver", "loginwindow",
    "wallpaper", "universalaccessd", "textinputmenuagent",
    "textinputswitcher", "screen sharing", "coreservicesuiagent",
    "talagent", "universalcontrol", "shortcuts events", "airplayuiagent",
    "keyboardsetupassistant", "screencaptureui", "wifiagent",
    "storeuid", "bluetoothuiserver", "siriviewservice", "cursorui",
}


# O QUE FOI DESCARTADO NA ÚLTIMA LISTAGEM, e por quê. Preenchido por
# `_janelas_macos` e lido só pelo diagnóstico — ver o comentário de `_fora`.
_DESCARTADAS = []


def _pids_de_aplicativos():
    """PIDs dos aplicativos DE VERDADE — os que têm ícone no Dock.

    POR QUE ISTO EXISTE: ao passar a listar TODAS as janelas (para achar as de
    outra área de trabalho), a lista encheu de janela que não é janela: o
    seletor chegou a mostrar "Accessibility Services", que é um processo
    interno do macOS, não um programa que o trader abriu.

    O critério certo é o do próprio sistema: `activationPolicy == Regular` é
    exatamente "aplicativo com ícone no Dock". Chrome, ProfitPro e o SMC Quant
    Pro passam; agentes de fundo e serviços de acessibilidade não.

    Devolve None quando o AppKit não está instalado — aí quem chama cai na
    lista de nomes conhecidos, que é pior mas ainda ajuda.
    """
    if not APPKIT_DISPONIVEL:
        return None
    try:
        REGULAR = 0        # NSApplicationActivationPolicyRegular
        apps = AppKit.NSWorkspace.sharedWorkspace().runningApplications()
        return {int(a.processIdentifier()) for a in apps
                if int(a.activationPolicy()) == REGULAR}
    except Exception:
        return None


# ====================================================================
# SEGUNDA FONTE DE TITULOS: ACESSIBILIDADE (System Events)
# ====================================================================
# POR QUE PRECISOU DISTO. O titulo da janela pelo Quartz (kCGWindowName)
# depende da permissao GRAVACAO DE TELA -- e essa permissao gruda no processo
# que o macOS considera "responsavel". Quando o programa e aberto por um
# .command, ou por um .app que so lanca o python3, a atribuicao vai para o
# lugar errado com facilidade: o trader concede a permissao, ve "concedida"
# nos Ajustes, e os titulos CONTINUAM vindo vazios. Foi exatamente o que
# aconteceu -- o seletor mostrava "Claude" e "Accessibility Services", que nao
# sao titulos: sao nomes de APLICATIVO.
#
# O System Events le o nome de cada janela por outro caminho (Acessibilidade),
# com OUTRA permissao, que o macOS pede numa caixa de dialogo clara na
# primeira vez. Ele devolve nome, posicao e tamanho; com posicao e tamanho da
# para casar cada nome com a janela certa do Quartz e recuperar o ID que o
# `screencapture -l` precisa.
#
# E fonte COMPLEMENTAR: se o Quartz ja trouxe o titulo, ele manda. Este aqui
# entra so para preencher o que veio vazio.
_LINHAS_APPLESCRIPT = [
    'tell application "System Events"',
    '  set saida to ""',
    '  repeat with p in (every process whose background only is false)',
    '    set pn to name of p',
    '    try',
    '      repeat with w in (every window of p)',
    '        try',
    '          set wp to position of w',
    '          set ws to size of w',
    '          set saida to saida & pn & tab & (name of w) & tab & '
    '(item 1 of wp) & tab & (item 2 of wp) & tab & '
    '(item 1 of ws) & tab & (item 2 of ws) & linefeed',
    '        end try',
    '      end repeat',
    '    end try',
    '  end repeat',
    '  return saida',
    'end tell',
]
_APPLESCRIPT_JANELAS = "\n".join(_LINHAS_APPLESCRIPT)

_CACHE_AX = {"quando": 0, "dados": [], "ok": None}


def titulos_por_acessibilidade(forcar=False):
    """[{app, nome, x, y, largura, altura}] pelo System Events.

    Guarda por 4 segundos: a consulta leva uns 200 ms e o seletor pode ser
    atualizado varias vezes seguidas. Devolve lista vazia quando a permissao
    de Acessibilidade nao foi concedida -- e nesse caso `_CACHE_AX["ok"]` fica
    False, para o diagnostico poder DIZER isso em vez de ficar mudo.
    """
    if not E_MACOS:
        return []
    agora = time.time()
    if not forcar and (agora - _CACHE_AX["quando"]) < 4:
        return list(_CACHE_AX["dados"])
    ok, saida = _rodar(["osascript", "-e", _APPLESCRIPT_JANELAS], timeout=15)
    _CACHE_AX["quando"] = agora
    _CACHE_AX["ok"] = bool(ok)
    if not ok:
        _CACHE_AX["dados"] = []
        return []
    itens = []
    for linha in (saida or "").splitlines():
        partes = linha.split("\t")
        if len(partes) < 6:
            continue
        try:
            itens.append({"app": partes[0].strip(), "nome": partes[1].strip(),
                          "x": int(float(partes[2])), "y": int(float(partes[3])),
                          "largura": int(float(partes[4])),
                          "altura": int(float(partes[5]))})
        except Exception:
            continue
    _CACHE_AX["dados"] = itens
    return list(itens)


def _completar_titulos(janelas):
    """Preenche o `nome` das janelas que vieram sem titulo, casando com o
    System Events por aplicativo + posicao + tamanho.

    O casamento e por geometria porque e o unico dado que as duas fontes tem
    em comum e que identifica a janela sem ambiguidade. Tolerancia de alguns
    pixels: o Quartz mede o quadro da janela e o System Events a area util, e
    eles divergem por um fio.
    """
    faltando = [j for j in janelas if not j.get("nome")]
    if not faltando:
        return janelas
    ax = titulos_por_acessibilidade()
    if not ax:
        return janelas
    usados = set()
    for j in faltando:
        melhor, melhor_dist = None, None
        for i, a in enumerate(ax):
            if i in usados or not a["nome"]:
                continue
            if a["app"].strip().lower() != j["app"].strip().lower():
                continue
            dist = (abs(a["x"] - j["x"]) + abs(a["y"] - j["y"])
                    + abs(a["largura"] - j["largura"])
                    + abs(a["altura"] - j["altura"]))
            if melhor_dist is None or dist < melhor_dist:
                melhor, melhor_dist = i, dist
        # 60 px somados e folga suficiente para a diferenca de medicao e
        # apertado o bastante para nao casar com a janela errada do mesmo app.
        if melhor is not None and melhor_dist is not None and melhor_dist <= 60:
            usados.add(melhor)
            j["nome"] = ax[melhor]["nome"]
            j["titulo"] = j["app"] + " - " + j["nome"]
            j["origem_titulo"] = "acessibilidade"
    return janelas


# ====================================================================
# ABAS DO CHROME PELO CDP — o caminho que NAO depende de permissao
# ====================================================================
# POR QUE ISTO EXISTE, e por que passou a ser o caminho PREFERIDO no Mac:
#
# No macOS, ler o titulo de uma janela alheia e capturar o conteudo dela
# dependem de permissoes que o sistema atribui ao "processo responsavel". Com o
# programa aberto por um .command, ou por um .app que so lanca o python3, essa
# atribuicao se perde -- o trader concede Gravacao de Tela E Acessibilidade, ve
# "concedida" nos Ajustes, e os titulos CONTINUAM vindo vazios, sem erro
# nenhum. Foi o que aconteceu: o seletor listava "Google Chrome - janela 2
# (1710x985)" e nenhuma das janelas dele aparecia pelo nome.
#
# A corretora, porem, roda num Chrome que o proprio programa abre COM A PORTA
# DE DEPURACAO LIGADA. Por essa porta da para perguntar ao Chrome, direto:
# quais abas estao abertas, com titulo e endereco. E da para pedir a IMAGEM da
# pagina (Page.captureScreenshot).
#
# Nada disso passa pelo macOS. Nao ha permissao a conceder, e ainda por cima:
#   - a imagem e a da PAGINA, sem a moldura do navegador;
#   - funciona com a janela COBERTA, em OUTRA area de trabalho, e ate
#     MINIMIZADA -- casos em que a captura de tela nao tem pixel nenhum;
#   - o titulo vem certo sempre ("Tradovate Trader"), porque quem responde e o
#     proprio Chrome.
#
# O handle de uma aba e a string "cdp:<id>", para nao se confundir com o id
# numerico de janela do Quartz.
PORTA_CDP_PADRAO = 9222
_PREFIXO_CDP = "cdp:"
_CACHE_ABAS = {"quando": 0, "dados": []}


def _cdp_http(caminho, porta=PORTA_CDP_PADRAO, timeout=3):
    import json as _json
    from urllib.request import urlopen
    with urlopen(f"http://127.0.0.1:{porta}{caminho}", timeout=timeout) as r:
        return _json.loads(r.read().decode("utf-8"))


def abas_chrome(porta=PORTA_CDP_PADRAO, forcar=False):
    """Abas abertas no Chrome de depuracao: [{id, titulo, url, ws}].

    Lista vazia quando nao ha Chrome com a porta ligada -- e isso NAO e erro:
    e so o trader ainda nao ter aberto a corretora pelo botao do programa.
    """
    agora = time.time()
    if not forcar and (agora - _CACHE_ABAS["quando"]) < 3:
        return list(_CACHE_ABAS["dados"])
    abas = []
    try:
        for a in _cdp_http("/json/list", porta):
            if a.get("type") != "page":
                continue
            url = str(a.get("url") or "")
            # Abas internas do navegador nao sao grafico de ninguem.
            if url.startswith(("devtools://", "chrome-extension://", "chrome://")):
                continue
            abas.append({"id": str(a.get("id") or ""),
                         "titulo": str(a.get("title") or "").strip() or url[:60],
                         "url": url,
                         "ws": str(a.get("webSocketDebuggerUrl") or "")})
    except Exception:
        abas = []
    _CACHE_ABAS.update({"quando": agora, "dados": abas})
    return list(abas)


ROTULO_ABA = "🌐 Chrome · "


def _rotulo_aba(aba):
    return ROTULO_ABA + aba["titulo"][:70]


def e_aba_de_navegador(rotulo):
    """A janela é uma aba do Chrome capturada pelo próprio Chrome?

    IMPORTA PORQUE ABA NÃO PRECISA DE PERMISSÃO DO macOS. Quem tira a foto é
    o navegador, pelo protocolo de depuração: não passa por Gravação de Tela,
    não precisa da janela visível, e não pega a moldura — só o conteúdo.

    Sem esta pergunta, o programa não conseguia distinguir "estou cega" de
    "estou enxergando por outro caminho", e gritava as duas com a mesma
    frase. Ver `visao_em_risco`."""
    return str(rotulo or "").strip().startswith(ROTULO_ABA)


def visao_em_risco(janelas, permissao_ok):
    """(em_risco, motivo) — a permissão do macOS AFETA o que está sendo lido?

    ISTO NASCEU DE UMA RECLAMAÇÃO DELE, E ELE ESTAVA CERTO: "mas está
    capturando, aliás está tudo autorizado no Mac, não sei por que continua
    pedindo autorização".

    O programa gritava "VOU OPERAR SOZINHA COM A VISÃO EM RISCO" sempre que
    `permissao_de_tela_ok()` desse falso — e nunca perguntava o que ele estava
    de fato capturando. No caso dele, TODAS as janelas monitoradas eram abas
    do Chrome, lidas pelo protocolo de depuração, que não toca no macOS. O
    diagnóstico do próprio programa já imprimia isso com todas as letras:
    "ABAS DO CHROME — estas capturam SEM permissão do macOS". As duas
    informações existiam; ninguém as cruzava.

    E o estrago é o mesmo do alarme de ordem inventada que ele pegou no mesmo
    dia: aviso que aparece quando não há problema ensina a ignorar aviso. Este
    saía no log, no chat E no WhatsApp a cada arranque.

    A regra: só há risco se ALGUMA janela monitorada depender da captura do
    sistema. Uma só que dependa já justifica o alerta — mas aí o alerta diz
    QUAL, em vez de acusar o conjunto."""
    if permissao_ok is not False:
        return False, ""                  # concedida, ou não se aplica
    do_sistema = [j for j in (janelas or []) if not e_aba_de_navegador(j)]
    if not janelas:
        return True, ("nenhuma janela escolhida ainda — quando você escolher "
                      "uma que não seja aba do Chrome, ela vai depender desta "
                      "permissão")
    if not do_sistema:
        return False, ""
    return True, ("depende(m) da captura do sistema: "
                  + " · ".join(str(j)[:50] for j in do_sistema[:4]))


def quem_precisa_da_permissao():
    """O NOME DO PROCESSO QUE O macOS VAI LISTAR nos Ajustes.

    A OUTRA METADE DA RECLAMAÇÃO DELE: "está tudo autorizado no Mac". Pode
    estar — para o aplicativo errado. O macOS concede a permissão ao processo
    RESPONSÁVEL, e não ao nome do produto. Quem abre o programa pelo Terminal
    tem de marcar o **Terminal**; quem abre o .app tem de marcar o .app; quem
    roda pelo Python do Homebrew pode ver "Python" na lista. A nossa mensagem
    dizia "marque o SMC Quant Pro" — que, para ele, podia ser exatamente a
    linha errada da lista.

    Dizer o caminho do executável tira a adivinhação: ele confere na tela de
    Ajustes se o que está marcado é ISTO."""
    caminho = sys.executable or ""
    nome = os.path.basename(caminho) or "?"
    congelado = bool(getattr(sys, "frozen", False))
    if congelado:
        # Num .app empacotado o executável mora em Contents/MacOS/<nome>.
        alvo = nome
        for parte in caminho.split(os.sep):
            if parte.endswith(".app"):
                alvo = parte[:-4]
                break
        return alvo, caminho
    return nome, caminho


def capturar_aba_cdp(id_aba, porta=PORTA_CDP_PADRAO):
    """Imagem PIL da PAGINA, pedida ao proprio Chrome. None se nao der.

    Nao depende de permissao do macOS, nao depende de a janela estar visivel,
    e nao pega a moldura do navegador -- so o conteudo.
    """
    if not PIL_DISPONIVEL:
        return None
    try:
        import base64 as _b64
        import io as _io
        alvo = next((a for a in abas_chrome(porta, forcar=True)
                     if a["id"] == str(id_aba)), None)
        if not alvo or not alvo["ws"]:
            return None
        # O WebSocket minimo ja existe no modulo da automacao da corretora;
        # reaproveitar evita uma segunda implementacao do mesmo protocolo.
        import tradovate_auto
        resto = alvo["ws"].split("://", 1)[1]
        hostporta, caminho = resto.split("/", 1)
        host, prt = hostporta.split(":")
        ws = tradovate_auto._WebSocketMinimo(host, int(prt), "/" + caminho)
        try:
            import json as _json
            # JPEG, NÃO PNG. O PNG é sem perda, e por isso o Chrome tem que
            # comprimir a página inteira dentro do processo de renderização —
            # com o gráfico ao vivo, é o mesmo processo que precisa continuar
            # desenhando candle. Depois aquilo ainda vai em base64 pelo
            # WebSocket. Trocar por JPEG de qualidade 92 corta o trabalho de
            # codificação e o tamanho da mensagem numa ordem de grandeza, e
            # não custa leitura nenhuma: a imagem é reduzida para 1568px antes
            # de subir para o modelo de qualquer forma, e a 92 o dígito do
            # preço sai limpo.
            # Emulacao de foco DENTRO da pagina: a aba continua se achando
            # visivel e redesenhando mesmo com a janela minimizada/coberta,
            # sem Page.bringToFront, sem tocar no HWND e sem roubar foco.
            try:
                ws.enviar(_json.dumps({"id": 0, "method": "Emulation.setFocusEmulationEnabled",
                                       "params": {"enabled": True}}))
            except Exception:
                pass
            ws.enviar(_json.dumps({"id": 1, "method": "Page.captureScreenshot",
                                   "params": {"format": "jpeg",
                                              "quality": 92,
                                              "fromSurface": True}}))
            fim = time.time() + 20
            while time.time() < fim:
                bruto = ws.receber()
                if not bruto:
                    continue
                msg = _json.loads(bruto)
                if msg.get("id") != 1:
                    continue
                dados = (msg.get("result") or {}).get("data")
                if not dados:
                    return None
                with Image.open(_io.BytesIO(_b64.b64decode(dados))) as im:
                    return im.convert("RGB").copy()
            return None
        finally:
            try:
                ws.fechar()
            except Exception:
                pass
    except Exception:
        return None


def capturar_por_titulo_cdp(nome_janela, porta=PORTA_CDP_PADRAO):
    """Captura a aba do Chrome cujo titulo casa com a janela monitorada.

    21/12: a janela Tradovate minimizada pulou 21 ciclos e ordens ficaram
    incertas. A aba pelo CDP nao depende da janela visivel, nao restaura,
    nao traz para frente e nao rouba foco. Devolve imagem PIL ou None.
    Casa por trecho do titulo (sem o sufixo ' - Google Chrome')."""
    nome = str(nome_janela or "").strip()
    if not nome:
        return None
    alvo_txt = nome.replace(" - Google Chrome", "").strip().lower()
    try:
        abas = abas_chrome(porta, forcar=True)
    except Exception:
        return None
    candidatas = [a for a in abas if alvo_txt and alvo_txt in str(a.get("titulo") or "").lower()]
    if not candidatas:
        # Titulo da aba pode ser so 'Tradovate'; casa pela palavra da janela.
        chave = "contexto" if "contexto" in alvo_txt else ("5m" if "5m" in alvo_txt else "")
        if chave:
            candidatas = [a for a in abas if chave in str(a.get("titulo") or "").lower()
                          and "tradovate" in str(a.get("url") or "").lower()]
    for aba in candidatas:
        img = capturar_aba_cdp(aba["id"], porta)
        if img is not None:
            return img
    return None



def _avaliar_js_aba_cdp(id_aba, expressao, porta=PORTA_CDP_PADRAO):
    """Runtime.evaluate numa aba, sem foco e sem trazer janela p/ frente."""
    try:
        import json as _json
        alvo = next((a for a in abas_chrome(porta, forcar=True)
                     if a["id"] == str(id_aba)), None)
        if not alvo or not alvo["ws"]:
            return None
        import tradovate_auto
        resto = alvo["ws"].split("://", 1)[1]
        hostporta, caminho = resto.split("/", 1)
        host, prt = hostporta.split(":")
        ws = tradovate_auto._WebSocketMinimo(host, int(prt), "/" + caminho)
        try:
            ws.enviar(_json.dumps({"id": 7, "method": "Runtime.evaluate",
                                   "params": {"expression": expressao,
                                              "returnByValue": True}}))
            fim = time.time() + 8
            while time.time() < fim:
                bruto = ws.receber()
                if not bruto:
                    continue
                msg = _json.loads(bruto)
                if msg.get("id") != 7:
                    continue
                return ((msg.get("result") or {}).get("result") or {}).get("value")
            return None
        finally:
            try:
                ws.fechar()
            except Exception:
                pass
    except Exception:
        return None


# JS de leitura do timeframe: cabecalhos das abas internas do grafico
# (lm_header) com a cor de cada rotulo — a aba ATIVA vem em cor escura,
# as inativas em cinza claro (provado no DOM em 21/12: ativa rgb(71,79,102),
# inativa rgb(189,193,199)) — e a toolbar do grafico visivel.
_JS_TIMEFRAMES = r"""(()=>{const out={cabecalhos:[],toolbars:[]};
for(const h of document.querySelectorAll('.lm_header')){
  const spans=[];for(const e of h.querySelectorAll('span')){
    const t=(e.innerText||e.textContent||'').trim();
    if(!/^\d+(?:[.,]\d+)?[smh]$/i.test(t))continue;
    const r=e.getBoundingClientRect();if(r.width<5||r.height<5)continue;
    spans.push({t:t,cor:getComputedStyle(e).color,x:Math.round(r.x)});}
  if(spans.length)out.cabecalhos.push({texto:(h.innerText||'').trim().replace(/\s+/g,' ').slice(0,120),spans:spans});}
for(const e of document.querySelectorAll('.chart-toolbars')){
  const t=(e.innerText||e.textContent||'').trim();
  if(/^\d+(?:[.,]\d+)?[smh]$/i.test(t))out.toolbars.push(t);}
return out})()"""


def _luminancia_cor(cor):
    import re as _re
    nums = [float(x) for x in _re.findall(r"[\d.]+", str(cor or ""))[:3]]
    if len(nums) < 3:
        return 255.0
    return 0.299 * nums[0] + 0.587 * nums[1] + 0.114 * nums[2]


def detectar_timeframes_cdp(nome_janela, porta=PORTA_CDP_PADRAO):
    """Timeframes REAIS das abas internas do grafico, por janela.

    Devolve {confirmado, segundos, gatilho_segundos, contexto_segundos,
    fonte, textos}. Sem aba CDP ou sem rotulo legivel: confirmado=False
    e segundos vazio — quem chama NAO assume 5m. Nome da janela e so
    endereco de captura; papel se decide pelo tempo, nao pelo nome.
    """
    vazio = {"confirmado": False, "segundos": [], "gatilho_segundos": None,
             "contexto_segundos": None, "fonte": "", "textos": []}
    try:
        from timeframe_grafico import parse_timeframe_texto
    except Exception:
        return vazio
    nome = str(nome_janela or "").strip()
    alvo_txt = nome.replace(" - Google Chrome", "").strip().lower()
    try:
        abas = abas_chrome(porta, forcar=True)
    except Exception:
        return vazio
    candidatas = [a for a in abas
                  if alvo_txt and alvo_txt in str(a.get("titulo") or "").lower()]
    if not candidatas:
        candidatas = [a for a in abas
                      if "tradovate" in str(a.get("url") or "").lower()]
    for aba in candidatas:
        dados = _avaliar_js_aba_cdp(aba["id"], _JS_TIMEFRAMES, porta)
        if not isinstance(dados, dict):
            continue
        segundos, textos = [], []
        for cab in dados.get("cabecalhos") or []:
            textos.append(str(cab.get("texto") or ""))
            spans = cab.get("spans") or []
            # Ativa = rotulo escuro; inativa = cinza claro. Se todos
            # tiverem a mesma cor, o primeiro do grupo e o visivel.
            escuros = [sp for sp in spans
                       if _luminancia_cor(sp.get("cor")) < 130]
            escolhidos = escuros[:1] if escuros else spans[:1]
            for sp in escolhidos:
                seg = parse_timeframe_texto(sp.get("t"))
                if seg and seg not in segundos:
                    segundos.append(seg)
        for t in dados.get("toolbars") or []:
            seg = parse_timeframe_texto(t)
            if seg and seg not in segundos:
                segundos.append(seg)
        if segundos:
            segundos.sort()
            return {"confirmado": True, "segundos": segundos,
                    "gatilho_segundos": segundos[0],
                    "contexto_segundos": segundos[-1],
                    "fonte": "DOM da aba Tradovate (lm_header/toolbar)",
                    "textos": textos}
    return vazio


def _ids_na_tela():
    """IDs das janelas que estão no espaço de trabalho ATUAL."""
    if not QUARTZ_DISPONIVEL:
        return set()
    try:
        bruto = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly
            | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID) or []
        return {int(w.get("kCGWindowNumber", 0)) for w in bruto}
    except Exception:
        return set()


def _janelas_macos(so_na_tela=False):
    """Lista de dicionários {id, titulo, app, bounds, na_tela} pelo Quartz.

    POR QUE O PADRÃO AGORA É `so_na_tela=False` — foi ISTO que sumia com a
    janela da corretora mesmo com a permissão concedida:

    `kCGWindowListOptionOnScreenOnly` devolve SÓ as janelas do espaço de
    trabalho ATUAL. No Mac, cada "área de trabalho" do Mission Control é um
    espaço, e uma janela em TELA CHEIA vira um espaço só dela. Ou seja: o
    Chrome com a Tradovate em outra área — ou em tela cheia — não existia na
    lista, e nenhuma permissão do mundo mudava isso, porque não era
    permissão: era escopo.

    Agora a lista vem de TODAS as janelas, e cada uma diz se está no espaço
    atual (`na_tela`). O rótulo marca as que não estão, para o trader saber o
    que está escolhendo.

    SOBRE A PERMISSÃO: sem "Gravação de Tela" liberada, o macOS devolve a
    lista COM os aplicativos mas SEM os títulos. Por isso o rótulo começa pelo
    nome do app — dá para escolher mesmo antes de conceder.
    """
    if not QUARTZ_DISPONIVEL:
        return []
    try:
        opcoes = (Quartz.kCGWindowListOptionOnScreenOnly if so_na_tela
                  else Quartz.kCGWindowListOptionAll)
        bruto = Quartz.CGWindowListCopyWindowInfo(
            opcoes | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID) or []
    except Exception:
        return []
    _na_tela = _ids_na_tela()
    pids_ok = _pids_de_aplicativos()
    _DESCARTADAS.clear()

    def _fora(w, motivo):
        """Guarda o que foi jogado fora e POR QUÊ, para o diagnóstico.

        Existe por causa de 28/08: o Profit estava aberto, em tela cheia, e
        não aparecia na lista. O diagnóstico mostrava as janelas que SOBRARAM
        — nunca as que tinham sido descartadas — então não havia como saber
        qual filtro tinha comido a janela. Uma lista que só mostra o que
        passou não diagnostica ausência."""
        b = w.get("kCGWindowBounds") or {}
        _DESCARTADAS.append({
            "app": str(w.get("kCGWindowOwnerName") or "?"),
            "pid": int(w.get("kCGWindowOwnerPID", -1) or -1),
            "camada": int(w.get("kCGWindowLayer", 0) or 0),
            "largura": int(b.get("Width", 0)), "altura": int(b.get("Height", 0)),
            "motivo": motivo})

    janelas = []
    for w in bruto:
        try:
            # Camada 0 = janela normal. Acima disso é menu, dock, overlay do
            # sistema — nada que contenha um gráfico de trading.
            if int(w.get("kCGWindowLayer", 0)) != 0:
                _fora(w, "camada != 0 (menu, dock ou overlay do sistema)")
                continue
            # PROCESSO DO SISTEMA, PELO NOME. Este filtro é o que resolve a
            # queixa original ("o seletor mostrava Accessibility Services") e
            # é seguro: é uma lista de nomes conhecidos.
            dono = str(w.get("kCGWindowOwnerName") or "").strip()
            if dono.lower() in _DONOS_DE_SISTEMA:
                _fora(w, "processo do sistema (lista de nomes conhecidos)")
                continue
            # O "TEM ÍCONE NO DOCK" DEIXOU DE SER PORTEIRO E VIROU ORDEM.
            #
            # 28/08: o Profit estava aberto na frente, em tela cheia, e não
            # aparecia. A JANELA DO PRÓPRIO SMC QUANT PRO também não aparecia
            # na lista dele — e essa é a prova, porque ela existe, está na
            # tela e é inegavelmente um aplicativo. Por eliminação (camada 0,
            # opaca, enorme, com dono), o único filtro capaz de comer uma
            # janela dessas era este: `activationPolicy == Regular`.
            #
            # Essa política mente em mais casos do que eu supunha ao escrevê-la
            # — programa rodando por camada de compatibilidade, por máquina
            # virtual, ou lançado de um jeito que o macOS não reconhece como
            # aplicativo comum. E o preço do erro é assimétrico: mostrar uma
            # janela a mais custa uma linha no seletor; esconder a janela do
            # gráfico custa o pregão inteiro, sem nem dizer que escondeu.
            #
            # Agora ela ORDENA (as do Dock primeiro) em vez de EXCLUIR.
            pid = int(w.get("kCGWindowOwnerPID", -1) or -1)
            do_dock = (pids_ok is None) or (pid in pids_ok)
            # Janela transparente não é janela que dê para ver nem capturar.
            try:
                if float(w.get("kCGWindowAlpha", 1.0)) <= 0.01:
                    _fora(w, "janela transparente (alpha 0)")
                    continue
            except Exception:
                pass
            b = w.get("kCGWindowBounds") or {}
            larg, alt = int(b.get("Width", 0)), int(b.get("Height", 0))
            # Descarta tranqueira. Duas medidas, porque o Chrome cria varias
            # superficies auxiliares por janela real: no Mac dele apareceram
            # entradas de 1710x140, 1386x139, 1386x89 -- nenhuma delas era
            # janela, eram sombras e camadas de barra. As janelas de verdade
            # tinham 1710x985.
            if larg < 120 or alt < 80:
                _fora(w, f"pequena demais para ser janela ({larg}x{alt})")
                continue
            nome_bruto = str(w.get("kCGWindowName") or "").strip()
            # SEM titulo o unico criterio que resta e a forma. Uma janela util
            # de grafico nao tem 89 px de altura; uma faixa larga e baixinha e
            # sempre camada auxiliar. COM titulo, nada disso se aplica: se o
            # sistema deu nome, e janela de verdade e entra.
            if not nome_bruto and (alt < 200 or (larg > 600 and alt < 250)):
                _fora(w, f"sem título e com forma de camada auxiliar "
                         f"({larg}x{alt})")
                continue
            app = str(w.get("kCGWindowOwnerName") or "").strip()
            nome = str(w.get("kCGWindowName") or "").strip()
            if not app:
                _fora(w, "o sistema não disse de qual aplicativo ela é")
                continue
            _id = int(w.get("kCGWindowNumber", 0))
            janelas.append({
                "id": _id,
                "app": app,
                "nome": nome,
                # O PID VIAJA JUNTO. É por ele que `permissao_de_tela_ok`
                # distingue a janela DELE da janela dos outros — comparar por
                # nome de executável fazia o programa se confundir consigo
                # mesmo ("python-smc" contra o aplicativo "Python").
                "pid": pid,
                "do_dock": do_dock,
                "titulo": f"{app} — {nome}" if nome else app,
                "x": int(b.get("X", 0)), "y": int(b.get("Y", 0)),
                "largura": larg, "altura": alt,
                "na_tela": (_id in _na_tela),
            })
        except Exception:
            continue

    # RÓTULO ÚNICO POR JANELA — este era o defeito que sumia com a janela da
    # corretora. Os rótulos iam para um CONJUNTO lá em listar_janelas(), e sem
    # a permissão de Gravação de Tela o macOS devolve TODAS as janelas do
    # Chrome com o nome VAZIO. Resultado: cinco janelas viravam cinco vezes
    # "Google Chrome", o conjunto colapsava tudo em UMA, e a do Tradovate
    # simplesmente não existia para escolher.
    #
    # Agora, quando o rótulo se repete, ele ganha a ORDEM e o TAMANHO — que é
    # o que dá para distinguir sem o título: "Google Chrome — janela 2
    # (1512x982)". Não é bonito, mas é honesto e dá para escolher.
    # Titulo vazio? Tenta a segunda fonte ANTES de desistir e cair no
    # "Aplicativo - janela 2 (1512x982)", que e o ultimo recurso.
    janelas = _completar_titulos(janelas)

    contagem = {}
    for j in janelas:
        contagem[j["titulo"]] = contagem.get(j["titulo"], 0) + 1
    vistos = {}
    for j in janelas:
        base_rot = j["titulo"]
        if contagem[base_rot] > 1:
            vistos[base_rot] = vistos.get(base_rot, 0) + 1
            j["titulo"] = (f"{base_rot} — janela {vistos[base_rot]} "
                           f"({j['largura']}x{j['altura']})")
    return janelas


def listar_janelas():
    """Títulos das janelas visíveis, para o trader escolher no dropdown."""
    if E_WINDOWS:
        if not PYWIN32_DISPONIVEL:
            return []
        titulos = []

        def callback(hwnd, _extra):
            if win32gui.IsWindowVisible(hwnd):
                t = _titulo_janela_com_timeout(hwnd)
                if t.strip():
                    titulos.append(t)
            return True

        try:
            win32gui.EnumWindows(callback, None)
        except Exception:
            pass
        return sorted(set(titulos))

    if E_MACOS:
        # Sem `set`: cada janela é uma linha. Ordena pelo nome do aplicativo e
        # depois pela posição na tela, para a lista sair estável entre uma
        # atualização e outra.
        # AS DO DOCK PRIMEIRO. O "tem ícone no Dock" deixou de excluir janela
        # (ver `_janelas_macos`) e passou a ordenar: o que o macOS reconhece
        # como aplicativo comum sobe, o resto desce — mas TUDO aparece, porque
        # esconder a janela do gráfico custa o pregão e mostrar uma a mais
        # custa uma linha.
        js = sorted(_janelas_macos(),
                    key=lambda j: (not j.get("do_dock", True),
                                   j["app"].lower(), j["y"], j["x"]))
        # ABAS DO CHROME NA FRENTE. Sao as unicas entradas que trazem o nome
        # certo SEMPRE e que capturam sem depender de permissao do macOS --
        # exatamente o caso da corretora. Se houver Chrome de depuracao
        # aberto, e por aqui que ele deve escolher.
        abas = [_rotulo_aba(a) for a in abas_chrome()]
        # Janela de OUTRA área de trabalho (ou em tela cheia noutro espaço)
        # entra na lista, mas dita como tal. Antes ela sumia sem explicação.
        rotulos = abas + [j["titulo"] + ("" if j.get("na_tela", True)
                                         else "  [outra área de trabalho]")
                          for j in js]
        # A LISTA MENTE SE A PERMISSÃO FALTA — e mente calada. Sem Gravação de
        # Tela os títulos vêm vazios e o trader não descobre o motivo sozinho.
        # Então o próprio seletor diz.
        # O AVISO VAI PARA O FIM, e não para o começo. Na primeira posição ele
        # virava a opção SELECIONADA por padrão no seletor — a foto de 28/08
        # mostra exatamente isso: o campo escolhido era o aviso, que não é
        # janela nenhuma. O primeiro item de uma lista de escolha tem de ser
        # uma escolha válida.
        if rotulos and permissao_de_tela_ok() is False:
            rotulos.append("(⚠️ SEM permissão de Gravação de Tela — os títulos "
                           "vêm vazios e a captura de janela de APLICATIVO sai "
                           "preta; abas do Chrome não dependem disto)")
        return rotulos

    return []


# --------------------------------------------------------------------
# TÍTULO QUE MUDA SOZINHO
# --------------------------------------------------------------------
# "Janela 'MGC1! 4.704,5 ▲ +0.21% Sem nome - Google Chrome' não encontrada."
#
# Estava tudo aberto. O título é que tinha PREÇO DENTRO. O TradingView escreve
# a cotação na aba, então o título muda a cada tique — e o que ficou gravado na
# lista de janelas foi a fotografia de um instante que nunca mais volta.
#
# Por isso só a Tradovate funcionava: o título dela ("Tradovate - SMC QUANT
# PRO") é o mesmo o pregão inteiro. Não era preferência por corretora nenhuma;
# era o único título que não se mexia.
#
# A correção é olhar para o que NÃO muda: tira do título tudo que é número,
# seta e porcentagem, e compara o que sobra ("mgc1 sem nome google chrome").
# E há uma trava: o pedaço que identifica o ATIVO (qualquer palavra com dígito
# — MGC1, MNQ1, MESU6) é OBRIGATÓRIO. Sem ela, o programa recusa e diz que
# recusou. Analisar o gráfico do ouro achando que é o do índice seria muito
# pior do que perder um ciclo.
_ORNAMENTOS = "()[]{}<>·—–-|,;:!?.\"'“”‘’*•▲▼△▽↑↓●○«»"

# Enfeites que o PRÓPRIO programa acrescenta ao rótulo e que não fazem parte
# do nome da janela.
_RE_DECORACAO = re.compile(
    r"\s*—\s*janela\s+\d+\s*\(\d+x\d+\)\s*$|\[outra área de trabalho\]",
    re.I)


def _tokens_estaveis(titulo):
    """As palavras do título que sobrevivem ao próximo tique.

    Fora: preço ("4.704,5"), variação ("+0,21%"), seta ("▲"), contador de
    mensagens ("(78)"). Dentro: qualquer coisa com letra — inclusive o código
    do ativo, que é justamente o que identifica a janela.
    """
    texto = _RE_DECORACAO.sub(" ", str(titulo or ""))
    if texto.strip().startswith(ROTULO_ABA.strip()[:1]):
        texto = texto.replace(ROTULO_ABA, " ")
    fora = []
    for pedaco in texto.lower().split():
        p = pedaco.strip(_ORNAMENTOS)
        if not p:
            continue
        if not re.search(r"[^\W\d_]", p, re.UNICODE):
            continue                     # nenhuma letra: número, seta ou %
        fora.append(p)
    return fora


def esqueleto_do_titulo(titulo):
    """O título sem nada que se mexa sozinho. Só para comparar e para log."""
    return " ".join(_tokens_estaveis(titulo))


def titulo_muda_sozinho(titulo):
    """Tem cotação, variação ou contador dentro do título? Então ele muda a
    cada tique, e guardar o texto de hoje não serve para achar a janela
    amanhã. Serve para AVISAR o trader na hora em que ele inclui a janela."""
    texto = _RE_DECORACAO.sub(" ", str(titulo or ""))
    for pedaco in texto.split():
        p = pedaco.strip(_ORNAMENTOS)
        if p and not re.search(r"[^\W\d_]", p, re.UNICODE):
            return True
    return False


def _tokens_obrigatorios(tokens):
    """As palavras que IDENTIFICAM a janela: as que têm dígito colado à letra.

    MGC1, MNQ1!, MESU6 — é o código do ativo. Casar sem ela seria trocar um
    gráfico pelo outro."""
    return {t for t in tokens if any(c.isdigit() for c in t)}


def melhor_janela_por_titulo(alvo, candidatos):
    """Qual dos títulos abertos é o que foi salvo? Devolve o ÍNDICE, ou None.

    None significa 'não tenho certeza' — e não ter certeza aqui é motivo para
    pular a janela e dizer isso, nunca para chutar."""
    alvo_txt = _RE_DECORACAO.sub(" ", str(alvo or "")).strip()
    lista = [str(c or "") for c in candidatos]
    if not alvo_txt or not lista:
        return None

    baixo = [c.strip().lower() for c in lista]
    a = alvo_txt.lower()
    for i, t in enumerate(baixo):                 # 1) igualzinho
        if t == a:
            return i
    # 2) o salvo cabe dentro do aberto — mas só se couber em UMA. Se o título
    #    guardado é pedaço de duas janelas abertas, ele não identifica nenhuma.
    dentro = [i for i, t in enumerate(baixo) if a in t]
    if len(dentro) == 1:
        return dentro[0]
    if len(dentro) > 1:
        return None

    tk_alvo = _tokens_estaveis(alvo_txt)
    if not tk_alvo:
        return None
    tks = [_tokens_estaveis(c) for c in lista]
    for i, t in enumerate(tks):                   # 3) mesmo esqueleto
        if t == tk_alvo:
            return i

    # 4) O que sobrou do título ainda identifica a janela?
    conj_alvo = set(tk_alvo)
    exigidos = _tokens_obrigatorios(conj_alvo)
    notas = []
    for i, t in enumerate(tks):
        conj = set(t)
        if not exigidos <= conj:
            continue                       # outro ativo: nem entra na disputa
        comuns = conj_alvo & conj
        if len(comuns) * 2 < len(conj_alvo):
            continue                       # coincidência solta, não é a janela
        nota = len(comuns) * 10 - abs(len(conj) - len(conj_alvo))
        notas.append((nota, i, frozenset(conj)))
    if not notas:
        return None
    notas.sort(key=lambda n: (-n[0], n[1]))
    if len(notas) > 1 and notas[1][0] == notas[0][0] and notas[1][2] != notas[0][2]:
        return None                        # duas janelas empatadas: não chuta
    return notas[0][1]



def _titulo_janela_com_timeout(hwnd, timeout_ms=250):
    """Titulo da janela sem travar numa janela que nao responde.

    GetWindowText manda WM_GETTEXT sincrono: se a janela alvo esta
    travada/minimizada sem responder, quem chama bloqueia para sempre
    (28/12 21:53, motor parado na janela Profit, tela branca).
    SendMessageTimeout desiste no prazo e devolve vazio.
    """
    if not (E_WINDOWS and PYWIN32_DISPONIVEL):
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        resultado = ctypes.c_ulong(0)
        ok = ctypes.windll.user32.SendMessageTimeoutW(
            int(hwnd), 0x000D, 512, buf, 0x0002, timeout_ms,
            ctypes.byref(resultado))
        return buf.value if ok else ""
    except Exception:
        return ""

def resolver_janela(nome_parcial):
    """(handle, título com que ele REALMENTE casou).

    O segundo valor existe para o log poder dizer com qual janela ficou quando
    o título salvo já mudou. A lista guardada NÃO é reescrita de propósito: o
    histórico de cada janela (cenário ativo, imagem anterior, preço anterior)
    é guardado sob o nome salvo, e trocar esse nome a cada tique jogaria fora
    a memória da janela toda volta do ciclo."""
    if not nome_parcial:
        return None, ""
    alvo = str(nome_parcial).strip()

    if E_WINDOWS:
        if not PYWIN32_DISPONIVEL:
            return None, ""
        abertas = []

        def callback(hwnd, _extra):
            if win32gui.IsWindowVisible(hwnd):
                titulo = _titulo_janela_com_timeout(hwnd)
                if titulo and titulo.strip():
                    abertas.append((hwnd, titulo))
            return True

        try:
            win32gui.EnumWindows(callback, None)
        except Exception:
            pass
        i = melhor_janela_por_titulo(alvo, [t for _h, t in abertas])
        return (abertas[i][0], abertas[i][1]) if i is not None else (None, "")

    # ABA DO CHROME (vale em qualquer sistema): o rótulo começa com o globo.
    if alvo.startswith(ROTULO_ABA):
        buscado = alvo[len(ROTULO_ABA):].strip()
        abas = abas_chrome()
        i = melhor_janela_por_titulo(buscado, [a["titulo"][:70] for a in abas])
        if i is None:
            return None, ""
        return _PREFIXO_CDP + abas[i]["id"], _rotulo_aba(abas[i])

    if E_MACOS:
        # O item de aviso não é janela: escolher ele não pode virar captura.
        if alvo.lower().startswith("(⚠"):
            return None, ""
        janelas = sorted(_janelas_macos(),
                         key=lambda j: (j["app"].lower(), j["y"], j["x"]))
        # SEM TÍTULO, O TAMANHO É O NOME. Quando falta a permissão de Gravação
        # de Tela o macOS devolve todas as janelas do Chrome com nome vazio, e
        # o programa as rotula "Google Chrome — janela 2 (1512x982)". Aí o
        # único traço que distingue uma da outra é a MEDIDA — por isso esta
        # comparação vem ANTES: pelo texto, as três seriam a mesma coisa.
        m = re.search(r"^(.*?)\s+—\s+janela\s+\d+\s+\((\d+)x(\d+)\)$",
                      alvo, re.I)
        if m:
            app_alvo = m.group(1).strip().lower()
            lg, at = int(m.group(2)), int(m.group(3))
            for j in janelas:
                if (j["app"].strip().lower() == app_alvo
                        and abs(j["largura"] - lg) <= 4
                        and abs(j["altura"] - at) <= 4):
                    return j["id"], j["titulo"]
            for j in janelas:                   # mesmo app, tamanho mudou
                if j["app"].strip().lower() == app_alvo:
                    return j["id"], j["titulo"]
        i = melhor_janela_por_titulo(alvo, [j["titulo"] for j in janelas])
        if i is not None:
            return janelas[i]["id"], janelas[i]["titulo"]
        # ÚLTIMO RECURSO: o nome do aplicativo. Só quando o título salvo NÃO
        # traz código de ativo e só quando existe UMA janela daquele programa —
        # com duas, cair no aplicativo seria escolher no par ou ímpar entre
        # dois gráficos diferentes.
        if not _tokens_obrigatorios(set(_tokens_estaveis(alvo))):
            alvo_baixo = alvo.lower()
            do_app = [j for j in janelas
                      if j["app"].strip().lower() in alvo_baixo]
            if len(do_app) == 1:
                return do_app[0]["id"], do_app[0]["titulo"]
        return None, ""

    return None, ""


def encontrar_janela(nome_parcial):
    """Handle da janela pelo título. Devolve None se não encontrar — e None
    aqui significa 'não achei', nunca 'pode seguir assim mesmo'."""
    return resolver_janela(nome_parcial)[0]


def janela_existe(handle):
    if handle is None:
        return False
    if isinstance(handle, str) and handle.startswith(_PREFIXO_CDP):
        alvo = handle[len(_PREFIXO_CDP):]
        return any(a["id"] == alvo for a in abas_chrome())
    if E_WINDOWS:
        try:
            return bool(win32gui.IsWindow(handle))
        except Exception:
            return False
    if E_MACOS:
        return any(j["id"] == handle for j in _janelas_macos(so_na_tela=False))
    return False


def titulo_da_janela(handle):
    """Titulo VIVO da janela agora, ou vazio. Sem foco, sem clique.

    O nome guardado na lista pode carregar o preco do momento em que a
    janela foi incluida. Quem prova preco vivo e o titulo de agora.
    """
    if handle is None or (isinstance(handle, str)
                           and handle.startswith(_PREFIXO_CDP)):
        return ""
    if E_WINDOWS and PYWIN32_DISPONIVEL:
        try:
            return _titulo_janela_com_timeout(handle)
        except Exception:
            return ""
    return ""


def preparar_janela(handle, restaurar_se_minimizada=True):
    """Deixa a janela em condição de ser capturada COM CONTEÚDO ATUAL, sem
    roubar o foco do trader.

    Windows: se estiver minimizada, restaura sem ativar (SW_SHOWNOACTIVATE) e
    empurra para o fundo da pilha; depois pede repintura.

    macOS: o sistema mantém o buffer da janela mesmo coberta, então janela
    visível não precisa de nada. Minimizada (no Dock) é outra história — o
    conteúdo deixa de existir. Aqui NÃO desminimizamos: fazer isso no Mac
    obriga a ativar o aplicativo, e ativar significa pular na frente do trader
    no meio do pregão. Devolvemos False e o ciclo é pulado com aviso — melhor
    perder um ciclo do que tomar a tela de quem está operando.
    """
    if handle is None:
        return False
    # Aba do Chrome nao precisa de preparo: o navegador desenha a pagina de
    # qualquer jeito, coberta ou nao.
    if isinstance(handle, str) and handle.startswith(_PREFIXO_CDP):
        return True

    if E_WINDOWS:
        if not PYWIN32_DISPONIVEL:
            return True
        # Minimizada: so restaura se Josevan permitiu no checkbox
        # 'Restaurar a janela se ela estiver minimizada (nao rouba o
        # foco)'. SW_SHOWNOACTIVATE + fundo da pilha: reaparece atras,
        # sem foco, sem pular na frente. Sem permissao, ciclo pulado.
        # Nunca RedrawWindow forcado (faz o Chrome pular).
        try:
            if win32gui.IsIconic(handle):
                if not restaurar_se_minimizada:
                    return False
                win32gui.ShowWindow(handle, 4)  # SW_SHOWNOACTIVATE
                try:
                    win32gui.SetWindowPos(
                        handle, 1, 0, 0, 0, 0,
                        0x0010 | 0x0002 | 0x0001)  # NOACTIVATE|NOMOVE|NOSIZE, HWND_BOTTOM=1
                except Exception:
                    pass
                return not win32gui.IsIconic(handle)
        except Exception:
            pass
        return True

    if E_MACOS:
        # No espaço de trabalho atual: captura direta, sem nenhuma ressalva.
        if handle in _ids_na_tela():
            return True
        # Fora do espaço atual: pode ser OUTRA ÁREA DE TRABALHO (o buffer da
        # janela costuma continuar válido, e o screencapture -l lê) ou
        # MINIMIZADA no Dock (aí não há pixel nenhum). Deixamos tentar: se
        # não der, capturar_janela() devolve None e quem chamou avisa — é
        # melhor tentar e falhar honestamente do que recusar de antemão uma
        # janela que estava perfeitamente capturável.
        return any(j["id"] == handle for j in _janelas_macos())

    return True


def _png_para_pil(caminho):
    if not PIL_DISPONIVEL:
        return None
    try:
        with Image.open(caminho) as im:
            return im.convert("RGB").copy()      # copy(): solta o arquivo
    except Exception:
        return None


def janela_minimizada(handle):
    """True só minimizada; coberta atrás de outra janela é capturável."""
    if E_WINDOWS and PYWIN32_DISPONIVEL:
        try:
            return bool(win32gui.IsIconic(int(handle)))
        except Exception:
            return False
    return False


def imagem_parece_preta_com_icone(imagem_pil):
    """Quadro preto com ícone claro: captura falhada, não é o gráfico."""
    try:
        cinza = imagem_pil.convert("L").resize((160, 90))
        pixels = list(cinza.getdata())
        if not pixels:
            return False
        pretos = sum(1 for v in pixels if v <= 12)
        claros = sum(1 for v in pixels if v >= 80)
        return (pretos / len(pixels) >= 0.82
                and claros / len(pixels) <= 0.08)
    except Exception:
        return False


def _capturar_janela_windows(handle):
    """PrintWindow mesmo coberta, sem foco, sem restaurar, sem clicar.

    Bitmap compatível com o DC da tela, flags 2, 0 e 3: rota provada com
    o Profit atrás do SMC em 28/12/2026. Minimizada devolve None.
    """
    import win32ui
    hwnd = int(handle)
    if win32gui.IsIconic(hwnd):
        return None
    x0, y0, x1, y1 = win32gui.GetWindowRect(hwnd)
    larg, alt = x1 - x0, y1 - y0
    if larg <= 0 or alt <= 0:
        return None
    for flags in (2, 0, 3):
        tela_dc = win32gui.GetDC(0)
        mdc = win32ui.CreateDCFromHandle(tela_dc)
        compativel = mdc.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        try:
            bitmap.CreateCompatibleBitmap(mdc, larg, alt)
            compativel.SelectObject(bitmap)
            if not ctypes.windll.user32.PrintWindow(
                    hwnd, compativel.GetSafeHdc(), flags):
                continue
            info = bitmap.GetInfo()
            dados = bitmap.GetBitmapBits(True)
            imagem = Image.frombuffer(
                "RGB", (info["bmWidth"], info["bmHeight"]), dados, "raw",
                "BGRX", 0, 1).copy()
            if imagem_parece_preta_com_icone(imagem):
                continue
            return imagem
        finally:
            try:
                win32gui.DeleteObject(bitmap.GetHandle())
            except Exception:
                pass
            compativel.DeleteDC()
            mdc.DeleteDC()
            win32gui.ReleaseDC(0, tela_dc)
    return None


def capturar_janela(handle):
    """Conteúdo da janela, SEM trazê-la para frente. Imagem PIL ou None.

    Windows: PrintWindow com PW_RENDERFULLCONTENT (necessário para conteúdo
    desenhado pela GPU, que é o caso de uma aba do Chrome).

    macOS: `screencapture -l <id>`, que lê o buffer da janela pelo Quartz.
    Funciona com a janela coberta por outras — que é exatamente o que o motor
    precisa para não interromper o trader a cada 5 minutos.
    """
    if handle is None:
        return None
    # ABA DO CHROME: pede a imagem ao proprio navegador. Sem permissao, sem
    # depender de a janela estar visivel.
    if isinstance(handle, str) and handle.startswith(_PREFIXO_CDP):
        return capturar_aba_cdp(handle[len(_PREFIXO_CDP):])

    if E_WINDOWS:
        if not (PYWIN32_DISPONIVEL and PIL_DISPONIVEL):
            return None
        # PrintWindow e sincrono contra a janela alvo: alvo travado
        # congela o motor inteiro. Prazo de 8 s em thread separada;
        # estourou, devolve None e o ciclo segue (a thread abandonada
        # e daemon e morre com o processo).
        import threading as _th
        _caixa = {}
        def _capturar():
            try:
                _caixa["img"] = _capturar_janela_windows(handle)
            except Exception:
                _caixa["img"] = None
        _t = _th.Thread(target=_capturar, daemon=True)
        _t.start()
        _t.join(timeout=8)
        return _caixa.get("img") if not _t.is_alive() else None

    if E_MACOS:
        return capturar_janela_macos(handle)[0]

    return None


# Motivos possíveis de a captura no macOS não sair. Cada um tem uma solução
# DIFERENTE, e é por isso que eles precisam ser distinguidos — tratar todos
# como "não consegui a imagem" foi o que fez o trader passar um dia inteiro
# mexendo na permissão enquanto o problema era outro.
FALHA_PERMISSAO = "permissao"
FALHA_OUTRA_AREA = "outra_area"
FALHA_MINIMIZADA = "minimizada"
FALHA_SCREENCAPTURE = "screencapture"
FALHA_IMAGEM_VAZIA = "imagem_vazia"


def _captura_quartz(handle):
    """A imagem da janela pedida DENTRO deste processo, sem subprocesso algum.

    POR QUE ESTA CAMADA EXISTE, E POR QUE ELA VEM PRIMEIRO
    ------------------------------------------------------
    A camada antiga chamava o programa /usr/sbin/screencapture. Isso é UM
    PROCESSO SEPARADO — e no macOS a permissão de Gravação de Tela não é
    concedida a um nome de produto, é concedida ao processo RESPONSÁVEL, lido
    do núcleo. Um binário do sistema disparado por nós pode ser atribuído a um
    responsável diferente do nosso e ser recusado com a permissão do
    aplicativo intacta. Aqui a imagem é pedida pela MESMA API que o
    screencapture usa por baixo (CGWindowListCreateImage), só que dentro do
    processo que tem a permissão. É uma peça a menos no caminho e uma classe
    inteira de recusa a menos.

    E é muito mais barato. O caminho antigo pagava, A CADA CAPTURA: fork+exec
    do binário, codificação PNG, escrita no disco, leitura de volta, decodifi-
    cação e remoção do arquivo. Aqui os pixels vêm direto da memória do
    servidor de janelas para o PIL. Some o disco inteiro do caminho crítico.

    NÃO É UM BINÁRIO EM SWIFT — e isso é de propósito. Um wrapper em Swift
    chamaria exatamente esta função da mesma biblioteca do sistema, e traria
    junto: um artefato compilado para assinar, uma arquitetura a mais para
    empacotar (Intel e Apple Silicon) e MAIS um processo separado, que é
    justamente o problema que esta camada elimina. O PyObjC dá o acesso
    direto; o Swift daria o mesmo acesso com um processo no meio.
    """
    if not (QUARTZ_DISPONIVEL and PIL_DISPONIVEL):
        return None
    try:
        numero = int(handle)
    except (TypeError, ValueError):
        return None
    try:
        cg = Quartz.CGWindowListCreateImage(
            Quartz.CGRectNull,
            Quartz.kCGWindowListOptionIncludingWindow,
            numero,
            Quartz.kCGWindowImageBoundsIgnoreFraming
            | Quartz.kCGWindowImageNominalResolution)
        if cg is None:
            return None
        largura = int(Quartz.CGImageGetWidth(cg))
        altura = int(Quartz.CGImageGetHeight(cg))
        if largura <= 0 or altura <= 0:
            return None
        dados = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(cg))
        if dados is None:
            return None
        # O Quartz devolve BGRA e as linhas podem vir MAIS LARGAS que a
        # imagem (alinhamento de memória). Passar o passo de linha ao PIL é
        # o que evita a imagem sair enviesada em diagonal.
        passo = int(Quartz.CGImageGetBytesPerRow(cg))
        img = Image.frombuffer("RGBA", (largura, altura), bytes(dados),
                               "raw", "BGRA", passo, 1)
        return img.convert("RGB")
    except Exception:
        return None


def capturar_janela_macos(handle):
    """(imagem, motivo). `motivo` é "" quando deu certo.

    POR QUE ESTA FUNÇÃO EXISTE, E O QUE EU TINHA ERRADO
    ----------------------------------------------------
    28/08. O trader passou o dia mexendo na permissão de Gravação de Tela
    porque a única coisa que o programa sabia dizer era "não consegui uma
    imagem desta janela". Eu apontei a permissão duas vezes, e as duas vezes
    o conserto não resolveu — porque a permissão não era o problema.

    O log dizia, em TODA linha, e eu não li:

        🔗 Janela 'Profit  [outra área de trabalho]' fixada (handle 95)
        📸 Capturando 'Profit  [outra área de trabalho]'...
        ⚠️ não consegui uma imagem atual de 'Profit  [outra área de trabalho]'

    "[outra área de trabalho]" quer dizer que a janela está em OUTRO ESPAÇO
    do Mission Control — e uma janela em tela cheia no macOS vira um espaço
    só dela, que foi exatamente o caso da foto que ele mandou: o Profit
    ocupando a tela inteira.

    E ISSO NÃO É PERMISSÃO. O macOS não mantém os pixels de uma janela que
    está noutro espaço; o compositor descarta o conteúdo de quem não está
    sendo mostrado. Com Gravação de Tela concedida, negada, ou assinada com
    a Developer ID da Apple, o resultado é o mesmo: não há o que capturar.

    A solução não é uma permissão — é tirar o Profit da tela cheia e deixá-lo
    na MESMA área de trabalho do programa. Ele pode ficar atrás de outras
    janelas; o que não pode é estar noutro espaço.
    """
    if not E_MACOS:
        return None, ""
    # 1) A PERMISSÃO. Pergunta direta ao sistema, sem deduzir.
    if permissao_de_tela_ok() is False:
        return None, FALHA_PERMISSAO

    # 2) TENTAR. Duas camadas, da mais direta para a mais indireta.
    #
    # A ORDEM IMPORTA E O "TENTAR ANTES DE CULPAR" TAMBÉM. A primeira versão
    # desta função recusava de saída quando a janela estava noutro espaço, sem
    # tentar. Isso troca um diagnóstico errado por outro: há caso em que o
    # servidor de janelas AINDA tem o conteúdo guardado e a imagem sai. Um
    # programa que se recusa a tentar não pode afirmar que não dava.
    img = _captura_quartz(handle)
    if img is not None:
        return img, ""

    erro = ""
    png_ilegivel = False
    destino = os.path.join(tempfile.gettempdir(),
                           f"smc_captura_{int(time.time()*1000)}.png")
    try:
        # -x  sem o som de câmera (o trader não quer "click" a cada ciclo)
        # -o  sem a sombra da janela (borda inútil que só ocupa pixel)
        # -l  captura ESTA janela, mesmo atrás de outras
        ok, _saida, erro = _rodar(
            ["screencapture", "-x", "-o", "-l", str(handle), destino],
            timeout=20, com_erro=True)
        if ok and os.path.exists(destino):
            img = _png_para_pil(destino)
            if img is not None:
                return img, ""
            # O macOS ESCREVEU o arquivo e ele não abre. Isso não é espaço de
            # trabalho nem permissão — é disco ou PIL, e merece nome próprio.
            png_ilegivel = True
    finally:
        try:
            os.remove(destino)
        except Exception:
            pass

    # 3) SÓ AGORA, DEPOIS DE TER TENTADO, DIZER POR QUÊ.
    # O STDERR do screencapture — que durante todo este tempo ia para o lixo.
    baixo = (erro or "").lower()
    if "not authorized" in baixo or "permission" in baixo:
        return None, FALHA_PERMISSAO
    if png_ilegivel:
        return None, FALHA_IMAGEM_VAZIA
    # O ESPAÇO. Esta é a explicação que faltava, e ela vem depois da tentativa.
    try:
        atual = _ids_na_tela()
    except Exception:
        atual = set()
    try:
        numero = int(handle)
    except (TypeError, ValueError):
        numero = None
    if atual and numero is not None and numero not in atual:
        return None, FALHA_OUTRA_AREA
    if erro and erro.strip():
        return None, erro.strip()
    return None, FALHA_SCREENCAPTURE


def porque_a_captura_falhou(handle, rotulo=""):
    """O motivo EM PORTUGUÊS, com a solução junto. Texto vazio = sem falha.

    Cada motivo tem uma saída diferente, e dizer a errada custa o dia de quem
    está do outro lado."""
    if isinstance(handle, str) and handle.startswith(_PREFIXO_CDP):
        return ("A aba do Chrome não respondeu ao pedido de imagem. Feche e "
                "reabra o Chrome de depuração pelo botão da aba Motor.")
    if E_WINDOWS:
        nome = f"'{rotulo}'" if rotulo else "essa janela"
        try:
            if janela_minimizada(handle):
                return (f"{nome} está MINIMIZADA: janela coberta atrás do "
                        "SMC eu capturo sem trazer para frente, mas "
                        "minimizada o Windows não desenha. Restaure a "
                        "janela, ela pode continuar atrás do SMC.")
            if capturar_janela(handle) is None:
                return (f"PrintWindow de {nome} não devolveu o conteúdo "
                        "mesmo coberta. Não precisa trazer para frente; "
                        "confira se não está minimizada.")
        except Exception:
            return ""
        return ""
    if not E_MACOS:
        return ""
    _img, motivo = capturar_janela_macos(handle)
    nome = f"'{rotulo}'" if rotulo else "essa janela"
    if not motivo:
        return ""
    if motivo == FALHA_OUTRA_AREA:
        return (
            f"{nome} ESTÁ EM OUTRA ÁREA DE TRABALHO (ou em TELA CHEIA, que no "
            "macOS vira uma área de trabalho só dela). O sistema não guarda a "
            "imagem de uma janela que não está sendo mostrada — não há pixel "
            "nenhum para eu ler, e NENHUMA permissão muda isso.\n"
            "COMO RESOLVER: tire o programa da tela cheia (o botão verde, ou "
            "Ctrl+Cmd+F) e deixe a janela na MESMA área de trabalho do SMC "
            "Quant Pro. Ela pode ficar ATRÁS de outras janelas — isso eu leio "
            "sem problema. O que não dá é ela estar noutro espaço.")
    if motivo == FALHA_PERMISSAO:
        return ("Falta a permissão de GRAVAÇÃO DE TELA para o processo que "
                "está rodando.\n" + como_liberar_gravacao_de_tela())
    if motivo == FALHA_IMAGEM_VAZIA:
        return (f"O sistema devolveu um arquivo de imagem inválido para "
                f"{nome}. Costuma ser disco cheio na pasta temporária.")
    if motivo == FALHA_SCREENCAPTURE:
        return (f"O comando screencapture do macOS falhou ao ler {nome} e não "
                "disse por quê.")
    # Quando o macOS explicou, a explicação DELE vale mais que a minha.
    return f"O macOS recusou a captura de {nome}: {motivo}"


def capturar_regiao_da_tela(handle):
    """(a aba do Chrome nao tem plano C: a captura por CDP ja e o conteudo
    exato da pagina, entao nao ha "recorte de tela" que melhore isso)"""
    """Plano C: recorta a região da TELA onde a janela está.
    Devolve (imagem, houve_sobreposicao). A limitação é conhecida e declarada:
    se outra janela estiver por cima, o recorte pega a de cima — por isso só é
    usado quando a captura direta devolve quadro velho.
    """
    if handle is None or not PIL_DISPONIVEL:
        return None, False
    if isinstance(handle, str) and handle.startswith(_PREFIXO_CDP):
        return capturar_aba_cdp(handle[len(_PREFIXO_CDP):]), False

    if E_WINDOWS:
        if not PYWIN32_DISPONIVEL:
            return None, False
        try:
            left, top, right, bottom = win32gui.GetWindowRect(handle)
            if right - left <= 0 or bottom - top <= 0:
                return None, False
            centro = ((left + right) // 2, (top + bottom) // 2)
            sobreposto = True
            try:
                hwnd_ponto = win32gui.WindowFromPoint(centro)
                raiz = ctypes.windll.user32.GetAncestor(hwnd_ponto, 2)   # GA_ROOT
                sobreposto = (raiz != handle)
            except Exception:
                pass
            return ImageGrab.grab(bbox=(left, top, right, bottom)), sobreposto
        except Exception:
            return None, False

    if E_MACOS:
        alvo = next((j for j in _janelas_macos() if j["id"] == handle), None)
        if not alvo:
            return None, False
        # JANELA NOUTRA ÁREA DE TRABALHO: RECUSAR, NUNCA RECORTAR.
        #
        # Este era o pior defeito dos dois. `_janelas_macos()` enxerga TODAS as
        # janelas, inclusive as de outros espaços, e traz as coordenadas delas.
        # Mas `screencapture -R x,y,l,a` recorta um RETÂNGULO DA TELA QUE ESTÁ
        # SENDO MOSTRADA AGORA. Com o Profit em tela cheia noutro espaço, o
        # recorte devolvia — sem erro nenhum, com aparência de sucesso — o
        # pedaço do que estivesse na tela atual naquelas coordenadas, e o motor
        # registrava "✅ Recuperado via recorte de tela (conteúdo atual)" e
        # mandava aquilo para a IA analisar como se fosse o gráfico dele.
        #
        # Imagem errada analisada como certa é a única classe de erro que
        # custa dinheiro de verdade: gera sinal, e o sinal vira ordem. Devolver
        # `sobreposto=True` faz todos os chamadores descartarem a imagem, que é
        # o comportamento correto — perder o ciclo é barato, operar o gráfico
        # de outra pessoa não é.
        # (o conjunto vazio significa "não consegui perguntar", e aí não dá
        # para acusar ninguém de estar noutro espaço)
        try:
            _na_tela = _ids_na_tela()
        except Exception:
            _na_tela = set()
        if _na_tela and alvo["id"] not in _na_tela:
            return None, True
        # Sobreposição no macOS: a lista do Quartz vem de frente para trás.
        # Se alguma janela ANTES da nossa cruza a mesma área, há algo por cima.
        sobreposto = False
        for j in _janelas_macos():
            if j["id"] == handle:
                break
            if not (j["x"] + j["largura"] <= alvo["x"] or
                    alvo["x"] + alvo["largura"] <= j["x"] or
                    j["y"] + j["altura"] <= alvo["y"] or
                    alvo["y"] + alvo["altura"] <= j["y"]):
                sobreposto = True
                break
        destino = os.path.join(tempfile.gettempdir(),
                               f"smc_regiao_{int(time.time()*1000)}.png")
        try:
            regiao = f'{alvo["x"]},{alvo["y"]},{alvo["largura"]},{alvo["altura"]}'
            ok, _ = _rodar(["screencapture", "-x", "-R", regiao, destino], timeout=20)
            if not ok or not os.path.exists(destino):
                return None, sobreposto
            return _png_para_pil(destino), sobreposto
        finally:
            try:
                os.remove(destino)
            except Exception:
                pass

    return None, False


def capturar_tela_inteira():
    """A tela toda. Usado quando não há janela escolhida."""
    if not PIL_DISPONIVEL:
        return None
    if E_MACOS:
        destino = os.path.join(tempfile.gettempdir(),
                               f"smc_tela_{int(time.time()*1000)}.png")
        try:
            ok, _ = _rodar(["screencapture", "-x", destino], timeout=20)
            if ok and os.path.exists(destino):
                return _png_para_pil(destino)
            return None
        finally:
            try:
                os.remove(destino)
            except Exception:
                pass
    try:
        return ImageGrab.grab()
    except Exception:
        return None


# ====================================================================
# 3b. LER O TEXTO QUE ESTÁ NA IMAGEM  (OCR — 100% local, sem chave, sem rede)
# ====================================================================
# POR QUE ISTO EXISTE, E POR QUE É A CORREÇÃO CERTA:
#
# A legenda de dados de um gráfico é TEXTO IMPRESSO — "VWAP 7769.56", em pixels
# nítidos, fonte digital, alto contraste. Ler isso é trabalho de OCR, e OCR
# resolve com precisão perto de 100%. Foi por não existir esta camada que o
# trabalho caiu num modelo de linguagem, que leu 7752.34 onde estava escrito
# 7769.56 — porque um LLM não LÊ o pixel, ele PREVÊ o texto mais provável. Ele
# nunca vai dizer "não sei"; ele vai completar. Era a ferramenta errada.
#
# E OCR não precisa de chave, de internet nem de cota. Os dois sistemas já
# trazem um motor de OCR embutido, de graça:
#   • macOS  → framework Vision (VNRecognizeTextRequest), desde o Catalina.
#   • Windows→ Windows.Media.Ocr, desde o Windows 10.
# O Tesseract entra só como terceira opção, para quem já o tiver instalado.
VISION_DISPONIVEL = False
try:                                    # macOS: Vision + Quartz de imagem
    if E_MACOS:
        import Vision as _Vision
        import Quartz as _QuartzImg
        VISION_DISPONIVEL = True
except Exception:
    VISION_DISPONIVEL = False


def motor_de_ocr():
    """Qual motor de OCR está de pé nesta máquina, para o app poder DIZER.

    Devolve (nome, disponivel). Um recurso que falha calado é pior que um
    recurso ausente: o trader precisa saber se a leitura exata está ligada."""
    if E_MACOS and VISION_DISPONIVEL:
        return ("Vision (nativo do macOS)", True)
    if E_WINDOWS:
        try:
            import winrt.windows.media.ocr  # noqa: F401
            return ("Windows.Media.Ocr (nativo do Windows)", True)
        except Exception:
            pass
    try:
        import pytesseract                  # noqa: F401
        import shutil
        if shutil.which("tesseract"):
            return ("Tesseract", True)
    except Exception:
        pass
    faltando = ("pyobjc-framework-Vision" if E_MACOS else
                "winrt-Windows.Media.Ocr" if E_WINDOWS else "pytesseract")
    return (f"nenhum (instale {faltando})", False)


def _ocr_macos(caminho):
    """Vision do macOS. Preciso e rápido — e não sai da máquina."""
    url = _QuartzImg.CFURLCreateFromFileSystemRepresentation(
        None, caminho.encode("utf-8"), len(caminho.encode("utf-8")), False)
    fonte = _QuartzImg.CGImageSourceCreateWithURL(url, None)
    if not fonte:
        return ""
    imagem = _QuartzImg.CGImageSourceCreateImageAtIndex(fonte, 0, None)
    if not imagem:
        return ""
    linhas = []

    def recolher(requisicao, erro):
        if erro:
            return
        for obs in (requisicao.results() or []):
            candidatos = obs.topCandidates_(1)
            if candidatos and len(candidatos):
                linhas.append(str(candidatos[0].string()))

    pedido = _Vision.VNRecognizeTextRequest.alloc().initWithCompletionHandler_(
        recolher)
    # ACCURATE, não FAST: o que se lê aqui vira decisão de dinheiro, e a
    # diferença de tempo entre os dois é de milissegundos numa legenda.
    try:
        pedido.setRecognitionLevel_(_Vision.VNRequestTextRecognitionLevelAccurate)
        pedido.setUsesLanguageCorrection_(False)   # 7769.56 não é palavra
    except Exception:
        pass
    manipulador = _Vision.VNImageRequestHandler.alloc()\
        .initWithCGImage_options_(imagem, None)
    manipulador.performRequests_error_([pedido], None)
    return "\n".join(linhas)


def _ocr_windows(caminho):
    """Windows.Media.Ocr — o motor que já vem no sistema."""
    import asyncio
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.storage import StorageFile, FileAccessMode

    async def ler():
        arquivo = await StorageFile.get_file_from_path_async(caminho)
        fluxo = await arquivo.open_async(FileAccessMode.READ)
        decodificador = await BitmapDecoder.create_async(fluxo)
        bitmap = await decodificador.get_software_bitmap_async()
        motor = OcrEngine.try_create_from_user_profile_languages()
        if motor is None:
            return ""
        resultado = await motor.recognize_async(bitmap)
        return "\n".join(l.text for l in resultado.lines)

    return asyncio.run(asyncio.wait_for(ler(), timeout=10))


def ler_texto_da_imagem(caminho):
    """TODO o texto visível na imagem, uma linha por linha reconhecida.

    Devolve "" quando não há motor de OCR ou a leitura falha — e "" aqui
    significa 'não li', nunca 'não tem nada escrito'. Quem chama precisa
    tratar os dois casos como coisas diferentes, que é a regra anti-invenção
    aplicada a este nível."""
    if not caminho or not os.path.exists(caminho):
        return ""
    try:
        if E_MACOS and VISION_DISPONIVEL:
            return _ocr_macos(caminho)
    except Exception:
        pass
    try:
        if E_WINDOWS:
            return _ocr_windows(caminho)
    except Exception:
        pass
    try:
        import pytesseract
        from PIL import Image as _Img
        return pytesseract.image_to_string(_Img.open(caminho))
    except Exception:
        return ""


# ====================================================================
# 4. SOM DO ALERTA
# ====================================================================
_SONS_MACOS = ("/System/Library/Sounds/Ping.aiff",
               "/System/Library/Sounds/Submarine.aiff",
               "/System/Library/Sounds/Glass.aiff")


def bipe():
    """Bipe curto do alerta. Nunca derruba nada se o som falhar."""
    try:
        if E_WINDOWS:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
            return True
        if E_MACOS:
            som = next((s for s in _SONS_MACOS if os.path.exists(s)), None)
            if som:
                subprocess.Popen(["afplay", som])
                return True
            subprocess.Popen(["osascript", "-e", "beep"])
            return True
    except Exception:
        pass
    return False


# ====================================================================
# 4b. VOZ DA TIGER
# ====================================================================
# NO WINDOWS o pyttsx3 usa SAPI5 e funciona bem em thread — fica como está.
#
# NO macOS ele usa NSSpeechSynthesizer, que exige o run loop do Cocoa rodando
# na thread principal. A TIGER fala a partir de uma thread de trabalho, então
# ali o pyttsx3 ou trava ou não emite som. Além disso, a busca de voz do app
# procurava "brazil"/"portugu" NO NOME da voz — e no Mac as vozes de português
# se chamam "Luciana", "Joana", "Catarina": nenhuma casaria, e a TIGER sairia
# falando inglês.
#
# Por isso, no macOS a fala usa o comando `say` do próprio sistema: é nativo,
# aceita voz e velocidade, e — o que mais importa aqui — é um processo que dá
# para MATAR na hora quando o trader manda calar a boca no meio do pregão.
VOZ_NATIVA = E_MACOS

_VOZES_PT_MACOS = ("Luciana", "Joana", "Catarina", "Raquel", "Felipe")


def analisar_lista_de_vozes(saida):
    """Transforma a saída crua de `say -v ?` em [(nome, idioma, exemplo)].

    Separada para poder ser testada com a saída de um Mac de verdade, sem
    precisar de um Mac. O formato tem armadilhas: nomes com espaço e
    parênteses ("Eddy (English (UK))"), e o macOS moderno às vezes escreve o
    idioma com hífen (pt-BR) em vez de sublinhado (pt_BR). Só aceitar o
    sublinhado descartaria vozes existentes em silêncio — e silêncio aqui
    aparece como 'não tem outras vozes disponíveis'."""
    vozes = []
    for linha in (saida or "").splitlines():
        m = re.match(r"^(.+?)\s{2,}([A-Za-z]{2,3}[-_][A-Za-z]{2,4})\s*#\s*(.*)$",
                     linha)
        if not m:
            continue
        vozes.append((m.group(1).strip(), m.group(2).replace("-", "_"),
                      m.group(3).strip()))
    return vozes


VOZES_NEURAIS_JARVIS = [
    ("Jarvis Neural (Brasil - Antonio)", "pt-BR-AntonioNeural", "pt_BR (Neural)", "Olá Josevan, sistema Jarvis e TIGER 2.0 online."),
    ("Jarvis Neural (Executivo - Fabio)", "pt-BR-FabioNeural", "pt_BR (Neural)", "Olá Josevan, telemetria e ordens da mesa prontas."),
    ("Jarvis Neural (Feminina - Francisca)", "pt-BR-FranciscaNeural", "pt_BR (Neural)", "Olá Josevan, acompanhamento de mercado ativo."),
    ("Jarvis Original (UK - Ryan)", "en-GB-RyanNeural", "en_GB (Neural)", "Hello sir, Jarvis neural engine online."),
    ("Jarvis Original (UK - Thomas)", "en-GB-ThomasNeural", "en_GB (Neural)", "Hello sir, all systems nominal."),
]

def sintetizar_e_tocar_neural(texto, voz_id="pt-BR-AntonioNeural"):
    """Sintetiza via Edge-TTS e executa reprodução de áudio neural."""
    try:
        import asyncio, tempfile
        import edge_tts
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
            caminho_mp3 = f.name

        async def _gerar():
            com = edge_tts.Communicate(str(texto), voz_id)
            await com.save(caminho_mp3)

        asyncio.run(_gerar())
        if os.path.exists(caminho_mp3) and os.path.getsize(caminho_mp3) > 100:
            if E_MACOS:
                return subprocess.Popen(["afplay", caminho_mp3], **_sem_console())
            else:
                return subprocess.Popen(["powershell", "-c", f'(New-Object Media.SoundPlayer "{caminho_mp3}").PlaySync();'], **_sem_console())
    except Exception:
        pass
    return None

def vozes_disponiveis(so_portugues=False):
    """TODAS as vozes disponíveis: Vozes Neurais do Jarvis em primeiro lugar,
    seguidas pelas vozes nativas de português e do sistema."""
    vozes_saida = []
    
    # 1. Vozes Neurais Jarvis de Alta Fidelidade (Sempre no topo)
    for rotulo, voz_id, idioma, exemplo in VOZES_NEURAIS_JARVIS:
        if so_portugues and not idioma.lower().startswith("pt"):
            continue
        vozes_saida.append((rotulo, idioma, exemplo))

    # 2. Vozes nativas do sistema macOS (say -v ?)
    if E_MACOS:
        ok, saida = _rodar(["say", "-v", "?"], timeout=8)
        if ok and saida:
            vozes_mac = analisar_lista_de_vozes(saida)
            # Prioriza Daniel, Eddy, Luciana e vozes PT
            def _ordem(v):
                n = v[0].lower()
                idioma = v[1].lower()
                if "daniel" in n:
                    return (-2, idioma, n)
                if "eddy" in n or "luciana" in n or "reed" in n or "rocko" in n:
                    return (-1, idioma, n)
                return (0 if idioma.startswith("pt_br") else (1 if idioma.startswith("pt") else 2), idioma, n)
            
            vozes_mac_ordenadas = sorted(vozes_mac, key=_ordem)
            for v in vozes_mac_ordenadas:
                if so_portugues and not v[1].lower().startswith("pt"):
                    continue
                vozes_saida.append(v)

    return vozes_saida


def abrir_ajustes_de_voz():
    """Abre o painel do macOS onde se BAIXAM mais vozes."""
    if not E_MACOS:
        return False
    for alvo in ("x-apple.systempreferences:com.apple.preference.universalaccess"
                 "?SpeakableItems",
                 "x-apple.systempreferences:com.apple.preference.universalaccess"):
        try:
            r = subprocess.run(["open", alvo], timeout=8, **_sem_console())
            if r.returncode == 0:
                return True
        except Exception:
            continue
    return False


def voz_escolhida_ou_melhor(preferida=None):
    """A voz que o trader escolheu ou Jarvis Neural padrão."""
    if preferida:
        for rotulo, voz_id, _i, _e in VOZES_NEURAIS_JARVIS:
            if rotulo.lower() == str(preferida).lower() or voz_id.lower() == str(preferida).lower():
                return rotulo
        if E_MACOS:
            for nome, _i, _e in vozes_disponiveis():
                if nome.lower() == str(preferida).lower():
                    return nome
    return "Jarvis Neural (Brasil - Antonio)"


def experimentar_voz(nome, velocidade=165, texto=None):
    """Fala UMA frase com a voz escolhida, para ele ouvir antes de decidir."""
    frase = texto or ("Josevan, sistema Jarvis e TIGER 2.0 online e operacional na sua mesa.")
    
    # 1. Checa se é voz Neural do Jarvis
    for rotulo, voz_id, _i, _e in VOZES_NEURAIS_JARVIS:
        if rotulo.lower() == str(nome).lower() or voz_id.lower() == str(nome).lower():
            p = sintetizar_e_tocar_neural(frase, voz_id)
            if p:
                return True

    # 2. Fallback para voz nativa do macOS
    if E_MACOS:
        try:
            subprocess.Popen(
                ["say", "-r", str(int(max(90, min(velocidade, 320)))),
                 "-v", str(nome), "--", frase], **_sem_console())
            return True
        except Exception:
            return False
    return False


def voz_portugues_macos():
    """Nome da melhor voz instalada."""
    return "Jarvis Neural (Brasil - Antonio)"


def falar_nativo(texto, palavras_por_minuto=165, voz_preferida=None):
    """Fala pelo motor Neural Jarvis ou pelo sistema e devolve o processo."""
    if not texto:
        return None
        
    voz = str(voz_preferida or "").strip()
    # 1. Tenta sintetizar com voz Neural Jarvis
    for rotulo, voz_id, _i, _e in VOZES_NEURAIS_JARVIS:
        if rotulo.lower() == voz.lower() or voz_id.lower() == voz.lower():
            p = sintetizar_e_tocar_neural(texto, voz_id)
            if p:
                return p
                
    # Se nenhuma voz foi escolhida ou Jarvis padrão
    if not voz or "jarvis neural" in voz.lower():
        p = sintetizar_e_tocar_neural(texto, "pt-BR-AntonioNeural")
        if p:
            return p

    # 2. Fallback para macOS say
    if E_MACOS:
        args = ["say", "-r", str(int(max(90, min(palavras_por_minuto, 320))))]
        if voz and not voz.startswith("Jarvis Neural"):
            args += ["-v", voz]
        try:
            return subprocess.Popen(args + ["--", str(texto)], **_sem_console())
        except Exception:
            return None
    return None


# ====================================================================
# 5. CHROME (automação da corretora por CDP)
# ====================================================================
def caminhos_chrome():
    """Onde procurar o Chrome, na ordem. O Mac M2 roda o Chrome universal
    instalado em /Applications; o Chromium e o Edge servem de reserva porque
    falam o mesmo protocolo CDP."""
    if E_WINDOWS:
        return [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.join(os.environ.get("LOCALAPPDATA", ""),
                         r"Google\Chrome\Application\chrome.exe"),
        ]
    if E_MACOS:
        casa = os.path.expanduser("~")
        return [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            os.path.join(casa, "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
    return ["/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"]


def nome_do_navegador():
    return "Google Chrome" if not E_WINDOWS else "chrome.exe"


# ====================================================================
# 5b. NODE / NPM — o PATH do Finder não é o PATH do terminal
# ====================================================================
# ARMADILHA CLÁSSICA DO macOS: um aplicativo aberto pelo FINDER (duplo clique)
# NÃO herda o PATH do seu shell. Ele recebe um PATH mínimo do launchd, sem
# /opt/homebrew/bin e sem /usr/local/bin. Resultado: o trader instala o Node
# pelo Homebrew, digita `node -v` no terminal e funciona — mas o programa jura
# que o Node não existe e o motor não sobe. No terminal funciona, no ícone não.
#
# Aqui o PATH é completado com os lugares onde o Node realmente mora no Mac,
# ANTES de qualquer tentativa de subir o motor.
_PASTAS_BIN_MACOS = (
    "/opt/homebrew/bin",        # Homebrew no Apple Silicon (M1/M2/M3) - o padrão do M2
    "/usr/local/bin",           # Homebrew no Intel e instalador oficial do nodejs.org
    "/opt/local/bin",           # MacPorts
    os.path.expanduser("~/.nvm/versions/node"),   # nvm (tratado abaixo)
    os.path.expanduser("~/.volta/bin"),
    os.path.expanduser("~/n/bin"),
)


def _pastas_nvm():
    """O nvm guarda cada versão numa pasta própria; devolve os bin/ existentes,
    da versão mais recente para a mais antiga."""
    raiz = os.path.expanduser("~/.nvm/versions/node")
    if not os.path.isdir(raiz):
        return []
    try:
        versoes = sorted(os.listdir(raiz), reverse=True)
    except Exception:
        return []
    return [os.path.join(raiz, v, "bin") for v in versoes
            if os.path.isdir(os.path.join(raiz, v, "bin"))]


_PASTAS_BIN_WINDOWS = (
    # O instalador oficial do nodejs.org poe aqui, para todos os usuarios.
    os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "nodejs"),
    os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "nodejs"),
    # Instalacao so para o usuario atual, e os gerenciadores de versao.
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "nodejs"),
    os.path.join(os.environ.get("APPDATA", ""), "npm"),
    os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "nodejs", "bin"),
    r"C:\nodejs",
)


def garantir_path_do_sistema():
    """Completa o PATH do processo com as pastas de binários do Mac.
    Idempotente: chamar várias vezes não duplica nada. Devolve o que foi
    acrescentado, para o log poder dizer exatamente o que mudou."""
    # NO WINDOWS TAMBEM, e a falta disto apareceu na mao de um cliente.
    #
    # 25/08: ele autorizou a instalacao do Node durante o setup, ela rodou, e
    # o programa continuou dizendo "Node.js nao encontrado" no painel. O
    # motivo e o mesmo que ja resolvemos para o Python no instalador: o PATH
    # e lido quando o PROCESSO NASCE. O instalador do Node acrescenta a pasta
    # ao PATH do sistema, mas nenhuma janela ja aberta -- nem o Explorer que
    # lancou o programa -- enxerga a mudanca ate ser reiniciada.
    #
    # A funcao `caminho_node` logo abaixo ja dizia a regra certa no proprio
    # comentario: "nao achei no PATH nao e a mesma coisa que nao esta
    # instalado". So que a busca em lugares conhecidos existia SO para o Mac.
    atual = os.environ.get("PATH", "").split(os.pathsep)
    if E_WINDOWS:
        acrescentados = []
        for pasta in _PASTAS_BIN_WINDOWS:
            if pasta and os.path.isdir(pasta) and pasta not in atual:
                atual.append(pasta)
                acrescentados.append(pasta)
        if acrescentados:
            os.environ["PATH"] = os.pathsep.join(atual)
        return acrescentados
    if not E_MACOS:
        return []
    acrescentados = []
    candidatas = [p for p in _PASTAS_BIN_MACOS if not p.endswith("versions/node")]
    candidatas += _pastas_nvm()
    for pasta in candidatas:
        if pasta and os.path.isdir(pasta) and pasta not in atual:
            atual.insert(0, pasta)
            acrescentados.append(pasta)
    if acrescentados:
        os.environ["PATH"] = os.pathsep.join(atual)
    return acrescentados


def caminho_node():
    """Caminho completo do node, ou None. Procura no PATH já completado e,
    se não achar, nos lugares conhecidos — porque 'não achei no PATH' não é a
    mesma coisa que 'não está instalado'."""
    garantir_path_do_sistema()
    import shutil
    achado = shutil.which("node")
    if achado:
        return achado
    if E_MACOS:
        for pasta in list(_PASTAS_BIN_MACOS) + _pastas_nvm():
            alvo = os.path.join(pasta, "node")
            if os.path.isfile(alvo) and os.access(alvo, os.X_OK):
                return alvo
    if E_WINDOWS:
        # A METADE QUE FALTAVA. O comentario desta funcao sempre disse que
        # "nao achei no PATH" nao e "nao esta instalado" -- mas a busca em
        # lugares conhecidos so existia para o Mac. Um cliente autorizou a
        # instalacao do Node, ela funcionou, e o painel continuou dizendo que
        # nao havia Node: o processo tinha nascido antes da mudanca de PATH.
        for pasta in _PASTAS_BIN_WINDOWS:
            if not pasta:
                continue
            alvo = os.path.join(pasta, "node.exe")
            if os.path.isfile(alvo):
                return alvo
    return None


def comando_npm():
    """No Windows o npm é um .cmd e precisa de shell; no macOS é executável."""
    if E_WINDOWS:
        return "npm.cmd"
    garantir_path_do_sistema()
    import shutil
    return shutil.which("npm") or "npm"


# ====================================================================
# INSTALAÇÃO ASSISTIDA — o app instala, em vez de mandar o trader instalar
# ====================================================================
# POR QUE ISTO EXISTE: "baixe em nodejs.org, escolha o instalador ARM64, rode,
# feche e abra o programa" é um passo a passo que o trader executa uma vez, com
# você por perto. O cliente dele executa sozinho, erra o instalador, baixa o
# x86 num Apple Silicon, e a conclusão vira "o programa não funciona".
#
# Aqui o app faz o trabalho: descobre o instalador CERTO para esta máquina,
# baixa, roda e CONFERE se ficou de pé. Cada passo é reportado — instalação
# silenciosa que falha calada é pior que instrução escrita.
#
# UMA COISA NÃO MUDA: nada é instalado sem o trader mandar. O botão é dele.
_ARM = (PLATAFORMA_MAQUINA := __import__("platform").machine().lower()) in (
    "arm64", "aarch64")


def _baixar_arquivo(url, destino, ao_progredir=None, timeout=60):
    """Baixa mostrando progresso. Devolve (ok, mensagem).

    Sem barra de progresso, um download de 1 GB parece um programa travado — e
    o trader fecha o app no meio."""
    import urllib.request
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resposta:
            total = int(resposta.headers.get("Content-Length") or 0)
            baixado = 0
            with open(destino, "wb") as f:
                while True:
                    pedaco = resposta.read(1024 * 256)
                    if not pedaco:
                        break
                    f.write(pedaco)
                    baixado += len(pedaco)
                    if ao_progredir:
                        ao_progredir(baixado, total)
        if os.path.getsize(destino) < 1024:
            return False, "o arquivo baixado veio vazio ou truncado"
        return True, destino
    except Exception as e:
        return False, str(e)


def onde_esta(programa):
    """Caminho completo do executável, procurando ALÉM do PATH herdado.

    No macOS, aberto pelo Finder, o PATH não traz /opt/homebrew/bin nem
    /usr/local/bin — e o app dizia 'não encontrado' com o programa instalado e
    funcionando no Terminal. Este era o defeito do Node; a IA local herda a
    solução em vez de repetir o erro."""
    import shutil
    achado = shutil.which(programa)
    if achado:
        return achado
    extras = (["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin",
               os.path.expanduser("~/.ollama/bin"),
               "/Applications/Ollama.app/Contents/Resources"]
              if not E_WINDOWS else
              [os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama"),
               os.path.expandvars(r"%ProgramFiles%\Ollama"),
               os.path.expandvars(r"%ProgramFiles%\nodejs")])
    nomes = [programa] + ([programa + ".exe"] if E_WINDOWS else [])
    for pasta in extras:
        for nome in nomes:
            caminho = os.path.join(pasta, nome)
            if os.path.exists(caminho):
                return caminho
    return None


def url_do_instalador(qual):
    """O instalador CERTO para ESTA máquina. Devolve (url, nome) ou (None, motivo).

    Escolher o instalador é onde o cliente erra sozinho: baixar o x86 num
    Apple Silicon instala e funciona MAL, o que é pior que não instalar."""
    if qual == "ollama":
        if E_MACOS:
            return ("https://ollama.com/download/Ollama-darwin.zip",
                    "Ollama-darwin.zip")
        if E_WINDOWS:
            return ("https://ollama.com/download/OllamaSetup.exe",
                    "OllamaSetup.exe")
        return (None, "Linux: use  curl -fsSL https://ollama.com/install.sh | sh")
    if qual == "node":
        # A versão LTS muda; este endereço redireciona sempre para a atual.
        if E_MACOS:
            arq = "node-lts.pkg"
            return (f"https://nodejs.org/dist/latest-v22.x/node-v22.14.0-{'arm64' if _ARM else 'x64'}.pkg",
                    arq)
        if E_WINDOWS:
            return ("https://nodejs.org/dist/latest-v22.x/node-v22.14.0-x64.msi",
                    "node-lts.msi")
        return (None, "Linux: instale o Node pelo gerenciador da sua distribuição")
    return (None, f"não sei instalar '{qual}'")


def instalar_pacote(qual, arquivo, log=print):
    """Roda o instalador baixado. Devolve (ok, mensagem).

    NÃO instala em silêncio absoluto: no macOS o .pkg pede a senha de
    administrador, e é isso que o trader espera ver. Esconder o pedido de
    senha para 'ficar bonito' faria a instalação falhar sem explicação."""
    if E_MACOS:
        if arquivo.endswith(".zip"):
            # O Ollama do Mac vem como .app dentro de um zip: descompacta em
            # /Applications, que é onde o macOS espera encontrar aplicativo.
            ok, saida = _rodar(["ditto", "-x", "-k", arquivo, "/Applications"],
                               timeout=300)
            if not ok:
                return False, f"não consegui descompactar: {saida[:200]}"
            return True, "/Applications/Ollama.app"
        if arquivo.endswith(".pkg"):
            log("🔐 O macOS vai pedir a sua senha de administrador — é o "
                "instalador oficial, e é normal.")
            ok, saida = _rodar(
                ["osascript", "-e",
                 f'do shell script "installer -pkg {arquivo} -target /" '
                 'with administrator privileges'], timeout=600)
            return ok, (saida[:200] or "instalado")
    if E_WINDOWS:
        if arquivo.endswith(".exe"):
            ok, saida = _rodar([arquivo, "/SILENT"], timeout=900)
            return ok, (saida[:200] or "instalado")
        if arquivo.endswith(".msi"):
            ok, saida = _rodar(["msiexec", "/i", arquivo, "/qb"], timeout=900)
            return ok, (saida[:200] or "instalado")
    return False, f"não sei instalar o arquivo '{os.path.basename(arquivo)}'"


def porta_responde(porta, host="127.0.0.1", timeout=1.0):
    """Alguém está ouvindo nesta porta? É o teste mais barato de 'está no ar'."""
    import socket
    try:
        with socket.create_connection((host, porta), timeout=timeout):
            return True
    except Exception:
        return False


def subir_servico_ia_local(exe=None):
    """Sobe o servidor da IA local em segundo plano. Devolve (ok, mensagem).

    INSTALADO NÃO É O MESMO QUE RODANDO — foi essa confusão que produziu o
    'Motor no ar' sobre um processo já morto na v2.19. Aqui a função só
    DISPARA; quem confere se subiu é quem chamou, olhando a porta."""
    exe = exe or onde_esta("ollama")
    if not exe:
        return False, "não achei o executável da IA local"
    try:
        if E_MACOS and exe.endswith(".app"):
            return _rodar(["open", "-a", exe], timeout=20)
        subprocess.Popen([exe, "serve"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         **_sem_console())
        return True, "serviço disparado"
    except Exception as e:
        return False, str(e)


def baixar_modelo_ia_local(exe, modelo, log=print, timeout=3600):
    """Traz o modelo para a máquina, reportando o progresso linha a linha.

    Um download de vários GB sem nenhum sinal de vida é indistinguível de um
    programa travado — e o trader fecha o app no meio, corrompendo o download.
    """
    exe = exe or onde_esta("ollama")
    if not exe:
        return False, "não achei o executável da IA local"
    if E_MACOS and exe.endswith(".app"):
        interno = os.path.join(exe, "Contents", "Resources", "ollama")
        exe = interno if os.path.exists(interno) else "ollama"
    try:
        p = subprocess.Popen([exe, "pull", modelo],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, bufsize=1, **_sem_console())
        ultimo = ""
        for linha in p.stdout:
            linha = linha.strip()
            # O `pull` reescreve a mesma linha de porcentagem centenas de
            # vezes. Só o que MUDA vira log — senão o Registro fica ilegível.
            marca = linha[:24]
            if linha and marca != ultimo:
                ultimo = marca
                log(f"   {linha[:110]}")
        p.wait(timeout=timeout)
        return (p.returncode == 0), ("modelo pronto" if p.returncode == 0
                                     else f"o download terminou com erro {p.returncode}")
    except Exception as e:
        return False, str(e)


def como_instalar_node():
    """Instrução certa para ESTE sistema — nada de mandar o usuário do Mac
    baixar um .exe."""
    if E_MACOS:
        return ("Instale o Node.js no Mac com UM destes:\n"
                "  • Homebrew (recomendado):  brew install node\n"
                "  • Ou baixe o instalador .pkg para Apple Silicon (ARM64) "
                "em https://nodejs.org\n"
                "Depois FECHE e ABRA o SMC Quant Pro de novo.")
    return ("Instale o Node.js em https://nodejs.org (versão LTS) e reabra o "
            "SMC Quant Pro.")


def _pids_na_porta(porta):
    """PIDs escutando numa porta TCP. Lista vazia quando não dá para saber —
    e não saber NUNCA é tratado como 'está livre'."""
    pids = []
    try:
        if E_WINDOWS:
            saida = subprocess.run(
                ["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True,
                timeout=8, **opcoes_subprocess()).stdout
            for linha in saida.splitlines():
                partes = linha.split()
                if len(partes) < 5 or partes[3].upper() != "LISTENING":
                    continue
                # A porta é o trecho DEPOIS do último ':' — comparar com
                # endswith(":3939") casaria também um ":33939", e aí o app
                # mataria o processo errado.
                local = partes[1].rsplit(":", 1)
                if len(local) == 2 and local[1] == str(porta):
                    try:
                        pids.append(int(partes[4]))
                    except ValueError:
                        continue
        else:
            saida = subprocess.run(
                ["lsof", "-ti", f":{porta}", "-sTCP:LISTEN"],
                capture_output=True, text=True, timeout=8).stdout
            pids = [int(p) for p in saida.split() if p.strip().isdigit()]
    except Exception:
        return []
    return sorted(set(pids))


def _nome_do_processo(pid):
    """Nome do executável de um PID. String vazia quando não dá para ler."""
    try:
        if E_WINDOWS:
            saida = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"],
                capture_output=True, text=True, timeout=8,
                **opcoes_subprocess()).stdout
            partes = saida.strip().strip('"').split('","')
            return partes[0] if partes and partes[0] else ""
        return subprocess.run(["ps", "-p", str(pid), "-o", "comm="],
                              capture_output=True, text=True,
                              timeout=8).stdout.strip()
    except Exception:
        return ""


def liberar_porta(porta=3939, so_processos=("node",)):
    """Mata o processo ÓRFÃO que ficou segurando a porta do motor.

    POR QUE ISTO EXISTE: o motor é um processo Node que o PRÓPRIO programa
    sobe. Quando o app é fechado à força (ou o Mac derruba o processo filho),
    esse Node fica de pé segurando a porta 3939, e a partir daí todo LIGAR
    MOTOR morre com EADDRINUSE. A versão anterior mandava o trader abrir o
    Terminal e digitar `lsof -ti :3939 | xargs kill -9` — ou seja, passava para
    ele a limpeza do lixo que o programa deixou. Agora o programa limpa.

    SEGURANÇA: só mata processo cujo nome bate com `so_processos` (por padrão,
    'node'). Se a porta estiver ocupada por outra coisa, NÃO mata nada e
    devolve o que encontrou, para o app dizer a verdade em vez de agir no
    escuro. Devolve (mortos, recusados) — duas listas de (pid, nome).
    """
    mortos, recusados = [], []
    for pid in _pids_na_porta(porta):
        if pid == os.getpid():
            continue
        nome = _nome_do_processo(pid)
        alvo = nome.lower()
        if not any(p in alvo for p in so_processos):
            recusados.append((pid, nome or "desconhecido"))
            continue
        try:
            if E_WINDOWS:
                r = subprocess.run(["taskkill", "/PID", str(pid), "/F"],
                                   capture_output=True, timeout=8,
                                   **opcoes_subprocess())
                # Replay 20/12: o órfão PID 7204 seguia vivo e o log dizia
                # "encerrei". Só é morto quem o taskkill confirmou.
                if r.returncode != 0:
                    recusados.append((pid, nome))
                    continue
            else:
                os.kill(pid, signal.SIGKILL)
            mortos.append((pid, nome))
        except Exception:
            recusados.append((pid, nome or "desconhecido"))
    if mortos:
        # Espera a porta SOLTAR de verdade (até 5 s), não um sono fixo:
        # declarar livre com o socket ainda preso fazia o motor novo nascer
        # com EADDRINUSE e o log dizer erro e sucesso ao mesmo tempo.
        limite = time.time() + 5
        while time.time() < limite and _pids_na_porta(porta):
            time.sleep(0.25)
        restantes = _pids_na_porta(porta)
        if restantes:
            for pid, nome in list(mortos):
                if pid in restantes:
                    mortos.remove((pid, nome))
                    recusados.append((pid, nome))
    return mortos, recusados


def como_matar_processo_travado(porta=3939):
    """Texto de socorro quando a porta do motor está ocupada — com o comando
    REAL de cada sistema."""
    if E_MACOS:
        return (f"Já existe um processo segurando a porta {porta}. No Terminal:\n"
                f"    lsof -ti :{porta} | xargs kill -9\n"
                "Depois tente LIGAR MOTOR de novo.")
    return (f"Já existe um 'node.exe' órfão segurando a porta {porta}. Abra o "
            "Gerenciador de Tarefas, finalize todo processo 'node.exe' e tente "
            "LIGAR MOTOR de novo.")


def nome_do_executavel():
    """Como o programa se chama no disco, para as mensagens de erro."""
    return "SMC_Quant_Pro.exe" if E_WINDOWS else "SMC Quant Pro.app"


# ====================================================================
# 6. DIAGNÓSTICO — para o trader saber o que está valendo na máquina dele
# ====================================================================
def diagnostico_janelas():
    """Despejo CRU do que o sistema está reportando, para quando a janela
    esperada não aparece na lista. Sem interpretação: o que vier, vai."""
    if not E_MACOS:
        return "\n".join(listar_janelas()[:40]) or "(nenhuma janela)"
    if not QUARTZ_DISPONIVEL:
        return ("Quartz (pyobjc) NÃO está instalado — sem ele o macOS não me "
                "deixa enxergar janela nenhuma. Rode o INSTALAR_MAC.command.")
    todas = _janelas_macos()
    na_tela = _ids_na_tela()
    abas = abas_chrome(forcar=True)
    pids = _pids_de_aplicativos()
    linhas = [f"Janelas encontradas: {len(todas)}  "
              f"(no espaço de trabalho atual: {len(na_tela)})",
              "Titulos por Acessibilidade (System Events): " + (
                  "ok" if _CACHE_AX.get("ok") else
                  "NAO autorizado - sem isto os titulos podem vir vazios"),
              "Filtro de aplicativos: " + (
                  f"AppKit ({len(pids)} apps com ícone no Dock)" if pids is not None
                  else "AppKit AUSENTE — usando lista de nomes de sistema"),
              f"Permissão de Gravação de Tela: "
              + ("concedida" if permissao_de_tela_ok() else "NÃO concedida"),
              ""]
    for j in sorted(todas, key=lambda x: (x["app"].lower(), x["y"], x["x"])):
        linhas.append(
            f"  [{j['id']:>6}] {j['app']}"
            + (f" · \"{j['nome']}\""
               + (" [via Acessibilidade]" if j.get("origem_titulo") else "")
               if j["nome"] else "  (SEM TÍTULO — nem Quartz nem Acessibilidade)")
            + f"  {j['largura']}x{j['altura']} em ({j['x']},{j['y']})"
            + ("" if j.get("do_dock", True) else "  [sem ícone no Dock]")
            + ("" if j.get("na_tela") else "  ← outra área de trabalho"))
    if not todas:
        linhas.append("  (nenhuma — algo está bloqueando o acesso às janelas)")

    # O QUE FOI JOGADO FORA. Esta seção existe por causa de 28/08: o Profit
    # estava aberto, em tela cheia, e não aparecia no seletor. O diagnóstico
    # mostrava as janelas que SOBRARAM — nunca as descartadas — e por isso não
    # havia como saber qual filtro tinha comido a janela. Uma lista que só
    # mostra o que passou não diagnostica ausência: para achar o que sumiu é
    # preciso ver o que foi descartado, e o motivo.
    if _DESCARTADAS:
        linhas.append("")
        linhas.append(f"DESCARTADAS ({len(_DESCARTADAS)}) — se a janela que "
                      "você procura está aqui, é este filtro que precisa "
                      "mudar:")
        for d in _DESCARTADAS[:40]:
            linhas.append(f"  ✗ {d['app']} (pid {d['pid']}) "
                          f"{d['largura']}x{d['altura']} camada {d['camada']}"
                          f" — {d['motivo']}")
        if len(_DESCARTADAS) > 40:
            linhas.append(f"  … e mais {len(_DESCARTADAS) - 40}.")
    # AS ABAS DO CHROME são o caminho que não depende de permissão nenhuma.
    # Se elas estão aqui, o problema de título/captura está resolvido para a
    # corretora, independentemente do que o macOS libere ou deixe de liberar.
    linhas.append("")
    if abas:
        linhas.append(f"ABAS DO CHROME (porta {PORTA_CDP_PADRAO}) — "
                      "estas capturam SEM permissão do macOS:")
        for a in abas:
            linhas.append(f"  🌐 \"{a['titulo']}\"  ({a['url'][:60]})")
    else:
        linhas.append(f"ABAS DO CHROME: nenhuma. Não há Chrome com a porta "
                      f"{PORTA_CDP_PADRAO} aberta — use o botão do programa "
                      "para abrir a corretora, e a janela dela passa a "
                      "aparecer aqui pelo nome, sem depender de permissão.")
    return "\n".join(linhas)


def permissao_de_tela_ok():
    """No macOS, responde se a permissão de Gravação de Tela está concedida.

    COMO DÁ PARA SABER SEM CHUTAR: sem a permissão, o macOS entrega a lista de
    janelas sem o campo de título. Se existe pelo menos uma janela DE OUTRO
    PROCESSO com título legível, a permissão está valendo. Devolve None quando
    a pergunta não se aplica (Windows) — None é "não se aplica", não é "não".

    "DE OUTRO PROCESSO", E ISSO É O CONSERTO DE 28/08.
    ---------------------------------------------------
    Ele já tinha marcado o SMC Quant Pro nos Ajustes e a ferramenta continuava
    dizendo que faltava permissão. No MESMO log, duas linhas se contradiziam:

        🖥️ Gravação de Tela: NÃO concedida        (banner do arranque)
           Permissão de Gravação de Tela: concedida (diagnóstico, minutos depois)

    A comparação era por NOME DE EXECUTÁVEL: `basename(sys.executable)` dá
    "python-smc", e o macOS reporta a janela dele como aplicativo "Python".
    "python-smc" não está contido em "python", então a PRÓPRIA janela do
    programa passava no teste de "é de outro aplicativo" — e o título da
    própria janela é legível SEMPRE, com permissão ou sem.

    Ou seja: o programa podia declarar "concedida" só de enxergar a si mesmo.
    E, no arranque, quando a janela dele ainda não tinha título, declarava
    "NÃO concedida". A resposta oscilava com o momento, não com a permissão —
    e ele levava a culpa por uma coisa que já tinha feito certo.

    PID não tem esse problema: o do processo é o do processo.
    """
    if not E_MACOS:
        return None
    if not QUARTZ_DISPONIVEL:
        return False
    # PERGUNTAR AO macOS, EM VEZ DE DEDUZIR PELOS TÍTULOS.
    #
    # `CGPreflightScreenCaptureAccess` existe desde o Catalina e responde
    # exatamente esta pergunta, para ESTE processo, sem abrir caixa nenhuma.
    # A dedução pelos títulos ficou como reserva — ela erra em dois sentidos:
    # o Acessibilidade também devolve título (e é outra permissão), e a
    # própria janela do programa é sempre legível. Foi assim que, em 28/08,
    # o banner e o diagnóstico se contradisseram no mesmo log.
    preflight = getattr(Quartz, "CGPreflightScreenCaptureAccess", None)
    if callable(preflight):
        try:
            return bool(preflight())
        except Exception:
            pass
    meu_pid = os.getpid()
    for j in _janelas_macos():
        if j["nome"] and j.get("pid") != meu_pid:
            return True
    return False


def pedir_permissao_de_tela():
    """Faz o macOS ABRIR a caixa de Gravação de Tela para ESTE processo.

    Devolve True se já estava concedida, False se não. A caixa só aparece uma
    vez por processo; depois disso o macOS ignora o pedido em silêncio, e é
    por isso que existe o texto de socorro em `como_liberar_gravacao_de_tela`.
    """
    if not E_MACOS or not QUARTZ_DISPONIVEL:
        return None
    pedir = getattr(Quartz, "CGRequestScreenCaptureAccess", None)
    if not callable(pedir):
        return permissao_de_tela_ok()
    try:
        return bool(pedir())
    except Exception:
        return permissao_de_tela_ok()


def como_liberar_gravacao_de_tela():
    """O passo a passo — INCLUINDO o caso em que a linha JÁ está marcada.

    28/08. Ele mandou a foto dos Ajustes com "SMC Quant Pro" LIGADO e o
    programa continuava dizendo que faltava permissão. As duas coisas eram
    verdade, e a explicação é do macOS, não dele:

    O aplicativo NÃO É ASSINADO (`codesign_identity=None` no empacotamento).
    Sem assinatura, o macOS identifica o programa pelo conteúdo do binário —
    e a cada versão nova o binário muda. Para o sistema, a versão nova é
    OUTRO programa, que nunca foi autorizado. Só que a linha antiga CONTINUA
    NA LISTA, com o mesmo nome e ainda marcada. A tela mostra concedida; o
    núcleo nega. Não há como o programa "consertar" isso de dentro: quem
    guarda a autorização é o sistema.

    O que resolve é REMOVER a linha velha e deixar o macOS perguntar de novo.
    É por isso que o passo do sinal de menos vem primeiro aqui: mandar
    "marque a caixinha" para quem já marcou é mandar repetir o que não
    funcionou, e foi exatamente o laço em que ele ficou preso.
    """
    app, caminho = quem_precisa_da_permissao()
    return (
        "COMO LIBERAR A GRAVAÇÃO DE TELA (macOS)\n"
        "\n"
        "SE 'SMC Quant Pro' JÁ APARECE MARCADO NA LISTA, comece por aqui — a\n"
        "autorização está velha, presa à versão ANTERIOR do programa:\n"
        "  1. Ajustes do Sistema → Privacidade e Segurança → Gravação de Tela\n"
        "  2. Clique na linha 'SMC Quant Pro' e depois no botão  −  (menos)\n"
        "     para REMOVÊ-LA. Marcar de novo não adianta: a linha é a velha.\n"
        "  3. Feche o programa e abra de novo.\n"
        "  4. Quando a caixa 'deseja gravar a tela' aparecer, clique em\n"
        "     'Abrir Ajustes do Sistema' e LIGUE a linha nova que surgir.\n"
        "\n"
        "SE ELA NÃO APARECE NA LISTA:\n"
        "  1. Use o botão 'Ver o que o motor vê' — ele faz o macOS perguntar.\n"
        "  2. Ligue a linha que aparecer.\n"
        "\n"
        f"O PROCESSO QUE O macOS VÊ RODANDO É: {app}\n"
        + (f"  ({caminho})\n" if caminho else "")
        + "\n"
        "POR QUE ISSO ACONTECE A CADA ATUALIZAÇÃO: o aplicativo não é\n"
        "assinado por uma identidade de desenvolvedor da Apple. Sem ela, o\n"
        "macOS reconhece o programa pelo conteúdo do arquivo — que muda a\n"
        "cada versão — e trata a versão nova como um programa diferente,\n"
        "sem autorização. A linha antiga fica na lista mesmo assim.\n"
        "\n"
        "ENQUANTO ISSO NÃO ESTIVER RESOLVIDO: as abas do Chrome continuam\n"
        "sendo lidas normalmente — elas são capturadas pelo próprio navegador\n"
        "e não dependem desta permissão. O que fica de fora é janela de\n"
        "aplicativo: Profit, MetaTrader, TradingView de mesa.")


def diagnostico():
    """Linhas curtas sobre o estado da plataforma. Só fatos verificados."""
    linhas = [f"Sistema: {NOME_SISTEMA} ({sys.platform})",
              f"Python: {sys.version.split()[0]}",
              f"Pasta de dados: {pasta_dados()}",
              f"Chave da API: {onde_fica_o_segredo()}"]
    if E_WINDOWS:
        linhas.append(f"pywin32: {'ok' if PYWIN32_DISPONIVEL else 'AUSENTE — captura de janela indisponível'}")
    if E_MACOS:
        linhas.append(f"Quartz (pyobjc): {'ok' if QUARTZ_DISPONIVEL else 'AUSENTE — instale pyobjc-framework-Quartz'}")
        perm = permissao_de_tela_ok()
        # O NOME QUE O macOS VAI LISTAR NOS AJUSTES. Ele disse "está tudo
        # autorizado no Mac" e o programa continuava reclamando: pode estar
        # autorizado para o aplicativo ERRADO. O macOS concede ao processo
        # responsável, não ao nome do produto — quem abre pelo Terminal marca
        # o Terminal, quem abre o .app marca o .app. Sem esta linha ele fica
        # procurando "SMC Quant Pro" numa lista onde talvez nem exista.
        app, caminho = quem_precisa_da_permissao()
        linhas.append("Gravação de Tela: " + (
            "concedida" if perm else
            "NÃO concedida — os títulos das janelas vêm vazios e a captura "
            "pelo sistema sai preta (abas do Chrome NÃO dependem disto)"))
        linhas.append(f"Autorize ESTE processo: {app}  ({caminho})")
        ok_sc, _ = _rodar(["which", "screencapture"], timeout=5)
        linhas.append(f"screencapture: {'ok' if ok_sc else 'AUSENTE (inesperado no macOS)'}")
    janelas = listar_janelas()
    linhas.append(f"Janelas visíveis encontradas: {len(janelas)}")
    return "\n".join(linhas)


if __name__ == "__main__":
    print(diagnostico())
    print("\nJanelas:")
    for t in listar_janelas()[:20]:
        print("  -", t)
