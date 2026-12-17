"""Resumo do dia por e-mail: agrupa por destinatário, monta o texto e respeita o horário."""
import datetime as dt
import sys
import tempfile
import types
from pathlib import Path

sys.modules.setdefault("pyautogui", types.SimpleNamespace(FAILSAFE=True, PAUSE=0))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from orbi import resumo_email as r  # noqa: E402

r.MARCA = Path(tempfile.mkdtemp()) / "marca.json"
agora = dt.datetime(2026, 12, 17, 18, 0)
regs = [
    {"quando": "2026-12-17T09:00:00", "usuario": "op@conaud.cnt.br", "para": "op@conaud.cnt.br", "rotina": "Baixar",
     "empresa": "10", "status": "sucesso", "texto": "baixado <ok>", "simulacao": False},
    {"quando": "2026-12-17T10:00:00", "usuario": "op@conaud.cnt.br", "para": "chefe@conaud.cnt.br", "rotina": "DAS",
     "empresa": "11", "status": "erro", "texto": "Outros dados", "simulacao": False},
    {"quando": "2026-12-17T11:00:00", "usuario": "op@conaud.cnt.br", "para": "op@conaud.cnt.br", "rotina": "Baixar",
     "empresa": "12", "status": "sucesso", "texto": "sim", "simulacao": True},
    {"quando": "2026-12-01T11:00:00", "usuario": "op@conaud.cnt.br", "rotina": "velho", "empresa": "1",
     "status": "erro", "texto": "", "simulacao": False},
]
p = r.pendentes(agora, regs)
assert set(p) == {"op@conaud.cnt.br", "chefe@conaud.cnt.br"} and len(p["op@conaud.cnt.br"]) == 2, p
assunto, texto, html = r.montar(p["op@conaud.cnt.br"], "PC-ROBO", agora)
assert "1 ok" in assunto and "PC-ROBO" in assunto, assunto
assert "Simulações: 1" in texto and "&lt;ok&gt;" in html and "<ok>" not in html
r._salvar_marcas({"op@conaud.cnt.br": "2026-12-17T11:00:00"})
assert set(r.pendentes(agora, regs)) == {"chefe@conaud.cnt.br"}
assert r.hora_de_enviar({}, agora, "2026-12-16") and not r.hora_de_enviar({}, agora, "2026-12-17")
assert not r.hora_de_enviar({}, agora.replace(hour=9), "2026-12-16")
assert not r.hora_de_enviar({"resumo_email": False}, agora, "")
print("ok: resumo por e-mail")
