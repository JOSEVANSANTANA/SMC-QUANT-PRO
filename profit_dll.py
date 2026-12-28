"""Adaptador nativo ProfitDLL (Nelogica) para o SMC Quant Pro.

Python externo, Windows 64 bits, ctypes com WinDLL (stdcall). Implementa
somente a API moderna de roteamento documentada pela Nelogica:

- DLLInitializeLogin / DLLFinalize, estados de conexão por callback;
- SetOrderCallback, SetTradingMessageResultCallback,
  SetAssetPositionListCallback e callback de conta da inicialização;
- SendOrder (retorno Int64 = LocalOrderID), SendCancelOrderV2,
  GetOrderDetails, GetAccountCount/GetAccounts e GetPositionV2.

Regras que este modulo não quebra:
- callback da DLL nunca chama função da DLL nem envia ordem: ele copia
  primitivos e enfileira para o gerenciador (profit_envio), que processa
  em outra thread. GetOrderDetails/GetPositionV2 sao chamados pelo
  gerenciador, fora do callback;
- segredo (chave de ativação, usuário, senha de login e senha de
  roteamento) entra por callable em memoria, na hora do uso, e nunca e
  gravado em log, config ou registro por este modulo;
- sem DLL presente, sem login completo ou fora do Windows, nada envia:
  as excecoes abaixo dizem exatamente o que falta;
- retorno sincrono negativo e rejeição da DLL antes da corretora;
  exceção/timeout durante SendOrder e resultado DESCONHECIDO, nunca
  "não enviou": quem chama não pode reenviar as cegas.
"""
from __future__ import annotations

import ctypes
import os
import threading
import time
from ctypes import (POINTER, Structure, byref, c_double, c_int, c_int64,
                    c_ubyte, c_uint, c_ushort, c_void_p, c_wchar_p)

try:  # Windows: stdcall. Fora do Windows so define tipos (teste/compile).
    from ctypes import WINFUNCTYPE as _FUNCTYPE
except Exception:  # pragma: no cover - macOS/Linux
    from ctypes import CFUNCTYPE as _FUNCTYPE

# --- constantes oficiais (Nelogica, guia ProfitDLL) -------------------
CONNECTION_STATE_LOGIN = 0
CONNECTION_STATE_ROTEAMENTO = 1
CONNECTION_STATE_MARKET_DATA = 2
CONNECTION_STATE_MARKET_LOGIN = 3
LOGIN_CONNECTED = 0
ROTEAMENTO_CONNECTED = 2
ROTEAMENTO_BROKER_CONNECTED = 5
MARKET_CONNECTED = 4
CONNECTION_ACTIVATE_VALID = 0

ORDER_MARKET = 1
ORDER_LIMIT = 2
ORDER_STOP_LIMIT = 4
SIDE_BUY = 1
SIDE_SELL = 2
POSITION_DAY_TRADE = 1
POSITION_CONSOLIDATED = 2

STATUS_ORDEM = {
    0: "nova", 1: "parcial", 2: "executada", 3: "encerrada_dia",
    4: "cancelada", 5: "substituida", 6: "cancelamento_pendente",
    7: "disparada", 8: "rejeitada", 9: "suspensa",
    10: "aguardando_aceite", 11: "calculada", 12: "expirada",
    13: "aceita_leilao", 14: "modificacao_pendente",
    15: "parcial_cancelada", 16: "recebida", 17: "parcial_expirada",
    18: "parcial_rejeitada", 200: "desconhecida",
    201: "criada_roteamento", 202: "enviada_corretora",
    203: "criada_cliente", 204: "nao_criada",
    205: "cancelada_admin", 206: "atraso_gateway", 207: "agendada",
}
STATUS_TERMINAIS = {
    "executada", "encerrada_dia", "cancelada", "rejeitada", "expirada",
    "parcial_cancelada", "parcial_expirada", "parcial_rejeitada",
    "nao_criada", "cancelada_admin",
}
# Codigos de resultado de mensagem que sao rejeição definitiva da
# mensagem (não confundir com status final da ordem: reconcilia depois).
MENSAGEM_REJEITADA = {1, 3, 5, 7, 9, 11, 12, 24}
MENSAGEM_ACEITA = 10
MENSAGEM_DESCONHECIDA = 200

