"""Boleta Profit por coordenada+imagem, conta calibrada simulador ou real.
Fakes: nenhum clique real, nenhuma ordem. Conta divergente da calibrada,
ilegível ou primeiro plano errado bloqueia sem clicar."""
import copy
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import estacoes
import profit_boleta as pb
import profit_envio as pe
import plataforma

LARG, ALT = 800, 600
PAINEL = (400, 300, 700, 550)
ORDEM_ANTIGA = {"status": "cancelada", "ativo": "CSMG3", "lado": "compra",
                "qtd": 100, "preco": 55.41, "criacao_seg": 36000,
                "linha": "Cancelada CSMG3 55,41 100"}


def cena(dx=0, dy=0, boleta=True, ocluir=False, larg=LARG, alt=ALT):
    """Janela sintética com painel e âncoras desenhadas (listras = textura
    para o hash perceptual; cor sozinha não é semântica)."""
    ret = []
    if boleta:
        x0, y0, x1, y1 = PAINEL[0] + dx, PAINEL[1] + dy, \
            PAINEL[2] + dx, PAINEL[3] + dy
        ret.append((x0, y0, x1, y1, (245, 245, 245)))
        for i in range(6):      # cabeçalho listrado
            ret.append((x0 + 6 + i * 24, y0 + 5, x0 + 18 + i * 24,
                        y0 + 30, (30, 30, 90)))
        for i in range(4):      # botão compra
            ret.append((x0 + 15 + i * 22, y0 + 75, x0 + 28 + i * 22,
                        y0 + 105, (230, 150, 20)))
        for i in range(4):      # botão venda
            ret.append((x0 + 165 + i * 22, y0 + 75, x0 + 178 + i * 22,
                        y0 + 105, (20, 160, 70)))
        ret.append((x0 + 15, y0 + 200, x1 - 15, y0 + 205, (120, 120, 120)))
        if ocluir:
            ret.append((x0, y0, x0 + 160, y0 + 40, (0, 0, 0)))
    return pb.imagem_sintetica(larg, alt, (210, 210, 210), ret)


def calibrar_cena(rotulo="Simulador", ambiente="simulador",
                  estrategia="<Nenhuma Estratégia>"):
    return pb.calibrar(
        cena(), PAINEL,
        pontos_rel={"compra_mercado": (0.20, 0.36),
                    "venda_mercado": (0.70, 0.36),
                    "compra_limit": (0.20, 0.36),
                    "venda_limit": (0.70, 0.36),
                    "campo_preco": (0.80, 0.60),
                    "campo_quantidade": (0.45, 0.36)},
        ancoras_rect_rel={"cabecalho": (0.02, 0.02, 0.50, 0.10),
                          "botao_compra": (0.05, 0.30, 0.30, 0.12),
                          "botao_venda": (0.55, 0.30, 0.30, 0.12)},
        rotulo_conta_exato=rotulo, ambiente=ambiente,
        estrategia_esperada=estrategia,
        zona_exclusao_px=(720, 0, 800, 600),
        origem="sintetica teste")


def leitura_simulador(**kw):
    base = dict(conta_rotulo="Simulador", ativo="WING27", quantidade=2,
                preco=168650.0, estrategia="<Nenhuma Estratégia>",
                posicao_qtd=0,
                ordens=[dict(ORDEM_ANTIGA)],
                texto_bruto="Simulador\nWING27\nQtd: 2")
    base.update(kw)
    return pb.LeituraBoleta(**base)


def ordem_nova(status, **kw):
    base = {"status": status, "ativo": "WING27", "lado": "compra",
            "qtd": 2, "preco": 168650.0, "criacao_seg": 50000,
            "linha": f"{status} WING27 2"}
    base.update(kw)
    return base


class Relogio:
    def __init__(self):
        self.agora = 1_700_000_000.0

    def __call__(self):
        return self.agora


