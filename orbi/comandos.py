"""Comandos à distância entre os computadores do Orbi (por enquanto só "parar a rodada").

Quem manda grava Z:\\Orbi\\ocorrencias\\<computador>\\comando.json; o computador de destino confere
esse arquivo a cada poucos segundos enquanto roda e para com segurança (como o botão Parar)."""
import datetime as dt
import json
import os
import uuid
from pathlib import Path

from . import central


def _arquivo(pc):
    base = central._base()
    if base is None:
        raise OSError("pasta do servidor (Z:\\Orbi) indisponível")
    return Path(base) / pc / "comando.json"


def enviar_parar(pc, por):
    arq = _arquivo(pc)
    arq.parent.mkdir(parents=True, exist_ok=True)
    dados = {"id": uuid.uuid4().hex, "acao": "parar", "por": por or "",
             "quando": dt.datetime.now().isoformat(timespec="seconds")}
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, arq)
    return dados


def pendente(desde, vistos):
    """Comando "parar" deste computador enviado depois de 'desde' (datetime) e ainda não atendido."""
    try:
        dados = json.loads(_arquivo(central.nome_computador()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if dados.get("acao") != "parar" or dados.get("id") in vistos:
        return None
    try:
        if dt.datetime.fromisoformat(dados.get("quando", "")) < desde - dt.timedelta(seconds=5):
            return None
    except ValueError:
        return None
    return dados


def foto_central(pc, nome):
    """Caminho da foto de uma parada na pasta central do computador."""
    base = central._base()
    if base is None or not nome:
        return None
    p = Path(base) / pc / nome
    return p if p.exists() else None
