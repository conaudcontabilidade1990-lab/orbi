"""Empresas "pesadas" na baixa de parcelas (o Domínio demora demais no período inteiro): ficam guardadas
no servidor (Z:\\Orbi\\pesadas.json), para os 4 computadores já começarem por trimestres.
Sem servidor, guarda neste computador."""
import json
import time
from pathlib import Path

from . import central
from . import config as cfgmod


def _arquivo():
    base = central._base()
    if base is not None:
        return Path(base).parent / "pesadas.json"
    return cfgmod.PASTA / "pesadas.json"


def _ler():
    try:
        return set(json.loads(_arquivo().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return set()


def tem(chave):
    return chave in _ler()


def marcar(chave):
    dados = _ler()
    dados.add(chave)
    try:
        arq = _arquivo()
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(sorted(dados), ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


_cache = (0.0, set())


def codigos():
    """Códigos de empresa com alguma baixa marcada como pesada (lido no máximo a cada 60 s)."""
    global _cache
    if time.time() - _cache[0] > 60:
        _cache = (time.time(), {c.split(":")[0] for c in _ler()})
    return _cache[1]
