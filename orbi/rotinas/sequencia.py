"""Rotina em sequência: várias rotinas na mesma empresa, em ordem, numa rodada só.

As etapas são marcadas na tela Executar (e guardadas no agendamento, quando agendada). A ordem é sempre
a do fechamento: importar XML → gerar parcelas → baixar parcelas → regerar lançamentos → emitir DAS.
- Empresa que não pode ser acessada (Pular): pula a empresa inteira.
- Erro numa etapa (Parar): pula o resto daquela empresa e segue para a próxima — o DAS só anota a empresa
  como não emitida e continua (igual à rotina do DAS).
- ao_etapa(codigo, etapa, estado, texto): avisa a tela de cada etapa (linha do tempo e Visão do mês).
"""
from .. import dominio as d
from ..tela import Parar, PararRodada, Pular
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
        self.ao_etapa = None

    # ---- etapas escolhidas ----
    def definir_passos(self, ids):
        escolhidos = [p for p in ORDEM if p in (ids or []) and p in self._catalogo]
        self.passos = escolhidos or [p for p in ORDEM if p in self._catalogo]

    def etapas(self):
        return [self._catalogo[p] for p in self.passos]

    @property
    def descricao(self):
        return ("Roda as etapas marcadas na mesma empresa, em ordem, antes de passar para a próxima. "
                "Erro numa etapa pula o resto daquela empresa e segue.")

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

    def aviso_antes(self, agora):
        return " ".join(a for a in (r.aviso_antes(agora) for r in self.etapas()) if a)

    def _avisar(self, codigo, etapa, estado, texto=""):
        if self.ao_etapa:
            try:
                self.ao_etapa(codigo, etapa, estado, texto)
            except Exception:       # noqa: BLE001 — a tela nunca atrapalha a rotina
                pass

    def executar_empresa(self, t, codigo, simular):
        self._das_falhas = getattr(self, "_das_falhas", [])
        partes = []
        for r in self.etapas():
            self._avisar(codigo, r.id, "rodando")
            avisos_antes = len(getattr(t, "avisos", []) or [])
            self._preparar(r)
            rotulo = ROTULOS.get(r.id, r.nome)
            t.log(f"  ▸ {rotulo}")
            if r.usa_dominio:
                d.trazer_para_frente(t)
            try:
                res = r.executar_empresa(t, codigo, simular)
            except Parar as e:
                if r.id != "emitir_das" or isinstance(e, (Pular, PararRodada)):
                    self._avisar(codigo, r.id, "erro", str(e))
                    raise
                t.foto(f"das_{codigo}")
                try:
                    r.depois_do_erro(t)
                except Exception:       # noqa: BLE001 — limpeza é só tentativa
                    pass
                self._das_falhas.append(Resultado(codigo, f"NÃO FEITA: {e}", False))
                res = f"NÃO emitido — {e}"
                if isinstance(getattr(t, "avisos", None), list):
                    t.avisos.append(f"DAS não emitido: {e}")
                self._avisar(codigo, r.id, "erro", str(e))
            else:
                novos = len(getattr(t, "avisos", []) or []) > avisos_antes
                self._avisar(codigo, r.id, "advertencia" if novos else "sucesso", str(res))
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
