"""ProfitDLL com DLL falsa: envio, callback, bracket OCO, cancelamento,
mismatch, botao desligado e portao faltando. Nenhuma ordem real."""
import ctypes
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import estacoes
import profit_dll
import profit_envio as pe


def cfg_pronta(habilitado=True):
    cfg = {
        "hora_inicio": "19:55", "hora_fim": "17:00",
        "conta_ativa": "apex1",
        "tradovate": {"auto_ativo": True, "dry_run": False},
        "contas": [{"id": "apex1", "nome": "legacy 25k",
                    "plano_trading": {"margem": 25000, "risco_pct": 1}}],
        "janelas_monitoradas": [
            "Tradovate - MEU OPERADOR 5M - Google Chrome",
            "ProfitPro - Registrado"],
    }
    cfg = estacoes.migrar_config(cfg)
    for c in cfg["contas"]:
        if c["id"] == "conta_b3_profit":
            c["plano_trading"].update({
                "capital_referencia": 10000, "margem": 10000,
                "risco_pct": 1, "risco_max_reais": 100,
                "drawdown_maximo": 500, "max_contratos_b3": 3})
    for e in cfg["estacoes"]:
        if e["plataforma"] == "profit":
            e["ativa"] = True
    cfg["profit_envio"].update({
        "habilitado": habilitado, "ambiente": "simulador",
        "dll_path": r"C:\ProfitDLL\Win64\ProfitDLL.dll",
        "broker_id": 42, "account_id": "123456",
        "licenca_confirmada": True, "roteamento_confirmado": True,
        "prova_simulador_ok": True,
        "prova_simulador_registro": "2026-12-28 simulador ordem+bracket+"
                                    "cancelamento+reconciliação ok",
    })
    cfg["envio_plataformas"]["profit"]["envio_automatico"] = habilitado
    return cfg


def intencao(**kw):
    base = dict(conta_id="conta_b3_profit", ativo="WING27",
                lado="compra", quantidade=2, entry=168650,
                stop=168550, alvo=168850, id_interno="teste-1")
    base.update(kw)
    return pe.IntencaoOrdemProfit(**base)


class FakeTransporte:
    """DLL falsa no nivel do transporte do gerenciador."""

    def __init__(self, contas=None):
        self.callbacks = {}
        self.enviadas = []
        self.canceladas = []
        self.detalhes = {}
        self.posicao_assinada = 0
        self._proximo_local = 9000
        self.contas_lista = contas if contas is not None else [
            {"broker_id": 42, "account_id": "123456"}]
        self.falhar_envio = None       # exceção a levantar no SendOrder
        self.conectado = False

    def definir_callbacks(self, cb):
        self.callbacks = cb

    def conectar(self, timeout_seg=30):
        self.conectado = True
        return {}

    def pronto(self):
        return self.conectado

    def contas(self):
        return list(self.contas_lista)

    def enviar_ordem(self, pedido):
        if self.falhar_envio is not None:
            raise self.falhar_envio
        self._proximo_local += 1
        local = self._proximo_local
        self.enviadas.append(dict(pedido, local_order_id=local))
        self.detalhes[local] = {
            "local_order_id": local, "cl_order_id": f"CL{local}",
            "broker_id": 42, "account_id": "123456",
            "ativo": pedido["ativo"], "quantidade": pedido["quantidade"],
            "executado": 0, "restante": pedido["quantidade"],
            "preco": pedido.get("preco"), "preco_medio": None,
            "status": "aceita", "status_codigo": 10}
        return local

    def cancelar_ordem(self, local, cl, message_id):
        self.canceladas.append((local, cl))
        return 0

    def detalhes_ordem(self, local, cl=None):
        return dict(self.detalhes[int(local)])

    def posicao(self, ativo):
        return {"ativo": ativo,
                "quantidade_assinada": self.posicao_assinada,
                "quantidade_aberta": abs(self.posicao_assinada)}

    # simulacao de callback da DLL
    def disparar_ordem(self, local, **mudancas):
        self.detalhes[int(local)].update(mudancas)
        self.callbacks["ordem"](int(local), f"CL{local}")

    def disparar_mensagem(self, message_id, codigo, local=0):
        self.callbacks["mensagem"]({
            "message_id": message_id, "result_code": codigo,
            "local_order_id": local,
            "cl_order_id": f"CL{local}" if local else None,
            "broker_id": 42, "message": ""})


def gerenciador(cfg=None, fake=None, **kw):
    fake = fake or FakeTransporte()
    g = pe.GerenciadorEnvioProfit(
        cfg or cfg_pronta(), transporte=fake, dll_existe=True, **kw)
    return g, fake