class Cenario:
    """Capturador/leitor/clicador falsos. O clique de envio troca a leitura
    para a próxima da fila pós; digitar atualiza preço/qtd lidos."""

    def __init__(self, imagem=None, leitura=None, fila_pos=(),
                 foreground=True, idade=0.0):
        self.relogio = Relogio()
        self.imagem = imagem if imagem is not None else cena()
        self.leitura = leitura or leitura_simulador()
        self.fila_pos = list(fila_pos)
        self.foreground = foreground
        self.idade = idade
        self.cliques = []
        self.digitados = []
        self.alertas = []
        self._campo = None

    def capturador(self):
        img = copy.copy(self.imagem)
        img.capturada_em = self.relogio.agora - self.idade
        img.foreground_profit = self.foreground
        return img

    def leitor(self, recorte):
        # OCR só do recorte do painel, nunca da tela inteira.
        assert recorte.largura <= PAINEL[2] - PAINEL[0] + 6, recorte.largura
        return copy.deepcopy(self.leitura)

    def clicar(self, x, y, rotulo=""):
        self.cliques.append((x, y, rotulo))
        if rotulo.startswith("campo:"):
            self._campo = rotulo.split(":", 1)[1]
        elif self.fila_pos:
            self.leitura = self.fila_pos.pop(0)

    def digitar(self, texto):
        self.digitados.append((self._campo, texto))
        if self._campo == "preco":
            self.leitura.preco = float(texto)
        elif self._campo == "quantidade":
            self.leitura.quantidade = int(float(texto))

    def executor(self, registro_path=None, calib=None, **kw):
        return pb.ExecutorBoleta(
            calib or calibrar_cena(), self.capturador, self.leitor, self,
            registro_path=registro_path,
            alerta=self.alertas.append, relogio=self.relogio,
            espera=lambda _s: None, capturas_pos=2, **kw)


def tela_com_botoes(dx=0, dy=0, venda=True):
    ret = [(1126 + dx, 690 + dy, 1205 + dx, 710 + dy, (253, 181, 7))]
    if venda:
        ret.append((1299 + dx, 690 + dy, 1381 + dx, 710 + dy, (29, 167, 93)))
    return pb.imagem_sintetica(1920, 1032, (240, 240, 240), ret)


class TestCalibracaoSegueABoleta(unittest.TestCase):
    def test_pontos_caem_dentro_dos_botoes_onde_eles_estiverem(self):
        for dx, dy in ((0, 0), (11, 17), (-40, -90)):
            calib = pb.calibrar_referencia(
                tela_com_botoes(dx, dy), "XP 2930144 - TESTE", "real")
            x, y = calib.ponto_px("compra_mercado")
            self.assertTrue(1126 + dx < x < 1205 + dx and 690 + dy < y < 710 + dy)
            x, y = calib.ponto_px("venda_mercado")
            self.assertTrue(1299 + dx < x < 1381 + dx and 690 + dy < y < 710 + dy)

    def test_sem_os_dois_botoes_nao_calibra(self):
        with self.assertRaises(pb.BoletaBloqueada):
            pb.calibrar_referencia(
                tela_com_botoes(venda=False), "XP 2930144 - TESTE", "real")