EXPORTS_OBRIGATORIOS = (
    "DLLInitializeLogin", "DLLFinalize", "SendOrder",
    "SendCancelOrderV2", "GetOrderDetails", "GetAccountCount",
    "GetAccounts", "GetPositionV2", "SetOrderCallback",
    "SetTradingMessageResultCallback",
)


class ProfitDLLError(RuntimeError):
    pass


class DLLAusente(ProfitDLLError):
    pass


class ConexaoProfitErro(ProfitDLLError):
    pass


class EnvioRejeitadoSync(ProfitDLLError):
    """DLL devolveu codigo negativo: ordem não saiu da DLL."""

    def __init__(self, codigo):
        super().__init__(f"ProfitDLL rejeitou antes da corretora "
                         f"(codigo {codigo})")
        self.codigo = codigo


class ResultadoDesconhecido(ProfitDLLError):
    """SendOrder/cancelamento sem resultado confiável. NUNCA reenviar."""


# --- estruturas nativas (layout do manual ProfitDLL) ------------------
class TSystemTime(Structure):
    _fields_ = [(n, c_ushort) for n in (
        "wYear", "wMonth", "wDayOfWeek", "wDay", "wHour", "wMinute",
        "wSecond", "wMilliseconds")]


class TConnectorAccountIdentifier(Structure):
    _fields_ = [("Version", c_ubyte), ("BrokerID", c_int),
                ("AccountID", c_wchar_p), ("SubAccountID", c_wchar_p),
                ("Reserved", c_int64)]


class TConnectorAccountIdentifierOut(Structure):
    _fields_ = [("Version", c_ubyte), ("BrokerID", c_int),
                ("AccountID", c_wchar_p), ("AccountIDLength", c_int),
                ("SubAccountID", c_wchar_p),
                ("SubAccountIDLength", c_int), ("Reserved", c_int64)]


class TConnectorAssetIdentifier(Structure):
    _fields_ = [("Version", c_ubyte), ("Ticker", c_wchar_p),
                ("Exchange", c_wchar_p), ("FeedType", c_ubyte)]


class TConnectorAssetIdentifierOut(Structure):
    _fields_ = [("Version", c_ubyte), ("Ticker", c_wchar_p),
                ("TickerLength", c_int), ("Exchange", c_wchar_p),
                ("ExchangeLength", c_int), ("FeedType", c_ubyte)]


class TConnectorOrderIdentifier(Structure):
    _fields_ = [("Version", c_ubyte), ("LocalOrderID", c_int64),
                ("ClOrderID", c_wchar_p)]


class TConnectorSendOrder(Structure):
    _fields_ = [("Version", c_ubyte),
                ("AccountID", TConnectorAccountIdentifier),
                ("AssetID", TConnectorAssetIdentifier),
                ("Password", c_wchar_p), ("OrderType", c_ubyte),
                ("OrderSide", c_ubyte), ("Price", c_double),
                ("StopPrice", c_double), ("Quantity", c_int64),
                ("MessageID", c_int64)]


class TConnectorCancelOrder(Structure):
    _fields_ = [("Version", c_ubyte),
                ("AccountID", TConnectorAccountIdentifier),
                ("OrderID", TConnectorOrderIdentifier),
                ("Password", c_wchar_p), ("MessageID", c_int64)]