class TestPortoesEBotao(unittest.TestCase):
    def test_profit_nasce_desligado_e_tradovate_separado(self):
        cfg = estacoes.migrar_config({
            "conta_ativa": "a", "tradovate": {"auto_ativo": True},
            "contas": [{"id": "a", "nome": "apex",
                        "plano_trading": {}}],
            "janelas_monitoradas": []})
        self.assertFalse(cfg["profit_envio"]["habilitado"])
        self.assertFalse(
            cfg["envio_plataformas"]["profit"]["envio_automatico"])
        self.assertTrue(
            cfg["envio_plataformas"]["tradovate"]["envio_automatico"])
        self.assertTrue(pe.botao_tradovate_ligado(cfg))
        ligado, faltas = pe.botao_profit_ligado(cfg, dll_existe=False)
        self.assertFalse(ligado)
        texto = " | ".join(faltas)
        for trecho in ("DLL presente e licença válida",
                       "roteamento habilitado",
                       "margens e risco",
                       "prova em simulador",
                       "estação Profit ativa"):
            self.assertIn(trecho, texto)

    def test_botao_nao_liga_com_portao_faltando(self):
        cfg = cfg_pronta(habilitado=False)
        cfg["profit_envio"]["prova_simulador_ok"] = False
        ok, faltas, novo = pe.tentar_ligar_profit(cfg, dll_existe=True)
        self.assertFalse(ok)
        self.assertFalse(novo["profit_envio"]["habilitado"])
        self.assertTrue(any("prova em simulador" in f for f in faltas))

    def test_botao_liga_com_todos_portoes_e_desliga(self):
        cfg = cfg_pronta(habilitado=False)
        ok, faltas, novo = pe.tentar_ligar_profit(cfg, dll_existe=True)
        self.assertTrue(ok, faltas)
        self.assertTrue(novo["profit_envio"]["habilitado"])
        desligado = pe.desligar_profit(novo)
        self.assertFalse(desligado["profit_envio"]["habilitado"])
        # Tradovate não muda quando o Profit desliga
        self.assertTrue(pe.botao_tradovate_ligado(desligado))

    def test_config_sem_segredo_em_claro(self):
        padrao = pe.config_padrao_profit()
        self.assertEqual(set(padrao["segredos_enc"]), {
            "chave_ativacao_enc", "usuario_enc", "senha_login_enc",
            "senha_roteamento_enc"})
        self.assertTrue(all(v == "" for v in
                            padrao["segredos_enc"].values()))
        for chave in ("senha", "password", "chave_ativacao"):
            self.assertNotIn(chave, padrao)

    def test_botao_desligado_bloqueia_envio(self):
        g, fake = gerenciador(cfg_pronta(habilitado=False))
        with self.assertRaises(pe.EnvioProfitDesligado):
            g.enviar_intencao(intencao())
        self.assertEqual(fake.enviadas, [])

    def test_portao_faltando_bloqueia_mesmo_habilitado_na_config(self):
        cfg = cfg_pronta(habilitado=True)
        cfg["profit_envio"]["licenca_confirmada"] = False
        g, fake = gerenciador(cfg)
        with self.assertRaises(pe.EnvioProfitDesligado) as ctx:
            g.enviar_intencao(intencao())
        self.assertIn("licença", str(ctx.exception))
        self.assertEqual(fake.enviadas, [])


class TestMismatch(unittest.TestCase):
    def test_conta_moeda_ativo_generico_e_ambiente(self):
        g, fake = gerenciador()
        for kw, trecho in (
                (dict(conta_id="apex1"), "conta divergente"),
                (dict(moeda="USD"), "moeda divergente"),
                (dict(ativo="WINFUT"), "contrato vigente"),
                (dict(ambiente="real"), "ambiente divergente")):
            with self.assertRaises(pe.EnvioProfitBloqueado) as ctx:
                g.enviar_intencao(intencao(id_interno=trecho, **kw))
            self.assertIn(trecho, str(ctx.exception))
        self.assertEqual(fake.enviadas, [])

    def test_conta_roteamento_divergente_na_dll(self):
        fake = FakeTransporte(contas=[
            {"broker_id": 99, "account_id": "999999"}])
        g, _ = gerenciador(fake=fake)
        with self.assertRaises(pe.EnvioProfitBloqueado) as ctx:
            g.enviar_intencao(intencao())
        self.assertIn("conta de roteamento divergente",
                      str(ctx.exception))
        self.assertEqual(fake.enviadas, [])