class TestCalibracao(unittest.TestCase):
    def test_referencia_sem_ancoras_bloqueia(self):
        ok, motivos, _ = pb.verificar_calibracao(
            cena(larg=1920, alt=1032), pb.calibracao_referencia())
        self.assertFalse(ok)
        self.assertTrue(any("âncora" in m for m in motivos))

    def test_sem_boleta_bloqueia(self):
        ok, motivos, _ = pb.verificar_calibracao(cena(boleta=False),
                                                 calibrar_cena())
        self.assertFalse(ok)
        self.assertTrue(any("ausente" in m for m in motivos))

    def test_deslocamento_alem_da_tolerancia_bloqueia(self):
        ok, motivos, _ = pb.verificar_calibracao(cena(dx=10), calibrar_cena())
        self.assertFalse(ok)
        self.assertTrue(any("deslocada" in m for m in motivos))

    def test_deslocamento_dentro_da_tolerancia_da_offset(self):
        ok, motivos, offset = pb.verificar_calibracao(cena(dx=2, dy=-1),
                                                      calibrar_cena())
        self.assertTrue(ok, motivos)
        self.assertEqual(offset, (2, -1))

    def test_escala_diferente_bloqueia(self):
        ok, motivos, _ = pb.verificar_calibracao(
            cena(larg=1024, alt=768), calibrar_cena())
        self.assertFalse(ok)
        self.assertTrue(any("escala/DPI" in m for m in motivos))

    def test_oclusao_bloqueia(self):
        ok, motivos, _ = pb.verificar_calibracao(cena(ocluir=True),
                                                 calibrar_cena())
        self.assertFalse(ok)

    def test_ponto_na_zona_exclusao_invalida_calibracao(self):
        with self.assertRaises(pb.BoletaBloqueada):
            pb.calibrar(cena(), PAINEL,
                        {"compra_mercado": (1.20, 0.36)},
                        {"cabecalho": (0.02, 0.02, 0.50, 0.10)},
                        "Simulador", zona_exclusao_px=(720, 0, 800, 600))

    def test_salvar_carregar(self):
        with tempfile.TemporaryDirectory() as d:
            caminho = os.path.join(d, "calib.json")
            calibrar_cena().salvar(caminho)
            calib = pb.CalibracaoBoleta.carregar(caminho)
            ok, motivos, _ = pb.verificar_calibracao(cena(), calib)
            self.assertTrue(ok, motivos)
            self.assertEqual(calib.rotulo_conta_exato, "Simulador")
            self.assertEqual(calib.ambiente, "simulador")

    def test_png_roundtrip(self):
        img = cena()
        lida = pb.ler_png(img.para_png())
        self.assertEqual((lida.largura, lida.altura), (LARG, ALT))
        self.assertEqual(lida.pixels, img.pixels)


class TestPreClique(unittest.TestCase):
    def _bloqueia(self, cenario, **envio):
        ex = cenario.executor()
        with self.assertRaises(pb.BoletaBloqueada) as ctx:
            ex.enviar("id-1", "WING27", "compra", 2, **envio)
        self.assertEqual(cenario.cliques, [])
        return ctx.exception.motivos

    def test_conta_xp_real_divergente_da_calibrada_bloqueia(self):
        leitura = leitura_simulador(
            conta_rotulo="XP 2930144 - JOSEVAN",
            texto_bruto="XP 2930144 - JOSEVAN\nWING27\nQtd: 2")
        motivos = self._bloqueia(Cenario(leitura=leitura))
        self.assertTrue(any("divergente da calibrada" in m for m in motivos))

    def test_conta_real_calibrada_aceita_em_ensaio_sem_enviar(self):
        rotulo = "XP 2930144 - JOSEVAN"
        calib = calibrar_cena(rotulo, "real", "prova smc 100")
        leitura = leitura_simulador(conta_rotulo=rotulo,
                                    estrategia="prova smc 100",
                                    texto_bruto=rotulo)
        motivos = pb.conferir_pre_clique(
            leitura, calib, "WING27", 2, estrategia="prova smc 100",
            posicao_esperada=0)
        self.assertEqual(motivos, [])
        # Ensaio completo com fakes: nenhum clique real, nenhuma ordem.
        pos = leitura_simulador(
            conta_rotulo=rotulo, estrategia="prova smc 100", posicao_qtd=2,
            ordens=[dict(ORDEM_ANTIGA), ordem_nova("executada")])
        cenario = Cenario(leitura=leitura, fila_pos=[pos])
        ex = cenario.executor(calib=calib)
        ok, motivos, estado = ex.conferir_conta("WING27", 2)
        self.assertTrue(ok, motivos)
        self.assertEqual(estado["ambiente"], "real")
        intencao = pe.IntencaoOrdemProfit(
            conta_id="conta_b3_profit", ativo="WING27", lado="compra",
            quantidade=2, entry=168650, stop=168550, alvo=168850,
            ambiente="real", id_interno="id-real-ensaio")
        resultado = ex.enviar_intencao(intencao)
        self.assertEqual(resultado["entrada"]["status"], "executada")
        self.assertEqual(resultado["entrada"]["ambiente"], "real")
        # OCO da estratégia: sem pernas separadas, um clique só.
        self.assertEqual(len(cenario.cliques), 1)
        self.assertEqual(resultado["bracket"]["estrategia_oco"],
                         "prova smc 100")

    def test_posicao_divergente_bloqueia(self):
        leitura = leitura_simulador(posicao_qtd=1)
        motivos = self._bloqueia(Cenario(leitura=leitura))
        self.assertTrue(any("posição divergente" in m for m in motivos))

    def test_rotulo_contem_mas_nao_exato_bloqueia(self):
        for rotulo in ("Conta Simulador", "Simulador XP 123456",
                       "simulador", "Simulador "):
            leitura = leitura_simulador(conta_rotulo=rotulo,
                                        texto_bruto=rotulo)
            if rotulo == "Simulador ":
                continue    # strip: igualdade após aparar espaços
            motivos = self._bloqueia(Cenario(leitura=leitura))
            self.assertTrue(motivos, rotulo)

    def test_ilegivel_bloqueia(self):
        motivos = self._bloqueia(Cenario(leitura=pb.LeituraBoleta()))
        self.assertTrue(any("ilegível" in m for m in motivos))

    def test_ticker_estrategia_qtd_preco_divergentes(self):
        casos = [leitura_simulador(ativo="WDOH27"),
                 leitura_simulador(estrategia="Minha Estrategia"),
                 leitura_simulador(quantidade=3),
                 leitura_simulador(preco=168700.0)]
        for leitura in casos:
            envio = {"tipo": "limit", "preco": 168650.0} \
                if leitura.preco != 168650.0 else {}
            self._bloqueia(Cenario(leitura=leitura), **envio)

    def test_teto_de_contratos(self):
        cenario = Cenario()
        ex = cenario.executor(max_contratos=1)
        with self.assertRaises(pb.BoletaBloqueada):
            ex.enviar("id-teto", "WING27", "compra", 2)
        self.assertEqual(cenario.cliques, [])

    def test_foreground_e_captura_velha(self):
        self._bloqueia(Cenario(foreground=False))
        self._bloqueia(Cenario(idade=2.0))

    def test_dialogo_inesperado_para(self):
        leitura = leitura_simulador(dialogo_inesperado=True)
        self._bloqueia(Cenario(leitura=leitura))

    def test_acoes_proibidas_v1(self):
        cenario = Cenario()
        ex = cenario.executor()
        for papel in ("zerar", "inverter", "cancel"):
            with self.assertRaises(pb.BoletaBloqueada):
                ex.enviar(f"id-{papel}", "WING27", "compra", 2, papel=papel)
        self.assertEqual(cenario.cliques, [])


