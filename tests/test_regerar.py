"""Fluxo do Regerar Lançamentos Contábeis com uma tela simulada (sem Domínio)."""
import sys
import types
from pathlib import Path

sys.modules.setdefault("pyautogui", types.SimpleNamespace(FAILSAFE=True, PAUSE=0))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import orbi.dominio as d  # noqa: E402
from orbi import config  # noqa: E402
from orbi.rotinas import regerar as rg  # noqa: E402

XIS = (1124, 142)
d.trazer_para_frente = lambda t: None
d.trocar_empresa = lambda t, c: None
rg._janela = lambda t: XIS
rg.RegerarLancamentos._abrir = lambda self, t: XIS
rg.time.time = (lambda c=[0]: (c.__setitem__(0, c[0] + 5), c[0])[1])


class Tela:
    def __init__(self, msg_regerar="", msg_gravar="gravados com sucesso"):
        self.cfg = config.carregar()
        self.cfg["resolucao"] = (1366, 768)
        self.marcadas = {(-491, 52), (-491, 71), (-491, 193)}   # Baixas: Saídas veio marcada (deve desmarcar)
        self.datas = {}
        self.campo = None
        self.cl = []
        self.estado = "parado"     # parado -> regerando -> regerado -> gravando -> gravado
        self.passos = 0
        self.msg_regerar, self.msg_gravar = msg_regerar, msg_gravar
        self.log = lambda m: print("   ", m)

    def off(self, x, y):
        return (x - XIS[0], y - XIS[1])

    def clicar(self, n, espera=None):
        self.cl.append(n)

    def clicar_em(self, x, y, espera=None):
        o = self.off(x, y)
        self.cl.append(o)
        if o in (rg.R_DATA_INI, rg.R_DATA_FIM):
            self.campo = o
        elif o == rg.R_REGERAR:
            assert self.estado == "parado", "clicou Regerar duas vezes"
            self.estado, self.passos = "regerando", 0
        elif o == rg.R_GRAVAR:
            assert self.estado == "regerado", "clicou Gravar fora de hora"
            self.estado, self.passos = "gravando", 0
        elif o == rg.R_FECHAR:
            self.estado = "fechado"
        else:
            self.marcadas ^= {o}

    def teclas(self, *k):
        if k == ("enter",) and self.estado == "msg_gravado":
            self.estado = "gravado"

    def digitar(self, txt, espera=None):
        self.datas[self.campo] = f"{txt[:2]}/{txt[2:4]}/{txt[4:]}"

    def dormir(self, s):
        if self.estado in ("regerando", "gravando"):
            self.passos += 1
            if self.passos > 4:
                if self.estado == "regerando":
                    self.estado = "regerado"
                else:
                    self.estado = "msg_gravado" if self.msg_gravar else "gravado"

    def ler(self, regiao, **k):
        if isinstance(regiao, tuple) and regiao[2] in (82, 68):
            alvo = rg.R_DATA_INI if regiao[1] - XIS[1] < 60 else rg.R_DATA_FIM
            return self.datas.get(alvo, "")
        if self.estado == "msg_gravado":
            return "lancamentos gravados com sucesso"
        return "janela"

    def escuros_em(self, x, y):
        o = self.off(x, y)
        if o[0] in (-858, -491):
            return 30 if o in self.marcadas else 0
        if o[1] == rg.R_GRAVAR[1]:
            return 10 if self.estado in ("regerado",) else 0
        return 0

    def aguardar(self, cond, timeout, intervalo=0.25):
        return cond()

    def ocupado(self):
        return False

    def foto(self, n):
        pass


r = rg.RegerarLancamentos()
r.competencia = ((2026, 9), (2026, 10))
t = Tela()
res = r.executar_empresa(t, "1", False)
print(res)
assert res.startswith("regerado e gravado (01/09/2026 a 31/10/2026)"), res
assert t.marcadas == {(-491, 52), (-491, 71), (-858, 179), (-858, 198), (-858, 217)}, t.marcadas
assert t.cl.count(rg.R_REGERAR) == 1 and t.cl.count(rg.R_GRAVAR) == 1
print("ok: regerar e gravar")

t = Tela()
res = r.executar_empresa(t, "1", True)
assert "SIMULAÇÃO" in res and rg.R_REGERAR not in t.cl and rg.R_GRAVAR not in t.cl, res
print("ok: simulação não regera")

# ---- Central de Soluções: período longo mês a mês; erro de volume tenta de novo mês a mês ----
import datetime as _dt  # noqa: E402
assert rg.meses(_dt.date(2026, 1, 1), _dt.date(2026, 3, 31)) == [
    (_dt.date(2026, 1, 1), _dt.date(2026, 1, 31)), (_dt.date(2026, 2, 1), _dt.date(2026, 2, 28)),
    (_dt.date(2026, 3, 1), _dt.date(2026, 3, 31))]


class TelaVarias(Tela):
    """Volta ao estado inicial quando a tela é aberta de novo (uma passada por mês)."""

    def __init__(self, volume_uma_vez=False, **k):
        super().__init__(**k)
        self.volume = volume_uma_vez
        self.regerados = 0

    def clicar_em(self, x, y, espera=None):
        o = self.off(x, y)
        if o == rg.R_DATA_INI and self.estado in ("fechado", "gravado"):
            self.estado = "parado"
        if o == rg.R_REGERAR:
            self.regerados += 1
        super().clicar_em(x, y, espera)

    def ler(self, regiao, **k):
        if self.volume and self.estado == "regerando" and self.passos > 2 and not \
                (isinstance(regiao, tuple) and regiao[2] in (82, 68)):
            return "erro ao criar processo"
        return super().ler(regiao, **k)

    def teclas(self, *k):
        if k == ("enter",) and self.volume and self.estado == "regerando":
            self.volume, self.estado = False, "parado"
        super().teclas(*k)


r.competencia = ((2026, 1), (2026, 6))          # 6 meses: mês a mês direto
t = TelaVarias()
res = r.executar_empresa(t, "1", False)
print(res)
assert "mês a mês" in res and t.regerados == 6 and t.cl.count(rg.R_GRAVAR) == 6, (res, t.regerados)
print("ok: período longo regerado mês a mês")

r.competencia = ((2026, 9), (2026, 10))         # 2 meses, mas o Domínio reclama do volume
t = TelaVarias(volume_uma_vez=True)
res = r.executar_empresa(t, "1", False)
print(res)
assert "mês a mês" in res and t.regerados == 3, (res, t.regerados)
print("ok: erro de volume tenta de novo mês a mês")