class TestEnvioBracketOCO(unittest.TestCase):
    def test_envio_callback_bracket_e_oco_alvo(self):
        g, fake = gerenciador()
        i = g.enviar_intencao(intencao())
        self.assertEqual(len(fake.enviadas), 1)
        entrada = fake.enviadas[0]
        self.assertEqual(entrada["tipo_codigo"], 2)      # limit
        self.assertEqual(entrada["lado_codigo"], 1)      # compra
        self.assertTrue(entrada["message_id"] > 0)
        local_entrada = i.local_order_id
        self.assertTrue(local_entrada > 0)
        # callback: entrada executada 2/2 -> bracket alvo+stop nasce
        fake.posicao_assinada = 2
        fake.disparar_ordem(local_entrada, status="executada",
                            executado=2, restante=0,
                            preco_medio=168650.0)
        g.processar_eventos()
        self.assertEqual(i.executado, 2)
        self.assertEqual(i.cl_order_id, f"CL{local_entrada}")
        self.assertEqual(len(i.tranches), 1)
        tranche = i.tranches[0]
        self.assertEqual(tranche.alvo.quantidade, 2)
        self.assertEqual(tranche.alvo.preco, 168850)
        self.assertEqual(tranche.stop.tipo, "stop_limit")
        self.assertEqual(tranche.stop.preco_disparo, 168550)
        self.assertEqual(tranche.stop.preco, 168525)     # offset 25
        self.assertEqual(len(fake.enviadas), 3)
        # alvo executa -> OCO cancela o stop e espera terminal
        fake.posicao_assinada = 0
        fake.disparar_ordem(tranche.alvo.local_order_id,
                            status="executada", executado=2, restante=0)
        g.processar_eventos()
        self.assertIn((tranche.stop.local_order_id,
                       tranche.stop.cl_order_id), fake.canceladas)
        fake.disparar_ordem(tranche.stop.local_order_id,
                            status="cancelada", executado=0, restante=0)
        g.processar_eventos()
        self.assertEqual(tranche.estado, "fechada")
        self.assertEqual(i.status, "encerrada")
        self.assertEqual(i.posicao_esperada, 0)

    def test_parcial_cancela_restante_e_bracket_do_executado(self):
        g, fake = gerenciador()
        i = g.enviar_intencao(intencao(quantidade=3))
        fake.posicao_assinada = 1
        fake.disparar_ordem(i.local_order_id, status="parcial",
                            executado=1, restante=2)
        g.processar_eventos()
        self.assertEqual(i.tranches[0].quantidade, 1)
        self.assertTrue(any(c[0] == i.local_order_id
                            for c in fake.canceladas))
        fake.disparar_ordem(i.local_order_id,
                            status="parcial_cancelada", executado=1,
                            restante=0)
        g.processar_eventos()
        self.assertEqual(i.executado, 1)
        self.assertEqual(len(i.tranches), 1)

    def test_cancelamento_entrada_sem_execucao(self):
        g, fake = gerenciador()
        i = g.enviar_intencao(intencao())
        g.cancelar_entrada(i.id_interno)
        self.assertEqual(len(fake.canceladas), 1)
        fake.disparar_ordem(i.local_order_id, status="cancelada",
                            executado=0, restante=0)
        g.processar_eventos()
        self.assertEqual(i.status, "cancelada")
        self.assertEqual(i.tranches, [])

    def test_rejeicao_sync_nao_pausa_nem_reenvia(self):
        fake = FakeTransporte()
        fake.falhar_envio = profit_dll.EnvioRejeitadoSync(-2147483638)
        g, _ = gerenciador(fake=fake)
        i = g.enviar_intencao(intencao())
        self.assertEqual(i.status, "rejeitada")
        self.assertEqual(g.pausado_motivo, "")

    def test_resultado_desconhecido_nunca_reenvia(self):
        fake = FakeTransporte()
        fake.falhar_envio = profit_dll.ResultadoDesconhecido("timeout")
        g, _ = gerenciador(fake=fake)
        i = g.enviar_intencao(intencao())
        self.assertEqual(i.status, "resultado_desconhecido")
        self.assertIn("desconhecido", g.pausado_motivo)
        # mesma intencao de novo: devolve a existente, sem novo SendOrder
        fake.falhar_envio = None
        de_novo = g.enviar_intencao(intencao())
        self.assertIs(de_novo, i)
        self.assertEqual(fake.enviadas, [])
        # intencao nova também pausa até reconciliar/retomar
        with self.assertRaises(pe.EnvioProfitBloqueado):
            g.enviar_intencao(intencao(id_interno="outra"))

    def test_timeout_sem_callback_desconhecido_e_reconcilia(self):
        relogio = [1000.0]
        g, fake = gerenciador(relogio=lambda: relogio[0])
        i = g.enviar_intencao(intencao())
        relogio[0] += 60
        g.verificar_timeouts()
        # timeout marcou desconhecido, pausou e reconciliou por ID:
        # status real veio do GetOrderDetails, sem reenvio.
        self.assertIn("sem callback", g.pausado_motivo)
        self.assertEqual(i.entrada.status, "aceita")
        self.assertEqual(len(fake.enviadas), 1)   # não reenviou

    def test_mensagem_rejeitada_pausa_e_reconcilia(self):
        g, fake = gerenciador()
        i = g.enviar_intencao(intencao())
        fake.disparar_mensagem(i.entrada.message_id, 24,
                               local=i.local_order_id)
        g.processar_eventos()
        self.assertIn("rejeitada", g.pausado_motivo)

    def test_idempotencia_persistida_entre_processos(self):
        with tempfile.TemporaryDirectory() as tmp:
            registro = os.path.join(tmp, "profit_ordens.jsonl")
            g, fake = gerenciador(registro_path=registro)
            g.enviar_intencao(intencao())
            self.assertEqual(len(fake.enviadas), 1)
            fake2 = FakeTransporte()
            g2, _ = gerenciador(fake=fake2, registro_path=registro)
            existente = g2.enviar_intencao(intencao())
            self.assertEqual(existente.status, "enviada")
            self.assertEqual(fake2.enviadas, [])
            with open(registro, encoding="utf-8") as f:
                conteudo = f.read()
            self.assertNotIn("senha", conteudo.lower())

    def test_posicao_divergente_pausa(self):
        g, fake = gerenciador()
        i = g.enviar_intencao(intencao())
        fake.posicao_assinada = 5
        fake.disparar_ordem(i.local_order_id, status="executada",
                            executado=2, restante=0)
        g.processar_eventos()
        g.reconciliar_posicao(i)
        self.assertIn("posicao divergente", g.pausado_motivo)