class TConnectorOrderOut(Structure):
    _fields_ = [("Version", c_ubyte),
                ("OrderID", TConnectorOrderIdentifier),
                ("AccountID", TConnectorAccountIdentifierOut),
                ("AssetID", TConnectorAssetIdentifierOut),
                ("Quantity", c_int64), ("TradedQuantity", c_int64),
                ("LeavesQuantity", c_int64), ("Price", c_double),
                ("StopPrice", c_double), ("AveragePrice", c_double),
                ("OrderSide", c_ubyte), ("OrderType", c_ubyte),
                ("OrderStatus", c_ubyte), ("ValidityType", c_ubyte),
                ("Date", TSystemTime), ("LastUpdate", TSystemTime),
                ("CloseDate", TSystemTime), ("ValidityDate", TSystemTime),
                ("TextMessage", c_wchar_p), ("TextMessageLength", c_int),
                ("EventID", c_int64)]


class TConnectorTradingMessageResult(Structure):
    _fields_ = [("Version", c_ubyte), ("BrokerID", c_int),
                ("OrderID", TConnectorOrderIdentifier),
                ("MessageID", c_int64), ("ResultCode", c_ubyte),
                ("Message", c_wchar_p), ("MessageLength", c_int)]


class TConnectorTradingAccountPosition(Structure):
    _fields_ = [("Version", c_ubyte),
                ("AccountID", TConnectorAccountIdentifier),
                ("AssetID", TConnectorAssetIdentifier),
                ("OpenQuantity", c_int64),
                ("OpenAveragePrice", c_double), ("OpenSide", c_ubyte),
                ("DailyAverageSellPrice", c_double),
                ("DailySellQuantity", c_int64),
                ("DailyAverageBuyPrice", c_double),
                ("DailyBuyQuantity", c_int64),
                ("DailyQuantityD1", c_int64),
                ("DailyQuantityD2", c_int64),
                ("DailyQuantityD3", c_int64),
                ("DailyQuantityBlocked", c_int64),
                ("DailyQuantityPending", c_int64),
                ("DailyQuantityAlloc", c_int64),
                ("DailyQuantityProvision", c_int64),
                ("DailyQuantity", c_int64),
                ("DailyQuantityAvailable", c_int64),
                ("PositionType", c_ubyte), ("EventID", c_int64)]


# --- tipos de callback -------------------------------------------------
TStateCallback = _FUNCTYPE(None, c_int, c_int)
TAccountCallback = _FUNCTYPE(None, c_int, c_wchar_p, c_wchar_p, c_wchar_p)
TConnectorOrderCallback = _FUNCTYPE(None, TConnectorOrderIdentifier)
TConnectorTradingMessageResultCallback = _FUNCTYPE(
    None, POINTER(TConnectorTradingMessageResult))
TConnectorAssetPositionListCallback = _FUNCTYPE(
    None, TConnectorAccountIdentifier, TConnectorAssetIdentifier, c_int64)


def _buffer_texto(tamanho=256):
    return ctypes.create_unicode_buffer(tamanho)


def _apontar(campo_dono, nome, buffer):
    setattr(campo_dono, nome, ctypes.cast(buffer, c_wchar_p))
    return buffer


def dll_presente(caminho):
    return bool(caminho) and os.path.isfile(str(caminho))