class TestPosClique(unittest.TestCase):
    def _envia(self, status_pos, **kw_ordem):
        pos = leitura_simulador(
            posicao_qtd=2 if status_pos == "executada" else 0,
            ordens=[dict(ORDEM_ANTIGA), ordem_nova(status_pos, **kw_ordem)])
        cenario = Cenario(fila_pos=[pos, pos])
        ex = cenario.executor()
        registro = ex.enviar("id-pos", "WING27", "compra", 2)
        self.assertEqual(len(cenario.cliques), 1)   # um clique só
        return cenario, ex, registro

    def test_executada(self):
        _c, _ex, registro = self._envia("executada")
        self.assertEqual(registro["status"], "executada")
        self.assertEqual(registro["executado"], 2)

    def test_trabalhando(self):
        _c, _ex, registro = self._envia("trabalhando")
        self.assertEqual(registro["status"], "trabalhando")

    def test_cancelada_e_rejeitada_alertam_sem_reenvio(self):
        for status in ("cancelada", "rejeitada"):
            cenario, _ex, registro = self._envia(status)
            self.assertEqual(registro["status"], status)
            self.assertTrue(cenario.alertas)

    def test_parcial_pausa_e_alerta(self):
        cenario, ex, registro = self._envia("parcial")
        self.assertEqual(registro["status"], "desconhecido")
        self.assertTrue(ex.pausado_motivo)
        self.assertTrue(cenario.alertas)

    def test_grade_antiga_nao_classifica(self):
        # Pós-clique só com a linha antiga Cancelada CSMG3: desconhecido.
        pos = leitura_simulador(ordens=[dict(ORDEM_ANTIGA)])
        cenario = Cenario(fila_pos=[pos, pos])
        ex = cenario.executor()
        registro = ex.enviar("id-antiga", "WING27", "compra", 2)
        self.assertEqual(registro["status"], "desconhecido")
        self.assertTrue(ex.pausado_motivo)
        self.assertTrue(cenario.alertas)
        # Nunca reenvia: mesma intenção volta do registro, sem novo clique.
        de_novo = ex.enviar("id-antiga", "WING27", "compra", 2)
        self.assertEqual(de_novo["status"], "desconhecido")
        self.assertEqual(len(cenario.cliques), 1)
        # Entrada nova também pausada até Josevan retomar.
        with self.assertRaises(pb.BoletaBloqueada):
            ex.enviar("id-nova", "WING27", "compra", 2)

    def test_idempotencia_apos_restart(self):
        with tempfile.TemporaryDirectory() as d:
            caminho = os.path.join(d, "registro.jsonl")
            pos = leitura_simulador(
                posicao_qtd=2,
                ordens=[dict(ORDEM_ANTIGA), ordem_nova("executada")])
            cenario = Cenario(fila_pos=[pos])
            registro = cenario.executor(caminho).enviar(
                "id-restart", "WING27", "compra", 2)
            self.assertEqual(registro["status"], "executada")
            # Novo executor (restart) com o mesmo registro: sem novo clique.
            cenario2 = Cenario()
            de_novo = cenario2.executor(caminho).enviar(
                "id-restart", "WING27", "compra", 2)
            self.assertEqual(de_novo["status"], "executada")
            self.assertEqual(cenario2.cliques, [])