class FakeDLLNativa:
    """DLL falsa no nivel ctypes: prova structs/callbacks do adaptador."""

    def __init__(self):
        self.chamadas = []
        self.cb_ordem = None
        self.cb_mensagem = None

    def DLLInitializeLogin(self, chave, usuário, senha, state_cb,
                           _hist, _order_change, account_cb, *_resto):
        self.chamadas.append(("login", bool(chave), bool(usuário),
                              bool(senha)))
        for tipo, resultado in ((0, 0), (1, 5), (2, 4), (3, 0)):
            state_cb(tipo, resultado)
        account_cb(42, "XP", "123456", "Titular Não Logado")
        return 0

    def DLLFinalize(self):
        return 0

    def SetOrderCallback(self, cb):
        self.cb_ordem = cb
        return 0

    def SetTradingMessageResultCallback(self, cb):
        self.cb_mensagem = cb
        return 0

    def SetAssetPositionListCallback(self, cb):
        return 0

    def SendOrder(self, ptr):
        o = ctypes.cast(ptr, ctypes.POINTER(profit_dll.TConnectorSendOrder)).contents
        self.chamadas.append(("SendOrder", o.Version,
                              o.AccountID.BrokerID,
                              o.AccountID.AccountID, o.AssetID.Ticker,
                              o.AssetID.Exchange, o.OrderType,
                              o.OrderSide, o.Price, o.StopPrice,
                              o.Quantity, o.MessageID,
                              bool(o.Password)))
        return 777001

    def SendCancelOrderV2(self, ptr):
        c = ctypes.cast(ptr, ctypes.POINTER(profit_dll.TConnectorCancelOrder)).contents
        self.chamadas.append(("cancel", c.Version,
                              c.OrderID.LocalOrderID, c.MessageID))
        return 0

    def GetOrderDetails(self, ptr):
        out = ctypes.cast(ptr, ctypes.POINTER(profit_dll.TConnectorOrderOut)).contents
        self._cl_buf = ctypes.create_unicode_buffer("CL777001")
        out.OrderID.ClOrderID = ctypes.cast(self._cl_buf, ctypes.c_wchar_p)
        out.AccountID.BrokerID = 42
        self._escrever_campo(out.AccountID, "AccountID", "123456")
        self._escrever_campo(out.AssetID, "Ticker", "WING27")
        out.Quantity = 2
        out.TradedQuantity = 2
        out.LeavesQuantity = 0
        out.AveragePrice = 168650.0
        out.OrderSide = 1
        out.OrderType = 2
        out.OrderStatus = 2
        return 0

    @staticmethod
    def _escrever_campo(dono, nome, texto):
        desloc = getattr(type(dono), nome).offset
        endereco = ctypes.c_void_p.from_address(
            ctypes.addressof(dono) + desloc).value
        if endereco:
            (ctypes.c_wchar * 128).from_address(endereco).value = texto

    def GetAccountCount(self):
        return 1

    def GetAccounts(self, _a, _b, total, arr):
        item = ctypes.cast(arr, ctypes.POINTER(profit_dll.TConnectorAccountIdentifierOut)).contents
        item.BrokerID = 42
        self._escrever_campo(item, "AccountID", "123456")
        return 0

    def GetPositionV2(self, ptr):
        pos = ctypes.cast(ptr, ctypes.POINTER(profit_dll.TConnectorTradingAccountPosition)).contents
        pos.OpenQuantity = 2
        pos.OpenSide = 1
        pos.OpenAveragePrice = 168650.0
        return 0


