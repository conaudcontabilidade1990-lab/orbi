"""Situação deste computador para o painel "Computadores": grava Z:\\Orbi\\ocorrencias\\<pc>\\status.json
(o que está rodando, a empresa atual, a última linha do registro e os últimos resultados).
Gravação pela thread da central (servidor fora do ar não atrapalha) e no máximo a cada poucos segundos."""
import datetime as dt
import json
import threading
import time
from pathlib import Path

from . import central

_trava = threading.Lock()
_estado = {"estado": "parado", "ultimos": []}
_ultima_gravacao = 0.0
INTERVALO = 5          # segundos entre gravações (eventos importantes gravam na hora)
OFFLINE_S = 180        # sem sinal há mais que isso: computador desligado ou Orbi fechado


def atualizar(forcar=False, **campos):
    global _ultima_gravacao
    with _trava:
        _estado.update(campos)
        _estado["atualizado"] = dt.datetime.now().isoformat(timespec="seconds")
        agora = time.time()
        if not forcar and agora - _ultima_gravacao < INTERVALO:
            return
        _ultima_gravacao = agora
        dados = json.dumps(_estado, ensure_ascii=False)
    central.gravar("status.json", dados)


def resultado(empresa, nome, status, texto, foto=""):
    with _trava:
        ult = _estado.setdefault("ultimos", [])
        ult.insert(0, {"quando": dt.datetime.now().isoformat(timespec="seconds"), "empresa": empresa,
                       "nome": (nome or "")[:60], "status": status, "texto": (texto or "")[:240],
                       "foto": foto or ""})
        del ult[20:]
    atualizar(forcar=True)


def ler_todos():
    """Lê o status.json de todos os computadores na pasta central. [(pc, dados, online)]"""
    base = central._base()
    out = []
    if base is None or not Path(base).exists():
        return out
    agora = dt.datetime.now()
    for pasta in sorted(Path(base).iterdir()):
        arq = pasta / "status.json"
        try:
            dados = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        try:
            visto = dt.datetime.fromisoformat(dados.get("atualizado", ""))
            online = (agora - visto).total_seconds() < OFFLINE_S
        except ValueError:
            online = False
        out.append((pasta.name, dados, online))
    return out