class ProfitDLLNativa:
    """Transporte real. `dll_obj` injetavel e a DLL falsa dos testes."""

    def __init__(self, cfg, segredos=None, log=None, dll_obj=None):
        self.cfg = dict(cfg or {})
        self._segredos = segredos or (lambda: {})
        self.log = log or (lambda *_a: None)
        self._dll = dll_obj
        self._dll_injetada = dll_obj is not None
        self._callbacks = {}
        self._refs_callback = []      # mantem callbacks vivos (GC)
        self._lock = threading.Lock()
        self.estados = {}
        self.contas_callback = []
        self.conectado = False
        self._inicializado = False

    # -- carga / verificação sem login ----------------------------------
    def carregar(self):
        if self._dll is not None:
            self._declarar_tipos()
            return self._dll
        caminho = str(self.cfg.get("dll_path") or "").strip()
        if not caminho:
            raise DLLAusente(
                "caminho da ProfitDLL não configurado "
                "(profit_envio.dll_path)")
        if not os.path.isfile(caminho):
            raise DLLAusente(f"ProfitDLL não encontrada em {caminho}")
        if os.name != "nt":
            raise DLLAusente(
                "ProfitDLL e biblioteca Windows (stdcall); neste sistema "
                "o envio Profit não carrega")
        try:
            self._dll = ctypes.WinDLL(caminho)
        except OSError as e:
            raise DLLAusente(
                f"não carregou a ProfitDLL em {caminho}: {e}") from e
        self._declarar_tipos()
        faltando = [n for n in EXPORTS_OBRIGATORIOS
                    if not hasattr(self._dll, n)]
        if faltando:
            raise DLLAusente(
                "ProfitDLL sem exports obrigatórios: "
                + ", ".join(faltando))
        return self._dll

    def verificar_sem_login(self):
        """Carrega e confere exports. Não loga, não envia, não roteia."""
        self.carregar()
        return {"ok": True, "dll_path": self.cfg.get("dll_path"),
                "exports": list(EXPORTS_OBRIGATORIOS)}

    def _declarar_tipos(self):
        d = self._dll
        specs = {
            "DLLInitializeLogin": (c_int, [c_wchar_p, c_wchar_p, c_wchar_p]
                                   + [c_void_p] * 11),
            "DLLFinalize": (c_int, []),
            "SendOrder": (c_int64, [POINTER(TConnectorSendOrder)]),
            "SendCancelOrderV2": (c_int, [POINTER(TConnectorCancelOrder)]),
            "GetOrderDetails": (c_int, [POINTER(TConnectorOrderOut)]),
            "GetAccountCount": (c_int, []),
            "GetAccounts": (c_int, [c_int, c_int, c_int,
                                    POINTER(TConnectorAccountIdentifierOut)]),
            "GetPositionV2": (c_int,
                              [POINTER(TConnectorTradingAccountPosition)]),
            "SetOrderCallback": (c_int, [TConnectorOrderCallback]),
            "SetTradingMessageResultCallback": (
                c_int, [TConnectorTradingMessageResultCallback]),
        }
        for nome, (restype, argtypes) in specs.items():
            fn = getattr(d, nome, None)
            if fn is None:
                continue
            try:
                fn.restype = restype
                fn.argtypes = argtypes
            except Exception:
                pass
        fn = getattr(d, "SetAssetPositionListCallback", None)
        if fn is not None:
            try:
                fn.restype = c_int
                fn.argtypes = [TConnectorAssetPositionListCallback]
            except Exception:
                pass

    def definir_callbacks(self, callbacks):
        self._callbacks = dict(callbacks or {})

    def _emitir(self, nome, *args):
        cb = self._callbacks.get(nome)
        if cb is not None:
            cb(*args)

    # -- conexão ---------------------------------------------------------
    def conectar(self, timeout_seg=30.0):
        if self.conectado:
            return dict(self.estados)
        dll = self.carregar()
        seg = self._segredos() or {}
        faltando = [k for k in ("chave_ativacao", "usuario", "senha_login")
                    if not str(seg.get(k) or "").strip()]
        if faltando:
            raise ConexaoProfitErro(
                "credenciais ProfitDLL não fornecidas no cofre: "
                + ", ".join(faltando)
                + " (licença/usuário/senha de login sao do Josevan)")
        prontos = {nome: threading.Event() for nome in
                   ("login", "roteamento", "corretora", "market",
                    "ativação")}

        def _estado(tipo, resultado):
            self.estados[int(tipo)] = int(resultado)
            if tipo == CONNECTION_STATE_LOGIN \
                    and resultado == LOGIN_CONNECTED:
                prontos["login"].set()
            elif tipo == CONNECTION_STATE_ROTEAMENTO:
                if resultado in (ROTEAMENTO_CONNECTED,
                                 ROTEAMENTO_BROKER_CONNECTED):
                    prontos["roteamento"].set()
                if resultado == ROTEAMENTO_BROKER_CONNECTED:
                    prontos["corretora"].set()
            elif tipo == CONNECTION_STATE_MARKET_DATA \
                    and resultado == MARKET_CONNECTED:
                prontos["market"].set()
            elif tipo == CONNECTION_STATE_MARKET_LOGIN \
                    and resultado == CONNECTION_ACTIVATE_VALID:
                prontos["ativação"].set()
            self._emitir("estado", int(tipo), int(resultado))

        def _conta(broker_id, _nome_corretora, account_id, _titular):
            # Titular nunca sai daqui; conta vai mascarada para o log e
            # inteira so para a conferencia interna de mismatch.
            registro = {"broker_id": int(broker_id),
                        "account_id": str(account_id or "")}
            self.contas_callback.append(registro)
            self._emitir("conta", registro)

        def _ordem(order_id):
            self._emitir("ordem", int(order_id.LocalOrderID or 0),
                         str(order_id.ClOrderID or "") or None)

        def _mensagem(ptr):
            r = ptr.contents
            self._emitir("mensagem", {
                "broker_id": int(r.BrokerID),
                "local_order_id": int(r.OrderID.LocalOrderID or 0),
                "cl_order_id": str(r.OrderID.ClOrderID or "") or None,
                "message_id": int(r.MessageID or 0),
                "result_code": int(r.ResultCode),
                "message": str(r.Message or "")[:300],
            })

        def _posicao(conta, ativo, event_id):
            self._emitir("posicao", {
                "broker_id": int(conta.BrokerID),
                "account_id": str(conta.AccountID or ""),
                "ativo": str(ativo.Ticker or ""),
                "event_id": int(event_id or 0),
            })

        refs = [TStateCallback(_estado), TAccountCallback(_conta),
                TConnectorOrderCallback(_ordem),
                TConnectorTradingMessageResultCallback(_mensagem),
                TConnectorAssetPositionListCallback(_posicao)]
        self._refs_callback = refs
        ret = dll.DLLInitializeLogin(
            seg["chave_ativacao"], seg["usuario"], seg["senha_login"],
            refs[0], None, None, refs[1], None, None, None, None,
            None, None, None)
        if int(ret) != 0:
            raise ConexaoProfitErro(
                f"DLLInitializeLogin recusou a inicialização "
                f"(codigo {int(ret)}); confira licença/usuário")
        self._inicializado = True
        dll.SetOrderCallback(refs[2])
        dll.SetTradingMessageResultCallback(refs[3])
        if hasattr(dll, "SetAssetPositionListCallback"):
            try:
                dll.SetAssetPositionListCallback(refs[4])
            except Exception:
                pass
        limite = time.time() + float(timeout_seg)
        pendentes = [n for n, ev in prontos.items() if not ev.is_set()]
        while pendentes and time.time() < limite:
            time.sleep(0.05)
            pendentes = [n for n, ev in prontos.items() if not ev.is_set()]
        if pendentes:
            raise ConexaoProfitErro(
                "conexão ProfitDLL incompleta; aguardando: "
                + ", ".join(sorted(pendentes))
                + " (login, roteamento/corretora, market data e "
                  "ativação válida sao obrigatórios antes de enviar)")
        self.conectado = True
        return dict(self.estados)

    def finalizar(self):
        self.conectado = False
        if self._dll is not None and self._inicializado:
            try:
                self._dll.DLLFinalize()
            except Exception:
                pass
        self._inicializado = False

    def pronto(self):
        return bool(self.conectado)

    # -- estruturas de conta/ativo --------------------------------------
    def _conta_struct(self):
        conta = TConnectorAccountIdentifier()
        conta.Version = 0
        conta.BrokerID = int(self.cfg.get("broker_id") or 0)
        conta.AccountID = str(self.cfg.get("account_id") or "") or None
        conta.SubAccountID = str(
            self.cfg.get("sub_account_id") or "") or None
        conta.Reserved = 0
        return conta

    def _ativo_struct(self, ativo):
        asset = TConnectorAssetIdentifier()
        asset.Version = 0
        asset.Ticker = str(ativo)
        asset.Exchange = str(self.cfg.get("exchange") or "F")
        asset.FeedType = 0
        return asset

    def _senha_roteamento(self):
        seg = self._segredos() or {}
        senha = str(seg.get("senha_roteamento") or "")
        if not senha:
            raise ConexaoProfitErro(
                "senha de roteamento não fornecida no cofre "
                "(e a senha da corretora, não a de login)")
        return senha

    # -- ordens ----------------------------------------------------------
    def enviar_ordem(self, pedido):
        """SendOrder. Devolve LocalOrderID (>0).

        Negativo = EnvioRejeitadoSync (não saiu). Exceção do ctypes ou
        retorno 0 = ResultadoDesconhecido (pode ter saido; não reenviar).
        """
        if not self.conectado and not self._dll_injetada:
            raise ConexaoProfitErro(
                "ProfitDLL não conectada; envio recusado")
        dll = self.carregar()
        ordem = TConnectorSendOrder()
        ordem.Version = 2
        ordem.AccountID = self._conta_struct()
        ordem.AssetID = self._ativo_struct(pedido["ativo"])
        ordem.Password = self._senha_roteamento()
        ordem.OrderType = int(pedido["tipo_codigo"])
        ordem.OrderSide = int(pedido["lado_codigo"])
        ordem.Price = float(pedido.get("preco")
                            if pedido.get("preco") is not None else -1)
        ordem.StopPrice = float(pedido.get("preco_disparo")
                                if pedido.get("preco_disparo") is not None
                                else -1)
        ordem.Quantity = int(pedido["quantidade"])
        ordem.MessageID = int(pedido["message_id"])
        with self._lock:
            try:
                ret = dll.SendOrder(byref(ordem))
            except Exception as e:
                raise ResultadoDesconhecido(
                    f"SendOrder sem resultado confiável ({type(e).__name__})"
                    "; ordem pode ter saido, reconciliar por "
                    "MessageID/callback antes de qualquer reenvio") from e
        ret = int(ret)
        if ret < 0:
            raise EnvioRejeitadoSync(ret)
        if ret == 0:
            raise ResultadoDesconhecido(
                "SendOrder devolveu 0 sem LocalOrderID; resultado "
                "desconhecido, não reenviar")
        return ret

    def cancelar_ordem(self, local_order_id, cl_order_id, message_id):
        dll = self.carregar()
        cancel = TConnectorCancelOrder()
        cancel.Version = 1
        cancel.AccountID = self._conta_struct()
        cancel.OrderID.Version = 0
        cancel.OrderID.LocalOrderID = int(local_order_id or 0)
        cancel.OrderID.ClOrderID = cl_order_id or None
        cancel.Password = self._senha_roteamento()
        cancel.MessageID = int(message_id)
        with self._lock:
            try:
                ret = int(dll.SendCancelOrderV2(byref(cancel)))
            except Exception as e:
                raise ResultadoDesconhecido(
                    "cancelamento sem resultado confiável "
                    f"({type(e).__name__}); aguardar status terminal, "
                    "não presumir cancelada") from e
        if ret != 0:
            raise EnvioRejeitadoSync(ret)
        return 0

    def detalhes_ordem(self, local_order_id, cl_order_id=None):
        dll = self.carregar()
        out = TConnectorOrderOut()
        out.Version = 1
        out.OrderID.Version = 0
        out.OrderID.LocalOrderID = int(local_order_id or 0)
        out.OrderID.ClOrderID = cl_order_id or None
        buffers = {}
        for dono, nome, tam in (
                (out.AccountID, "AccountID", 128),
                (out.AccountID, "SubAccountID", 128),
                (out.AssetID, "Ticker", 64),
                (out.AssetID, "Exchange", 16),
                (out, "TextMessage", 512)):
            buf = _buffer_texto(tam)
            buffers[nome] = buf
            _apontar(dono, nome, buf)
        out.AccountID.AccountIDLength = 128
        out.AccountID.SubAccountIDLength = 128
        out.AssetID.TickerLength = 64
        out.AssetID.ExchangeLength = 16
        out.TextMessageLength = 512
        with self._lock:
            ret = int(dll.GetOrderDetails(byref(out)))
        if ret != 0:
            raise ProfitDLLError(
                f"GetOrderDetails falhou (codigo {ret}) para "
                f"LocalOrderID {local_order_id}")
        codigo = int(out.OrderStatus)
        return {
            "local_order_id": int(out.OrderID.LocalOrderID or 0),
            "cl_order_id": str(out.OrderID.ClOrderID or "") or cl_order_id,
            "broker_id": int(out.AccountID.BrokerID),
            "account_id": buffers["AccountID"].value or str(out.AccountID.AccountID or ""),
            "sub_account_id": buffers["SubAccountID"].value or str(out.AccountID.SubAccountID or ""),
            "ativo": buffers["Ticker"].value or str(out.AssetID.Ticker or ""),
            "quantidade": int(out.Quantity),
            "executado": int(out.TradedQuantity),
            "restante": int(out.LeavesQuantity),
            "preco": float(out.Price),
            "preco_disparo": float(out.StopPrice),
            "preco_medio": float(out.AveragePrice) or None,
            "lado_codigo": int(out.OrderSide),
            "tipo_codigo": int(out.OrderType),
            "status_codigo": codigo,
            "status": STATUS_ORDEM.get(codigo, "desconhecida"),
            "texto": (buffers["TextMessage"].value or str(out.TextMessage or ""))[:300],
            "event_id": int(out.EventID or 0),
        }

    def contas(self):
        dll = self.carregar()
        with self._lock:
            total = int(dll.GetAccountCount())
            if total <= 0:
                return list(self.contas_callback)
            arr = (TConnectorAccountIdentifierOut * total)()
            buffers = []
            for item in arr:
                item.Version = 0
                par = {}
                for nome in ("AccountID", "SubAccountID"):
                    buf = _buffer_texto(128)
                    par[nome] = buf
                    _apontar(item, nome, buf)
                buffers.append(par)
                item.AccountIDLength = 128
                item.SubAccountIDLength = 128
            ret = int(dll.GetAccounts(0, 0, total, arr))
        if ret != 0:
            raise ProfitDLLError(f"GetAccounts falhou (codigo {ret})")
        return [{"broker_id": int(i.BrokerID),
                 "account_id": buffers[n]["AccountID"].value
                 or str(i.AccountID or ""),
                 "sub_account_id": buffers[n]["SubAccountID"].value
                 or str(i.SubAccountID or "")}
                for n, i in enumerate(arr)]

    def posicao(self, ativo):
        dll = self.carregar()
        pos = TConnectorTradingAccountPosition()
        pos.Version = 2
        pos.AccountID = self._conta_struct()
        pos.AssetID = self._ativo_struct(ativo)
        pos.PositionType = POSITION_DAY_TRADE
        with self._lock:
            ret = int(dll.GetPositionV2(byref(pos)))
        if ret != 0:
            raise ProfitDLLError(
                f"GetPositionV2 falhou (codigo {ret}) para {ativo}")
        aberta = int(pos.OpenQuantity)
        lado = int(pos.OpenSide)
        assinada = aberta if lado == SIDE_BUY else (
            -aberta if lado == SIDE_SELL else 0)
        return {
            "ativo": str(ativo), "quantidade_aberta": aberta,
            "quantidade_assinada": assinada, "lado_codigo": lado,
            "preco_medio": float(pos.OpenAveragePrice) or None,
            "compra_dia": int(pos.DailyBuyQuantity),
            "venda_dia": int(pos.DailySellQuantity),
            "pendente": int(pos.DailyQuantityPending),
            "event_id": int(pos.EventID or 0),
        }
