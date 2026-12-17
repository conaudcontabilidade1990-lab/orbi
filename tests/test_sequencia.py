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
    raise AssertionError("devia parar")
except Parar:
    print("ok: erro numa etapa para a rodada")
