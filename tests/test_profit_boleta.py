"""Boleta Profit por coordenada+imagem, só simulador. Fakes: nenhum clique
real, nenhuma ordem. Imagens sintéticas geradas aqui; captura real salva
(conta XP) entra só se PROFIT_CAPTURA_TESTE apontar para o PNG, e tem de
bloquear."""
import copy
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import estacoes
import profit_boleta as pb
import profit_envio as pe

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


def calibrar_cena():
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
        rotulo_simulador_exato="Simulador",
        estrategia_esperada="<Nenhuma Estratégia>",
        zona_exclusao_px=(720, 0, 800, 600),
        origem="sintetica teste")


def leitura_simulador(**kw):
    base = dict(conta_rotulo="Simulador", ativo="WING27", quantidade=2,
                preco=168650.0, estrategia="<Nenhuma Estratégia>",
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

    def executor(self, registro_path=None, **kw):
        return pb.ExecutorBoletaSimulador(
            calibrar_cena(), self.capturador, self.leitor, self,
            registro_path=registro_path,
            alerta=self.alertas.append, relogio=self.relogio,
            espera=lambda _s: None, capturas_pos=2, **kw)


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
            self.assertEqual(calib.rotulo_simulador_exato, "Simulador")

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

    def test_conta_xp_real_bloqueia_sem_clique(self):
        leitura = leitura_simulador(
            conta_rotulo="XP 2930144 - JOSEVAN",
            texto_bruto="XP 2930144 - JOSEVAN\nWING27\nQtd: 2")
        motivos = self._bloqueia(Cenario(leitura=leitura))
        self.assertTrue(any("REAL" in m for m in motivos))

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
            ordens=[dict(ORDEM_ANTIGA),
                    ordem_nova("executada", lado="venda", preco=168850.0)])
        pos_stop = leitura_simulador(
            ordens=[dict(ORDEM_ANTIGA),
                    ordem_nova("trabalhando", lado="venda",
                               preco=168550.0)])
        cenario = Cenario(fila_pos=[pos_alvo, pos_stop])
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


def cfg_pronta(rota="boleta_simulador", ambiente="simulador"):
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
        "prova_simulador_ok": True,
        "prova_simulador_registro": "2026-12-28 simulador boleta ok"})
    return cfg


class TestPortoesBoleta(unittest.TestCase):
    def test_boleta_so_liga_com_simulador_conferido(self):
        cfg = cfg_pronta()
        ok, faltas, _ = pe.tentar_ligar_profit(cfg)
        self.assertFalse(ok)
        self.assertTrue(any("simulador conferido" in f for f in faltas))
        ok, faltas, novo = pe.tentar_ligar_profit(
            cfg, boleta_estado={"ok": True, "motivos": []})
        self.assertTrue(ok, faltas)
        self.assertTrue(novo["profit_envio"]["habilitado"])

    def test_boleta_real_nunca_liga(self):
        cfg = cfg_pronta(ambiente="real")
        ok, faltas, _ = pe.tentar_ligar_profit(
            cfg, boleta_estado={"ok": True, "motivos": []})
        self.assertFalse(ok)
        self.assertTrue(any("só simulador" in f for f in faltas))

    def test_boleta_sem_margem_ou_prova_nao_liga(self):
        cfg = cfg_pronta()
        cfg["profit_envio"]["prova_simulador_ok"] = False
        ok, _f, _n = pe.tentar_ligar_profit(
            cfg, boleta_estado={"ok": True, "motivos": []})
        self.assertFalse(ok)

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
    def test_leitura_de_texto_ocr(self):
        leitura = pb.leitura_de_texto(
            "Simulador\nWING27 -0,73%\nQtd: 2\nPreço: 168.650\n"
            "<Nenhuma Estratégia>\nCancelada 11:59:28 C CSMG3 55,41 100")
        self.assertEqual(leitura.conta_rotulo, "Simulador")
        self.assertEqual(leitura.ativo, "WING27")
        self.assertEqual(leitura.quantidade, 2)
        self.assertEqual(leitura.ordens[0]["ativo"], "CSMG3")
        self.assertEqual(pb.classificar_conta("XP 2930144"), "real")
        self.assertEqual(pb.classificar_conta(""), "ilegivel")

    @unittest.skipUnless(os.environ.get("PROFIT_CAPTURA_TESTE"),
                         "sem captura real apontada")
    def test_captura_real_xp_bloqueia(self):
        with open(os.environ["PROFIT_CAPTURA_TESTE"], "rb") as f:
            imagem = pb.ler_png(f.read())
        self.assertEqual((imagem.largura, imagem.altura), (1920, 1032))
        # Referência sem âncoras/rótulo calibrado já bloqueia; e o texto da
        # conta naquela captura é real, bloqueio permanente.
        ok, motivos, _ = pb.verificar_calibracao(
            imagem, pb.calibracao_referencia())
        self.assertFalse(ok)
        leitura = pb.leitura_de_texto("XP 2930144 - JOSEVAN\nWING27\nQtd: 1")
        motivos = pb.conferir_pre_clique(
            leitura, pb.calibracao_referencia(), "WING27", 1)
        self.assertTrue(any("REAL" in m for m in motivos))


if __name__ == "__main__":
    unittest.main()
