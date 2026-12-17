"""Fluxo da emissão do DAS com telas simuladas (sem Domínio)."""
import sys
import tempfile
import types
from pathlib import Path

sys.modules.setdefault("pyautogui", types.SimpleNamespace(FAILSAFE=True, PAUSE=0))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import orbi.dominio as d  # noqa: E402
from orbi import config  # noqa: E402
from orbi.rotinas import das as m  # noqa: E402

XIS, VX = (1042, 223), (1085, 128)
TMP = Path(tempfile.mkdtemp())
d.trazer_para_frente = lambda t: None
d.trocar_empresa = lambda t, c: None
d.fechar_janelas_abertas = lambda t: None
m.EmitirDas._abrir = lambda self, t: XIS
m.EmitirDas._pasta_local = lambda self, a, mes: TMP / "Desktop" / "Simples Nacional" / f"{mes:02d}.{a}"
m.EmitirDas._no_dominio = lambda self, t, c: "M:" + str(c)
m._janela = lambda t, *tr: VX


def W(txt, x=600, y=330):
    return [(w, x + i * 40, y, 30, 12, 0) for i, w in enumerate(txt.split())]


class Tela:
    def __init__(self, simular_existe=False):
        self.cfg = config.carregar()
        self.cfg["resolucao"] = (1366, 768)
        self.estado = "inicio"
        self.marc = set()
        self.mes = ""
        self.cl = []
        self.digitado = ""
        self.nome_esperado = "EMPRESA TESTE LTDA"

    def clicar_em(self, x, y, espera=None):
        self.cl.append((x, y, self.estado))
        o = (x - XIS[0], y - XIS[1])
        if o in (m.D_PROCURACAO, m.D_GUIA):
            self.marc.add(o)
        elif o == m.D_OK:
            self.estado = "aviso"
        elif (x, y) == m.C_OK and self.estado == "cert":
            self.estado = "pergunta"
        elif self.estado == "aviso" and y > 330:
            self.estado = "cert"
        elif self.estado == "pergunta":
            self.estado = "nao" if x > 760 else "guia"
        elif (x - VX[0], y - VX[1]) == m.V_SALVAR and self.estado == "guia":
            self.estado = "salvar"

    def palavras(self, r):
        return {"aviso": W("de acordo com as alteracoes verifique deseja prosseguir com a emissao do das?")
                + [("yes", 640, 400, 25, 12, 1), ("no", 730, 400, 20, 12, 1)],
                "cert": W("certificados selecione um certificado para autenticacao view certificate", 10, 40),
                "pergunta": W("periodo 11/2026 atencao dados gerados com sucesso! deseja salvar as informacoes e gerar a guia?")
                + [("yes", 700, 440, 30, 12, 1), ("no", 790, 440, 30, 12, 1)],
                "guia": W("pgdf57c_tr.pdf publicar anexar fechar", 300, 600),
                "salvar": W("save as file name: save cancel", 300, 500)}.get(self.estado, [])

    def teclas(self, *k):
        if k == ("enter",) and self.estado == "salvar":
            p = Path(self.digitado[2:])
            p.write_bytes(b"%PDF")
            self.estado = "salvo"

    def digitar(self, txt, espera=None):
        if self.estado == "salvar":
            self.digitado = txt
        else:
            self.mes = f"{txt[:2]}/{txt[2:]}"

    colar = digitar

    def ler(self, r, **k):
        return self.mes if r[2] == 64 else ""

    def aguardar(self, f, s, intervalo=0.3):
        return f()

    def escuros_em(self, x, y):
        if self.estado == "guia" and y == VX[1] + 61:
            return 81
        return 20 if (x - XIS[0], y - XIS[1]) in self.marc else 0

    def botoes_fechar(self, r):
        return []

    def log(self, s):
        print("   ", s)

    def aguardar(self, f, s, intervalo=0.3):
        return f()

    def dormir(self, s):
        pass

    def foto(self, n):
        pass


r = m.EmitirDas()
r.competencia = ((2026, 11), (2026, 11))
t = Tela()
res = r.executar_empresa(t, "704", False)
print(res)
alvo = TMP / "Desktop" / "Simples Nacional" / "11.2026" / "EMPRESA TESTE LTDA - DAS - 11-2026.pdf"
assert alvo.exists(), res
print("ok: guia salva")

t = Tela()
res = r.executar_empresa(t, "704", True)
assert "simulado" in res and t.estado == "nao", (res, t.estado)
print("ok: simulação responde Não")

from orbi.rotinas.base import Resultado  # noqa: E402
r.ao_terminar([Resultado("704", "salva"), Resultado("12", "NÃO FEITA: A tela 'DAS' não abriu. (tela salva: x.png)", False)],
              {"12": "OUTRA EMPRESA LTDA"}, False, print)
txt = next((TMP / "Desktop" / "Simples Nacional" / "11.2026").glob("Não emitidas*.txt")).read_text("utf-8-sig")
assert "12 - OUTRA EMPRESA LTDA - A tela 'DAS' não abriu." in txt, txt
print("ok: lista de não emitidas")

# ---- Central de Soluções: bloqueio da Receita e certificado valem para todas as empresas ----
import datetime as _dt  # noqa: E402
from orbi.rotinas import das as _das  # noqa: E402
assert "18h" in _das._problema_geral("impedido por protecao captcha. comportamento de robo bloqueado no periodo")
assert "certificado" in _das._problema_geral("o(s) contador(es) x nao possui(em) certificado digital instalado")
assert _das._problema_geral("hcaptcha marque a caixa") == ""
e = _das.EmitirDas()
assert e.aviso_antes(_dt.datetime(2026, 12, 17, 10, 0)) and not e.aviso_antes(_dt.datetime(2026, 12, 17, 19, 0))
assert not e.aviso_antes(_dt.datetime(2026, 12, 19, 10, 0))      # sábado
print("ok: bloqueio da Receita e aviso de horário")
