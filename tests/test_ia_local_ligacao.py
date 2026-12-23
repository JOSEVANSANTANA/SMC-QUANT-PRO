"""LIGACAO DA IA LOCAL NA CADEIA (21/12/2026) — Gemini, OpenRouter, local.

Prova offline, sem Ollama real e sem tocar no motor em operacao:
- ordem da cadeia no fonte (Gemini, depois OpenRouter, depois local);
- modelo padrao qwen3-vl:8b-instruct e preferencia entre instalados;
- chamada local com num_ctx 8192, num_predict e timeout largo (carga fria);
- prompt em camadas com valores vivos da config e memoria selecionada;
- segredo nunca entra no prompt;
- geometria invalida da prova (entrada = stop = alvos) barrada pela trava;
- Ollama fora do ar degrada limpo, devolvendo motivo sem levantar.
"""

import base64
import json
import os
import tempfile
import unittest
from io import BytesIO

from harness import carregar, fonte_do_arquivo, requests_ou_pular


def _ns():
    requests = requests_ou_pular()
    return carregar(
        ["_RAM_NAO_INFORMADA", "MODELO_VISAO_LOCAL", "MODELO_VISAO_LOCAL_LEVE",
         "modelo_visao_recomendado", "LADO_MAX_VISAO_LOCAL",
         "_b64_da_imagem", "_MARCAS_DE_VISAO",
         "tem_modelo_de_visao", "modelo_de_visao_instalado",
         "CHAVES_DA_ANALISE", "_CONTRATO_JSON_LOCAL",
         "prompt_para_visao_local", "remover_segredos_do_prompt",
         "valores_vivos_ia_local", "_ler_json_para_prompt", "_compacto_prompt_local",
         "selecao_memoria_ia_local", "montar_prompt_ia_local",
         "analise_local_valida", "validar_coerencia_sinal_ia",
         "analisar_grafico_local", "_num_gb_de_ram", "ia_local_no_ar",
         "_keep_alive_do_ciclo"],
        stubs={"requests": requests, "base64": base64, "BytesIO": BytesIO,
               "Image": _Image(), "carregar_config": lambda: {}})


def _Image():
    try:
        from PIL import Image
        return Image
    except Exception:
        return type("Image", (), {"LANCZOS": 1})


class _ImagemFalsa:
    def convert(self, _modo):
        return self

    def save(self, saida, **_kw):
        saida.write(b"\xff\xd8\xffGRAFICO-DE-TESTE")


class _Resp:
    def __init__(self, status, corpo):
        self.status_code = status
        self._corpo = corpo
        self.text = json.dumps(corpo)

    def json(self):
        return self._corpo


class _RequestsFalso:
    """Registra a chamada e responde como o Ollama, sem rede."""

    def __init__(self, modelos, resposta):
        self.modelos = modelos
        self.resposta = resposta
        self.post_recebido = None
        self.timeout_recebido = None

        class _Exc:
            class Timeout(Exception):
                pass
        self.exceptions = _Exc

    def get(self, url, timeout=None):
        return _Resp(200, {"models": [{"name": m} for m in self.modelos]})

    def post(self, url, json=None, timeout=None):
        self.post_recebido = json
        self.timeout_recebido = timeout
        return _Resp(200, {"response": self.resposta, "done": True})


class _RequestsForaDoAr:
    class exceptions:
        class Timeout(Exception):
            pass

    def get(self, url, timeout=None):
        raise ConnectionError("recusado")

    def post(self, url, json=None, timeout=None):
        raise AssertionError("nao pode chamar generate com Ollama fora")


CONFIG_TESTE = {
    "conta_ativa": "c1",
    "intervalo_minutos": 5,
    "hora_inicio": "19:55",
    "hora_fim": "17:00",
    "gemini_api_key_enc": "SEGREDO-QUE-NAO-PODE-IR",
    "chave_openrouter_enc": "OUTRO-SEGREDO",
    "contas": [{"id": "c1", "nome": "legacy1",
                "plano_trading": {"risco_pct": 1.0, "max_contratos": 10,
                                  "perfil_apex": "25k-pa", "margem": 25000,
                                  "meta_alvo": 1510, "drawdown_maximo": 1000,
                                  "rr_minimo": 2.0, "probabilidade_minima": 55,
                                  "min_ticks_stop": 8}}],
}


def _pasta_com_memoria():
    pasta = tempfile.mkdtemp(prefix="smc-ia-local-")
    dados = {
        "memoria_evolutiva_real.json": {
            "buckets": {"MES BUY": {"wins": 5, "losses": 0, "soma_r": 12}},
            "feedback_ciclo_por_ativo": {"MES": "stop abaixo de 28 ticks e ruido"},
            "sombra_ativa": {"ativo": "MES", "direcao": "BUY"},
        },
        "performance_db.json": [
            {"ativo": "MESH7", "direcao": "BUY", "entry": 7370, "stop": 7364,
             "alvo": 7382, "resultado": "WIN", "r_multiplo": 2.0}],
        "positions_db.json": [
            {"status": "FECHADA", "ativo": "MESH7", "direcao": "SELL",
             "entry": 7378, "pnl_final": -160.0, "origem": "motor"}],
        "signals_log.json": [
            {"ativo": "MESH7", "direcao": "BUY", "entry": 7390, "stop": 7384.5,
             "tp1": 7401, "probabilidade": 62, "decisao": "ACATOU_COMPRA",
             "setup": "order block"}],
        "licoes_trader.json": ["nunca invente numeros"],
        "autocorrecao_historico.json": [
            {"tipo": "cota", "erro": "modelo em cooldown nao e tentado"}],
    }
    for nome, conteudo in dados.items():
        with open(os.path.join(pasta, nome), "w", encoding="utf-8") as f:
            json.dump(conteudo, f, ensure_ascii=False)
    return pasta