class TestBracket(unittest.TestCase):
    def test_pernas_conferidas_e_outra_trabalhando_sem_cancel(self):
        pos_alvo = leitura_simulador(
            posicao_qtd=0,
            ordens=[dict(ORDEM_ANTIGA),
                    ordem_nova("executada", lado="venda", preco=168850.0)])
        pos_stop = leitura_simulador(
            posicao_qtd=2,
            ordens=[dict(ORDEM_ANTIGA),
                    ordem_nova("trabalhando", lado="venda",
                               preco=168550.0)])
        cenario = Cenario(leitura=leitura_simulador(posicao_qtd=2), fila_pos=[pos_alvo, pos_stop])
        ex = cenario.executor()
        pernas = ex.enviar_bracket("id-b", "WING27", "venda", 2,
                                   preco_alvo=168850.0, preco_stop=168550.0)
        self.assertEqual(pernas["alvo"]["status"], "executada")
        self.assertEqual(pernas["stop"]["status"], "trabalhando")
        estado = ex.conferir_bracket(pernas)
        self.assertEqual(estado["estado"], "pausado_outra_trabalhando")
        self.assertTrue(cenario.alertas)
        rotulos = [r for _x, _y, r in cenario.cliques]
        self.assertFalse(any("cancel" in r.lower() for r in rotulos))
        # Preço/qtd preparados por campo calibrado e reconferidos no envio.
        self.assertIn(("preco", "168850.0"), cenario.digitados)
        self.assertIn(("preco", "168550.0"), cenario.digitados)


def cfg_pronta(rota="boleta", ambiente="simulador"):
    cfg = {"conta_ativa": "apex1",
           "tradovate": {"auto_ativo": True, "dry_run": False},
           "contas": [{"id": "apex1", "nome": "legacy 25k",
                       "plano_trading": {"margem": 25000, "risco_pct": 1}}],
           "janelas_monitoradas": ["ProfitPro - Registrado"]}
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
        "rota": rota, "ambiente": ambiente,
        # Bracket OCO coerente com a intencao dos testes (stop 20
        # ticks, alvo 40): gain/loss padrao 100/100 bloquearia no
        # gate de geometria OCO de 28/12, como deve.
        "boleta_gain_ticks": 40, "boleta_loss_ticks": 20,
        "prova_simulador_ok": True,
        "prova_simulador_registro": "2026-12-28 simulador boleta ok"})
    # Arquivo de calibração da conta do ambiente, separado por conta.
    import tempfile as _tf
    caminho = os.path.join(_tf.mkdtemp(),
                           f"profit_boleta_calibracao_{ambiente}.json")
    rotulo = "XP 2930144 - JOSEVAN" if ambiente == "real" else "Simulador"
    calibrar_cena(rotulo, ambiente).salvar(caminho)
    cfg["profit_envio"][f"boleta_calibracao_{ambiente}_path"] = caminho
    return cfg


