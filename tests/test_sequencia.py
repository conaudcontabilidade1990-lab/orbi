"""Rotina em sequência com etapas falsas (sem Domínio)."""
import sys
import types
from pathlib import Path

sys.modules.setdefault("pyautogui", types.SimpleNamespace(FAILSAFE=True, PAUSE=0))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import orbi.dominio as d  # noqa: E402
from orbi.rotinas.base import Rotina  # noqa: E402
from orbi.rotinas.sequencia import Sequencia  # noqa: E402
from orbi.tela import Parar, Pular  # noqa: E402

d.trazer_para_frente = lambda t: None
chamadas = []


class Falsa(Rotina):
    def __init__(self, id_, erro=None, usa_periodo=False):
        self.id, self.nome, self.erro, self.usa_periodo = id_, id_, erro, usa_periodo
        self.usa_competencia = True
        self.competencia = self.periodo = None

    def executar_empresa(self, t, codigo, simular):
        chamadas.append((self.id, codigo, self.competencia, getattr(self, "periodo", None)))
        if self.erro:
            raise self.erro
        return "ok"

    def depois_do_erro(self, t):
        chamadas.append(("limpeza", self.id))


class T:
    def log(self, m):
        print("   ", str(m).encode("ascii", "replace").decode())

    def foto(self, n):
        return Path(n + ".png")


das_lista = []
das = Falsa("emitir_das", erro=Parar("Outros dados"))
das.ao_terminar = lambda res, nomes, sim, log: das_lista.extend(res)
cat = [Falsa("importar_xml"), Falsa("parcelas_todas"), Falsa("baixas_todas", usa_periodo=True),
       Falsa("regerar_lancamentos"), das]
s = Sequencia(cat)
s.definir_passos(["emitir_das", "parcelas_todas", "baixas_todas"])     # a ordem é sempre a do fechamento
assert s.passos == ["parcelas_todas", "baixas_todas", "emitir_das"], s.passos
assert s.usa_periodo and s.usa_competencia and not s.usa_pasta_xml
s.competencia, s.periodo = ((2026, 11), (2026, 11)), ("ini", "fim")
res = s.executar_empresa(T(), "10", False)
print(res)
assert [c[0] for c in chamadas] == ["parcelas_todas", "baixas_todas", "emitir_das", "limpeza"], chamadas
assert chamadas[1][3] == ("ini", "fim") and chamadas[0][2] == ((2026, 11), (2026, 11))
assert "NÃO emitido" in res
s.ao_terminar([], {}, False, print)
assert len(das_lista) == 1 and das_lista[0].empresa == "10"
print("ok: sequência e DAS que não para a rodada")

cat[1].erro = Pular("empresa inativa")
try:
    s.executar_empresa(T(), "11", False)
    raise AssertionError("devia pular")
except Pular:
    print("ok: empresa inacessível pula a empresa inteira")
cat[1].erro = None
cat[2].erro = Parar("tela não abriu")
try:
    s.executar_empresa(T(), "12", False)
    raise AssertionError("devia subir o erro para o app")
except Parar:
    print("ok: erro numa etapa sobe para o app (que pula a empresa e segue)")

# avisos de cada etapa para a linha do tempo e a Visão do mês
cat[2].erro = None
eventos = []
s.ao_etapa = lambda c, e, st, txt: eventos.append((c, e, st))
t = T()
t.avisos = []
s.executar_empresa(t, "13", False)
assert eventos[:4] == [("13", "parcelas_todas", "rodando"), ("13", "parcelas_todas", "sucesso"),
                       ("13", "baixas_todas", "rodando"), ("13", "baixas_todas", "sucesso")], eventos
assert eventos[-1] == ("13", "emitir_das", "erro") and t.avisos, (eventos, t.avisos)
cat[1].erro = Parar("tela não abriu")
eventos.clear()
try:
    s.executar_empresa(T(), "14", False)
except Parar:
    pass
assert eventos == [("14", "parcelas_todas", "rodando"), ("14", "parcelas_todas", "erro")], eventos
cat[1].erro = None
print("ok: avisos de cada etapa (linha do tempo)")

# Visão do mês: competências, coluna de cada rotina e o registro mais recente
import datetime as dt  # noqa: E402
from orbi import historico_mes as hm  # noqa: E402
assert hm.competencias(((2026, 11), (2027, 1))) == ["2026-11", "2026-12", "2027-01"]
assert hm.competencias(None, (dt.date(2026, 1, 1), dt.date(2026, 3, 15))) == ["2026-01", "2026-02", "2026-03"]
assert hm.competencias(None, None, dt.date(2026, 1, 10)) == ["2025-12"]
assert [hm.coluna_de(x) for x in ("importar_xml", "parcelas_todas", "saidas", "baixas_entradas",
                                  "regerar_lancamentos", "emitir_das", "separar_xml")] == \
    ["xml", "parcelas", "parcelas", "baixas", "regerar", "das", None]
regs = [{"quando": "2026-12-01T08:00:00", "empresa": "10", "coluna": "das", "status": "erro", "comps": ["2026-11"]},
        {"quando": "2026-12-02T08:00:00", "empresa": "10", "coluna": "das", "status": "sucesso", "comps": ["2026-11"]},
        {"quando": "2026-12-02T09:00:00", "empresa": "11", "coluna": "xml", "status": "sucesso", "comps": ["2026-10"]}]
m = hm.montar(regs, "2026-11")
assert list(m) == ["10"] and m["10"]["das"]["status"] == "sucesso", m
from orbi.pagina_mes import falta  # noqa: E402
assert falta(m["10"], ["xml", "das"]) == ["xml"] and falta({}, ["das"]) == ["das"]
print("ok: visão do mês")