class TestCadeiaEModelo(unittest.TestCase):
    def test_ordem_gemini_openrouter_local_no_fonte(self):
        fonte = fonte_do_arquivo()
        i_gemini = fonte.index("client.models.generate_content(")
        i_or = fonte.index("analisar_grafico_openrouter(\n                                screenshot, PROMPT_FINAL)")
        i_local = fonte.index("bruto, porque = analisar_grafico_local(")
        self.assertLess(i_gemini, i_or)
        self.assertLess(i_or, i_local)

    def test_modelo_padrao_e_preferencia(self):
        ns = _ns()
        self.assertEqual(ns["MODELO_VISAO_LOCAL"], "qwen3-vl:8b-instruct")
        instalados = ["qwen3:8b", "qwen2.5vl:7b", "qwen3-vl:8b-instruct"]
        self.assertEqual(ns["modelo_de_visao_instalado"](instalados),
                         "qwen3-vl:8b-instruct")
        self.assertEqual(ns["modelo_de_visao_instalado"](["qwen3:8b", "qwen2.5vl:7b"]),
                         "qwen2.5vl:7b")
        self.assertIsNone(ns["modelo_de_visao_instalado"](["qwen3:8b"]))


class TestPromptEmCamadas(unittest.TestCase):
    def test_camadas_valores_vivos_e_memoria(self):
        ns = _ns()
        pasta = _pasta_com_memoria()
        prompt = ns["montar_prompt_ia_local"](
            "PEDIDO DO CICLO DE TESTE", config=CONFIG_TESTE,
            pasta_dados=pasta, ativo="MESH7")
        for trecho in ("IA LOCAL DE VISAO DA TIGER", "Sair em Mkt & Cxl",
                       "MOTOR INDEPENDENTE", "conta=legacy1", "risco_pct=1.0",
                       "max_contratos=10", "perfil_apex=25k-pa",
                       "BUCKETS DE APRENDIZADO", "PERFORMANCE DO ROBO",
                       "DIARIO REAL", "LICOES DO TRADER",
                       "PEDIDO DO CICLO DE TESTE"):
            self.assertIn(trecho, prompt, trecho)
        self.assertLessEqual(len(prompt), ns["ORCAMENTO_CHARS_PROMPT_LOCAL"] + 50)

    def test_segredo_nunca_entra(self):
        ns = _ns()
        pasta = _pasta_com_memoria()
        prompt = ns["montar_prompt_ia_local"](
            "chave: sk-or-v1-" + "a" * 64 + " senha=abc123 token: xyz789",
            config=CONFIG_TESTE, pasta_dados=pasta, ativo="MESH7")
        for segredo in ("SEGREDO-QUE-NAO-PODE-IR", "OUTRO-SEGREDO",
                        "sk-or-v1-" + "a" * 64, "abc123", "xyz789"):
            self.assertNotIn(segredo, prompt, segredo)


class TestChamadaLocal(unittest.TestCase):
    def test_num_ctx_timeout_e_prompt_montado(self):
        ns = _ns()
        resposta = json.dumps({
            "asset_symbol": "MESH7", "current_price": 7423.25,
            "market_analysis": "estrutura de alta", "confluence_factors": ["FVG"],
            "confidence_score": 70, "probabilidade": 60, "action": "HOLD",
            "entry_price": 7423.25, "stop_loss": 7415.0,
            "take_profit_1": 7440.0, "take_profit_2": 7450.0,
            "ledger_update": "sem posicao"})
        falso = _RequestsFalso(["qwen3:8b", "qwen3-vl:8b-instruct"], resposta)
        ns["requests"] = falso
        pasta = _pasta_com_memoria()
        bruto, porque = ns["analisar_grafico_local"](
            _ImagemFalsa(), "leia o grafico", config=CONFIG_TESTE,
            pasta_dados=pasta, ativo="MESH7")
        self.assertEqual(porque, "")
        self.assertIsNotNone(ns["analise_local_valida"](bruto))
        enviado = falso.post_recebido
        self.assertEqual(enviado["model"], "qwen3-vl:8b-instruct")
        self.assertEqual(enviado["options"]["num_ctx"], 8192)
        self.assertEqual(enviado["options"]["num_predict"], 700)
        self.assertLessEqual(enviado["options"]["temperature"], 0.2)
        self.assertGreaterEqual(falso.timeout_recebido, 180)
        self.assertIn("VALORES VIVOS", enviado["prompt"])
        self.assertIn("asset_symbol", enviado["prompt"])

    def test_ollama_fora_degrada_limpo(self):
        ns = _ns()
        ns["requests"] = _RequestsForaDoAr()
        bruto, porque = ns["analisar_grafico_local"](
            _ImagemFalsa(), "leia", timeout=3)
        self.assertIsNone(bruto)
        self.assertIn("fora do ar", porque)


class TestTravaDeGeometria(unittest.TestCase):
    def test_entrada_igual_stop_e_alvos_e_barrada(self):
        """A falha provada do modelo local em 21/12: entry=stop=tp=preco."""
        ns = _ns()
        sinal = {"action": "BUY", "entry_price": 7423.25,
                 "stop_loss": 7423.25, "take_profit_1": 7423.25,
                 "take_profit_2": 7423.25,
                 "market_analysis": "estrutura de alta",
                 "confluence_factors": ["order block bullish"]}
        coerente, acao, motivo = ns["validar_coerencia_sinal_ia"](sinal)
        self.assertFalse(coerente)
        self.assertEqual(acao, "HOLD")
        self.assertIn("geometria", motivo)


if __name__ == "__main__":
    unittest.main()