class TestPortoesBoleta(unittest.TestCase):
    def test_boleta_liga_com_conta_calibrada_conferida(self):
        cfg = cfg_pronta()
        ok, faltas, _ = pe.tentar_ligar_profit(cfg)
        self.assertFalse(ok)
        self.assertTrue(any("conta calibrada" in f for f in faltas))
        ok, faltas, novo = pe.tentar_ligar_profit(
            cfg, boleta_estado={"ok": True, "motivos": [],
                                "ambiente": "simulador"})
        self.assertTrue(ok, faltas)
        self.assertTrue(novo["profit_envio"]["habilitado"])

    def test_boleta_real_calibrada_liga(self):
        cfg = cfg_pronta(ambiente="real")
        ok, faltas, novo = pe.tentar_ligar_profit(
            cfg, boleta_estado={"ok": True, "motivos": [],
                                "ambiente": "real"})
        self.assertTrue(ok, faltas)
        self.assertTrue(novo["profit_envio"]["habilitado"])
        # Imagem de outra conta não liga a real.
        ok, faltas, _ = pe.tentar_ligar_profit(
            cfg, boleta_estado={"ok": True, "motivos": [],
                                "ambiente": "simulador"})
        self.assertFalse(ok)

    def test_boleta_sem_margem_nao_liga(self):
        cfg = cfg_pronta(ambiente="real")
        for c in cfg["contas"]:
            if c["id"] == "conta_b3_profit":
                c["plano_trading"]["margem"] = 0
                c["plano_trading"]["capital_referencia"] = 0
        ok, _f, _n = pe.tentar_ligar_profit(
            cfg, boleta_estado={"ok": True, "motivos": [],
                                "ambiente": "real"})
        self.assertFalse(ok)

    def test_calibracao_separada_e_rota_legada(self):
        cfg = cfg_pronta(ambiente="real")
        self.assertTrue(pe.caminho_calibracao_boleta(cfg).endswith(
            "profit_boleta_calibracao_real.json"))
        self.assertEqual(pe.caminho_calibracao_boleta(cfg, "simulador"), "")
        cfg["profit_envio"]["rota"] = "boleta_simulador"
        self.assertEqual(pe.normalizar_config_profit(cfg)["rota"], "boleta")
        self.assertTrue(pb.caminho_calibracao_conta("/tmp", "real")
                        .endswith("profit_boleta_calibracao_real.json"))

    def test_portoes_dll_intactos(self):
        cfg = cfg_pronta(rota="profitdll")
        nomes = [p["nome"] for p in pe.portoes_ligar_profit(cfg)]
        self.assertEqual(len(nomes), 5)
        self.assertIn("DLL presente e licença válida", nomes)
        ok, _f, _n = pe.tentar_ligar_profit(cfg)
        self.assertFalse(ok)    # sem DLL/licença/roteamento não liga

    def test_enviar_ordem_profit_rota_boleta(self):
        cfg = cfg_pronta()
        cfg["profit_envio"]["habilitado"] = True
        pos = leitura_simulador(
            ordens=[dict(ORDEM_ANTIGA), ordem_nova("trabalhando")])
        cenario = Cenario(fila_pos=[pos, pos])
        intencao = pe.IntencaoOrdemProfit(
            conta_id="conta_b3_profit", ativo="WING27", lado="compra",
            quantidade=2, entry=168650, stop=168550, alvo=168850,
            ambiente="simulador", id_interno="id-rota")
        resultado = pe.enviar_ordem_profit(
            cfg, None, intencao, executor_boleta=cenario.executor())
        self.assertEqual(resultado["entrada"]["status"], "trabalhando")
        self.assertEqual(len(cenario.cliques), 1)

    def test_enviar_ordem_profit_boleta_sem_executor_bloqueia(self):
        cfg = cfg_pronta()
        cfg["profit_envio"]["habilitado"] = True
        intencao = pe.IntencaoOrdemProfit(
            conta_id="conta_b3_profit", ativo="WING27", lado="compra",
            quantidade=2, entry=168650, stop=168550, alvo=168850,
            ambiente="simulador", id_interno="id-sem-exec")
        with self.assertRaises(pe.EnvioProfitDesligado):
            pe.enviar_ordem_profit(cfg, None, intencao)


