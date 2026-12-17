"""Histórico por competência para a "Visão do mês": o que já foi feito em cada empresa e etapa.

Cada computador grava uma linha JSON por etapa concluída (só geração real) em
Z:\\Orbi\\ocorrencias\\<computador>\\mes_AAAAMM.jsonl (AAAAMM = mês em que rodou). A Visão do mês lê os
arquivos de todos os computadores dos últimos meses e fica com o registro mais recente de cada
empresa × etapa da competência escolhida."""
import datetime as dt
import json
from pathlib import Path

from . import central

COLUNAS = (("xml", "XML"), ("parcelas", "Parcelas"), ("baixas", "Baixas"), ("regerar", "Regerar"), ("das", "DAS"))
ROTINA_DA_COLUNA = {"xml": "importar_xml", "parcelas": "parcelas_todas", "baixas": "baixas_todas",
                    "regerar": "regerar_lancamentos", "das": "emitir_das"}
MESES_LIDOS = 4        # arquivos dos últimos meses (uma competência costuma ser feita no mês seguinte)


def coluna_de(rotina_id):
    """Etapa da Visão do mês de uma rotina (None: rotina que não entra na grade)."""
    r = rotina_id or ""
    if r == "importar_xml":
        return "xml"
    if r.startswith("parcelas") or r in ("entradas", "saidas", "servicos"):
        return "parcelas"
    if r.startswith("baixas"):
        return "baixas"
    if r == "regerar_lancamentos":
        return "regerar"
    if r == "emitir_das":
        return "das"
    return None


def competencias(competencia=None, periodo=None, hoje=None):
    """Lista "AAAA-MM" das competências de uma rodada: as da tela; senão os meses do período;
    senão o mês anterior."""
    meses = []
    if competencia:
        (a, m), (a2, m2) = competencia
        while (a, m) <= (a2, m2) and len(meses) < 36:
            meses.append(f"{a:04d}-{m:02d}")
            a, m = (a + 1, 1) if m == 12 else (a, m + 1)
        return meses
    if periodo:
        ini, fim = periodo
        a, m = ini.year, ini.month
        while (a, m) <= (fim.year, fim.month) and len(meses) < 36:
            meses.append(f"{a:04d}-{m:02d}")
            a, m = (a + 1, 1) if m == 12 else (a, m + 1)
        return meses
    hoje = hoje or dt.date.today()
    ant = hoje.replace(day=1) - dt.timedelta(days=1)
    return [f"{ant.year:04d}-{ant.month:02d}"]


def registrar(empresa, nome, coluna, status, texto, comps, simular, quando=None):
    if simular or not coluna or not empresa:
        return
    quando = quando or dt.datetime.now()
    reg = {"quando": quando.isoformat(timespec="seconds"), "empresa": str(empresa), "nome": (nome or "")[:60],
           "coluna": coluna, "status": status, "texto": (texto or "")[:200], "comps": list(comps or [])}
    central.linha(f"mes_{quando:%Y%m}.jsonl", json.dumps(reg, ensure_ascii=False))


def _arquivos(base, hoje):
    nomes = set()
    a, m = hoje.year, hoje.month
    for _ in range(MESES_LIDOS):
        nomes.add(f"mes_{a:04d}{m:02d}.jsonl")
        a, m = (a - 1, 12) if m == 1 else (a, m - 1)
    for pasta in Path(base).iterdir():
        if pasta.is_dir():
            for n in nomes:
                arq = pasta / n
                if arq.exists():
                    yield arq


def montar(registros, comp):
    """{empresa: {"nome": .., coluna: registro mais recente}} para a competência "AAAA-MM"."""
    out = {}
    for r in sorted(registros, key=lambda x: x.get("quando", "")):
        if comp not in (r.get("comps") or []):
            continue
        e = out.setdefault(r["empresa"], {"nome": ""})
        if r.get("nome"):
            e["nome"] = r["nome"]
        e[r["coluna"]] = r
    return out


def ler(comp, hoje=None):
    base = central._base()
    if base is None or not Path(base).exists():
        raise OSError("pasta do servidor (Z:\\Orbi) indisponível")
    regs = []
    for arq in _arquivos(base, hoje or dt.date.today()):
        try:
            for l in arq.read_text(encoding="utf-8").splitlines():
                try:
                    regs.append(json.loads(l))
                except ValueError:
                    pass
        except OSError:
            pass
    return montar(regs, comp)
