"""Rotina em sequência: várias rotinas na mesma empresa, em ordem, numa rodada só.

As etapas são marcadas na tela Executar (e guardadas no agendamento, quando agendada). A ordem é sempre
a do fechamento: importar XML → gerar parcelas → baixar parcelas → regerar lançamentos → emitir DAS.
- Empresa que não pode ser acessada (Pular): pula a empresa inteira.
- Erro numa etapa (Parar): para a rodada, como nas rotinas sozinhas — exceto o DAS, que só anota a empresa
  como não emitida e segue (igual à rotina do DAS).
"""
from .. import dominio as d
from ..tela import Parar, Pular
from .base import Resultado, Rotina

ORDEM = ("importar_xml", "parcelas_todas", "baixas_todas", "regerar_lancamentos", "emitir_das")
ROTULOS = {"importar_xml": "Importar XML", "parcelas_todas": "Gerar parcelas",
           "baixas_todas": "Baixar parcelas", "regerar_lancamentos": "Regerar lançamentos",
           "emitir_das": "Emitir DAS"}


class Sequencia(Rotina):
    id = "sequencia"
    departamento = "fiscal"
    nome = "Sequência de rotinas (escolha as etapas)"

    def __init__(self, catalogo):
        self._catalogo = {r.id: r for r in catalogo if r.id in ORDEM}
        self.passos = [p for p in ORDEM if p in self._catalogo]
        self.competencia = None
        self.periodo = None
        self.pasta_base = ""

    # ---- etapas escolhidas ----
    def definir_passos(self, ids):
        escolhidos = [p for p in ORDEM if p in (ids or []) and p in self._catalogo]
        self.passos = escolhidos or [p for p in ORDEM if p in self._catalogo]

    def etapas(self):
        return [self._catalogo[p] for p in self.passos]

    @property
    def descricao(self):
        nomes = " → ".join(ROTULOS[p] for p in self.passos) or "nenhuma etapa"
        return ("Roda, na mesma empresa e em ordem, as etapas marcadas abaixo (trocando de empresa uma vez): "
                f"{nomes}. Erro numa etapa para a rodada (o DAS só anota a empresa como não emitida). "
                "Em simulação, cada etapa faz a sua simulação.")

    # o que a tela precisa pedir depende das etapas
    @property
    def usa_competencia(self):
        return any(r.usa_competencia for r in self.etapas())

    @property
    def usa_periodo(self):
        return any(getattr(r, "usa_periodo", False) for r in self.etapas())

    @property
    def usa_pasta_xml(self):
        return any(r.usa_pasta_xml for r in self.etapas())

    @property
    def precisa_regioes(self):
        out = []
        for r in self.etapas():
            out += list(getattr(r, "precisa_regioes", ()) or ())
        return tuple(dict.fromkeys(out))

    # ---- execução ----
    def _preparar(self, r):
        r.competencia = self.competencia
        if getattr(r, "usa_periodo", False):
            r.periodo = self.periodo
        if r.usa_pasta_xml:
            r.pasta_base = self.pasta_base

    def executar_empresa(self, t, codigo, simular):
        self._das_falhas = getattr(self, "_das_falhas", [])
        partes = []
        for r in self.etapas():
            self._preparar(r)
            rotulo = ROTULOS.get(r.id, r.nome)
            t.log(f"  ▸ {rotulo}")
            if r.usa_dominio:
                d.trazer_para_frente(t)
            try:
                res = r.executar_empresa(t, codigo, simular)
            except Parar as e:
                if r.id != "emitir_das" or isinstance(e, Pular):
                    raise
                t.foto(f"das_{codigo}")
                try:
                    r.depois_do_erro(t)
                except Exception:       # noqa: BLE001 — limpeza é só tentativa
                    pass
                self._das_falhas.append(Resultado(codigo, f"NÃO FEITA: {e}", False))
                res = f"NÃO emitido — {e}"
            t.log(f"    {rotulo}: {res}")
            partes.append(f"{rotulo}: {res}")
        return " · ".join(partes)

    def ao_terminar(self, resultados, nomes, simular, log):
        das = self._catalogo.get("emitir_das")
        falhas = getattr(self, "_das_falhas", [])
        self._das_falhas = []
        if das and "emitir_das" in self.passos:
            # lista de não emitidas: as empresas em que o DAS falhou e as que pararam antes dele
            extra = [r for r in resultados if not r.ok and r.empresa not in {f.empresa for f in falhas}]
            if falhas or extra:
                das.competencia = self.competencia
                das.ao_terminar(falhas + extra, nomes, simular, log)