class TestLeituraTextoECapturaReal(unittest.TestCase):
    def test_quantidade_e_a_caixinha_entre_c_e_v_mercado(self):
        # Tela real 28/12/2026: quantidade sem rótulo entre os botões;
        # 'Qtd:' da direita é posição, nunca quantidade da ordem.
        self.assertEqual(pb.quantidade_da_linha_mercado(
            "Mercado\n1\nV Mercado"), 1)
        self.assertEqual(pb.quantidade_da_linha_mercado(
            "C Mercado 3 V Mercado"), 3)
        self.assertIsNone(pb.quantidade_da_linha_mercado("Qtd: 2"))
        self.assertIsNone(pb.quantidade_da_linha_mercado("V Mercado"))
        leitura = pb.leitura_de_texto(
            "XP 2930144 - JOSEVAN\nWING27\nMercado\n1\nV Mercado\n"
            "Qtd: -\nprova smc 100")
        self.assertEqual(leitura.quantidade, 1)
        self.assertEqual(leitura.posicao_qtd, 0)

    def test_leitor_segunda_passada_linha_mercado_ampliada(self):
        textos = iter([
            "XP 2930144 - JOSEVAN\nWING27\nprova smc 100\nQtd:",
            "Mercado\n1\nV Mercado"])
        original = plataforma.ler_texto_da_imagem
        plataforma.ler_texto_da_imagem = lambda caminho: next(textos)
        try:
            recorte = pb.Imagem(494, 295, bytes([255] * 494 * 295 * 3))
            leitura = pb.LeitorOCRPlataforma()(recorte)
        finally:
            plataforma.ler_texto_da_imagem = original
        self.assertEqual(leitura.quantidade, 1)
        self.assertIn("XP 2930144", leitura.conta_rotulo)

    def test_leitura_de_texto_ocr(self):
        leitura = pb.leitura_de_texto(
            "Simulador\nWING27 -0,73%\nC Mercado 2 V Mercado\nQtd: 2\n"
            "Preço: 168.650\n"
            "<Nenhuma Estratégia>\nCancelada 11:59:28 C CSMG3 55,41 100")
        self.assertEqual(leitura.conta_rotulo, "Simulador")
        self.assertEqual(leitura.ativo, "WING27")
        self.assertEqual(leitura.quantidade, 2)
        self.assertEqual(leitura.posicao_qtd, 2)
        self.assertEqual(leitura.ordens[0]["ativo"], "CSMG3")
        self.assertEqual(pb.classificar_conta("XP 2930144"), "real")
        sim = pb.leitura_de_texto(
            "Sim 70237203 - Josevan\nWING27\nQtd: -\nprova smc 100")
        self.assertEqual(sim.conta_rotulo, "Sim 70237203 - Josevan")
        self.assertEqual(sim.posicao_qtd, 0)
        self.assertIn("prova smc 100", sim.estrategia)
        self.assertEqual(pb.classificar_conta(""), "ilegivel")

    @unittest.skipUnless(os.environ.get("PROFIT_CAPTURA_TESTE"),
                         "sem captura real apontada")
    def test_captura_real_xp_sem_calibracao_bloqueia(self):
        with open(os.environ["PROFIT_CAPTURA_TESTE"], "rb") as f:
            imagem = pb.ler_png(f.read())
        self.assertEqual((imagem.largura, imagem.altura), (1920, 1032))
        # Referência sem âncoras/rótulo calibrado bloqueia; conta real só
        # confere quando ela é a conta calibrada.
        ok, motivos, _ = pb.verificar_calibracao(
            imagem, pb.calibracao_referencia())
        self.assertFalse(ok)
        leitura = pb.leitura_de_texto("XP 2930144 - JOSEVAN\nWING27\nQtd: 1")
        motivos = pb.conferir_pre_clique(
            leitura, pb.calibracao_referencia(), "WING27", 1)
        self.assertTrue(motivos)