class TestAdaptadorNativoComDLLFalsa(unittest.TestCase):
    def _adaptador(self):
        cfg = pe.normalizar_config_profit(cfg_pronta())
        fake = FakeDLLNativa()
        eventos = []
        adaptador = profit_dll.ProfitDLLNativa(
            cfg,
            segredos=lambda: {
                "chave_ativacao": "chave-teste", "usuario": "usuario",
                "senha_login": "login", "senha_roteamento": "roteamento"},
            dll_obj=fake)
        adaptador.definir_callbacks({
            "estado": lambda t, r: eventos.append(("estado", t, r)),
            "conta": lambda c: eventos.append(("conta", c)),
            "ordem": lambda local, cl: eventos.append(
                ("ordem", local, cl)),
            "mensagem": lambda m: eventos.append(("mensagem", m)),
            "posicao": lambda p: eventos.append(("posicao", p)),
        })
        return adaptador, fake, eventos

    def test_conectar_sendorder_detalhes_contas_posicao_cancelar(self):
        adaptador, fake, eventos = self._adaptador()
        adaptador.conectar(timeout_seg=2)
        self.assertTrue(adaptador.pronto())
        self.assertEqual(adaptador.contas(),
                         [{"broker_id": 42, "account_id": "123456",
                           "sub_account_id": ""}])
        local = adaptador.enviar_ordem({
            "ativo": "WING27", "lado_codigo": 1, "tipo_codigo": 2,
            "preco": 168650.0, "preco_disparo": None, "quantidade": 2,
            "message_id": 12345})
        self.assertEqual(local, 777001)
        chamada = next(c for c in fake.chamadas if c[0] == "SendOrder")
        self.assertEqual(chamada[1:], (2, 42, "123456", "WING27", "F",
                                       2, 1, 168650.0, -1.0, 2, 12345,
                                       True))
        detalhes = adaptador.detalhes_ordem(local)
        self.assertEqual(detalhes["status"], "executada")
        self.assertEqual(detalhes["executado"], 2)
        self.assertEqual(detalhes["account_id"], "123456")
        self.assertEqual(detalhes["ativo"], "WING27")
        pos = adaptador.posicao("WING27")
        self.assertEqual(pos["quantidade_assinada"], 2)
        self.assertEqual(
            adaptador.cancelar_ordem(local, "CL777001", 999), 0)
        # callback de ordem enfileira primitivos, sem chamar a DLL
        oid = profit_dll.TConnectorOrderIdentifier()
        oid.Version = 0
        oid.LocalOrderID = local
        oid.ClOrderID = "CL777001"
        fake.cb_ordem(oid)
        self.assertIn(("ordem", local, "CL777001"), eventos)
        # segredo não aparece em chamada registrada nem em evento
        self.assertNotIn("roteamento", repr(fake.chamadas))
        self.assertNotIn("Titular", repr(eventos))

    def test_sem_credencial_nao_conecta(self):
        cfg = pe.normalizar_config_profit(cfg_pronta())
        adaptador = profit_dll.ProfitDLLNativa(
            cfg, segredos=lambda: {}, dll_obj=FakeDLLNativa())
        with self.assertRaises(profit_dll.ConexaoProfitErro) as ctx:
            adaptador.conectar(timeout_seg=1)
        self.assertIn("chave_ativacao", str(ctx.exception))

    def test_dll_ausente_mensagem_exata(self):
        cfg = pe.normalizar_config_profit(cfg_pronta())
        cfg["dll_path"] = ""
        adaptador = profit_dll.ProfitDLLNativa(cfg)
        with self.assertRaises(profit_dll.DLLAusente):
            adaptador.carregar()


if __name__ == "__main__":
    unittest.main()