class TestCapturaCoberta(unittest.TestCase):
    def test_quadro_preto_com_icone_e_captura_falhada(self):
        try:
            from PIL import Image, ImageDraw
        except Exception:
            self.skipTest("PIL indisponível neste ambiente")
        img = Image.new("RGB", (800, 500), (0, 0, 0))
        ImageDraw.Draw(img).rectangle((380, 220, 420, 260),
                                      fill=(240, 240, 240))
        self.assertTrue(plataforma.imagem_parece_preta_com_icone(img))
        grafico = Image.new("RGB", (800, 500), (245, 245, 245))
        self.assertFalse(plataforma.imagem_parece_preta_com_icone(grafico))



class TestAtivoDaBoleta(unittest.TestCase):
    def test_nome_curto_volta_ao_da_boleta(self):
        import main_app
        self.assertEqual(main_app.normalizar_simbolo_contrato("WING27"), "WING7")
        self.assertEqual(main_app.ativo_para_a_boleta("WING7", "WING27"), "WING27")

    def test_contrato_diferente_nao_e_trocado(self):
        import main_app
        self.assertEqual(main_app.ativo_para_a_boleta("WINJ7", "WING27"), "WINJ7")
        self.assertEqual(main_app.ativo_para_a_boleta("WING7", None), "WING7")


class TestQuantidadeDaBoleta(unittest.TestCase):
    def test_quantidade_diferente_e_preparada_e_envia(self):
        rotulo = "XP 2930144 - JOSEVAN"
        calib = calibrar_cena(rotulo, "real", "prova smc 100")
        antes = leitura_simulador(conta_rotulo=rotulo, quantidade=1,
                                  estrategia="prova smc 100",
                                  texto_bruto=rotulo)
        depois = leitura_simulador(
            conta_rotulo=rotulo, quantidade=3, posicao_qtd=3,
            estrategia="prova smc 100",
            ordens=[dict(ORDEM_ANTIGA), ordem_nova("executada", qtd=3)])
        cenario = Cenario(leitura=antes, fila_pos=[depois])
        ex = cenario.executor(calib=calib)
        self.assertTrue(ex.conferir_conta("WING27", 3)[0])
        resultado = ex.enviar_intencao(pe.IntencaoOrdemProfit(
            conta_id="conta_b3_profit", ativo="WING27", lado="compra",
            quantidade=3, entry=168650, stop=168550, alvo=168850,
            ambiente="real", id_interno="id-qtd"))
        self.assertEqual(cenario.digitados, [("quantidade", "3")])
        self.assertEqual(resultado["entrada"]["status"], "executada")

    def test_digitar_seleciona_o_campo_antes(self):
        from unittest import mock
        with mock.patch("ctypes.windll", create=True) as windll:
            windll.user32.VkKeyScanW.return_value = 0x33
            pb.ClicadorWin32.digitar(None, "3")
        teclas = [c.args[0] for c in windll.user32.keybd_event.call_args_list]
        self.assertEqual(teclas,
                         [0x24, 0x24, 0x10, 0x23, 0x23, 0x10, 0x33, 0x33])


class TestLeituraDeOrdemEPosicao(unittest.TestCase):
    def test_ordem_aberta_barra_nova_entrada(self):
        lida = pb.leitura_de_texto("Status\nAberta\nRes. Aberto:")
        self.assertEqual([o["status"] for o in lida.ordens], ["trabalhando"])
        calib = calibrar_cena()
        motivos = pb.conferir_pre_clique(
            leitura_simulador(ordens=lida.ordens), calib, "WING27", 2,
            posicao_esperada=0)
        self.assertTrue(any("ordem aberta" in m for m in motivos), motivos)

    def test_traco_e_zerado_e_digito_nao(self):
        cinza = (217, 217, 217)
        traco = pb.imagem_sintetica(494, 295, cinza,
                                    [(466, 93, 472, 95, (60, 60, 60))])
        digito = pb.imagem_sintetica(494, 295, cinza,
                                     [(466, 88, 472, 98, (60, 60, 60))])
        vazio = pb.imagem_sintetica(494, 295, cinza, [])
        self.assertTrue(pb.traco_de_posicao_zerada(traco))
        self.assertFalse(pb.traco_de_posicao_zerada(digito))
        self.assertFalse(pb.traco_de_posicao_zerada(vazio))

if __name__ == "__main__":
    unittest.main()
