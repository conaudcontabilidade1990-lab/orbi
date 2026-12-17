"""Resumo do dia por e-mail, para quem iniciou as rotinas (ou criou o agendamento).

Todo dia, no horário configurado (padrão 17:45), o Orbi junta o que este computador fez desde o último
resumo, separa por destinatário e grava um pedido em orbiEmails no Portal Conaud. O Agente Fiscal ativo
envia pela conta de e-mail da agenda. Se o computador estiver desligado no horário, envia quando voltar.
"""
import datetime as dt
import html
import json
import uuid
from collections import Counter, defaultdict

from . import config as cfgmod
from . import estatisticas
from .agenda import COMMIT, RAIZ
from .portal import _pedir, para_valor

MARCA = cfgmod.PASTA / "resumo_email.json"      # até quando cada destinatário já recebeu
ROTULO = {"sucesso": "Sucesso", "advertencia": "Advertência", "erro": "Erro / pendente"}
COR = {"sucesso": "#1e8e3e", "advertencia": "#b26a00", "erro": "#c5221f"}


def _marcas():
    try:
        return json.loads(MARCA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _salvar_marcas(m):
    cfgmod.PASTA.mkdir(parents=True, exist_ok=True)
    MARCA.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")


def pendentes(agora=None, registros=None):
    """{destinatário: [registros novos desde o último resumo]} (no máximo 7 dias para trás)."""
    agora = agora or dt.datetime.now()
    limite = (agora - dt.timedelta(days=7)).isoformat(timespec="seconds")
    marcas = _marcas()
    por = defaultdict(list)
    for r in (estatisticas.ler() if registros is None else registros):
        para = (r.get("para") or r.get("usuario") or "").strip().lower()
        if not para or "@" not in para:
            continue
        desde = max(limite, marcas.get(para, ""))
        if r.get("quando", "") > desde:
            por[para].append(r)
    return dict(por)


def montar(registros, computador, quando=None):
    """(assunto, texto, html) do resumo."""
    quando = quando or dt.datetime.now()
    reais = [r for r in registros if not r.get("simulacao")]
    sims = [r for r in registros if r.get("simulacao")]
    c = Counter(r["status"] for r in reais)
    titulo = (f"{c.get('sucesso', 0)} ok · {c.get('advertencia', 0)} com advertência · "
              f"{c.get('erro', 0)} com erro")
    assunto = f"Orbi — resumo de {quando:%d/%m/%Y} ({computador}): {titulo}"
    ordem = {"erro": 0, "advertencia": 1, "sucesso": 2}
    reais.sort(key=lambda r: (ordem.get(r["status"], 3), r.get("quando", "")))

    linhas_txt = [f"Resumo do Orbi no computador {computador} — {quando:%d/%m/%Y %H:%M}", "",
                  f"Empresas processadas: {len(reais)} ({titulo})"]
    if sims:
        linhas_txt.append(f"Simulações: {len(sims)} (não entram nos totais)")
    secao = None
    for r in reais:
        if r["status"] != secao:
            secao = r["status"]
            linhas_txt += ["", f"== {ROTULO.get(secao, secao)} =="]
        linhas_txt.append(f"- {r.get('quando', '')[11:16]}  {r.get('rotina', '')} · empresa {r.get('empresa')}: "
                          f"{r.get('texto', '')}")
    if not reais:
        linhas_txt += ["", "Nenhuma empresa processada de verdade (só simulações)."]
    texto = "\n".join(linhas_txt)

    def linha(r):
        cor = COR.get(r["status"], "#5b6472")
        return (f"<tr><td style='padding:6px 8px;border-bottom:1px solid #eef0f4;white-space:nowrap'>"
                f"<span style='color:{cor};font-weight:bold'>●</span> {html.escape(r.get('quando', '')[11:16])}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #eef0f4'>{html.escape(str(r.get('empresa')))}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #eef0f4'>{html.escape(r.get('rotina', ''))}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #eef0f4;color:#3c4350'>"
                f"{html.escape(r.get('texto', ''))}</td></tr>")

    cartoes = "".join(
        f"<td style='padding:10px 14px;border:1px solid #e6e9ef;border-radius:8px;text-align:center'>"
        f"<div style='font-size:22px;font-weight:bold;color:{COR[s]}'>{c.get(s, 0)}</div>"
        f"<div style='font-size:12px;color:#5b6472'>{ROTULO[s]}</div></td>" for s in ("sucesso", "advertencia", "erro"))
    corpo = "".join(linha(r) for r in reais) or (
        "<tr><td colspan='4' style='padding:12px;color:#5b6472'>Nenhuma empresa processada de verdade.</td></tr>")
    html_ = (f"<div style='font-family:Arial,sans-serif;max-width:760px;margin:0 auto;color:#0b1f3a'>"
             f"<div style='background:#0f2556;padding:16px 20px;color:#fff;font-size:17px;font-weight:bold'>"
             f"Orbi — Robô da Conaud Contabilidade</div>"
             f"<div style='padding:18px 20px;border:1px solid #e6e9ef'>"
             f"<p style='margin:0 0 12px;color:#5b6472'>Resumo do computador <b>{html.escape(computador)}</b> "
             f"até {quando:%d/%m/%Y %H:%M}.</p>"
             f"<table style='border-collapse:separate;border-spacing:8px 0;margin:0 -8px 14px'><tr>{cartoes}</tr></table>"
             + (f"<p style='margin:0 0 12px;color:#5b6472;font-size:13px'>Simulações: {len(sims)} "
                f"(não entram nos totais).</p>" if sims else "")
             + f"<table style='width:100%;border-collapse:collapse;font-size:13px'>"
             f"<tr style='text-align:left;color:#5b6472'><th style='padding:6px 8px'>Hora</th>"
             f"<th style='padding:6px 8px'>Empresa</th><th style='padding:6px 8px'>Rotina</th>"
             f"<th style='padding:6px 8px'>Resultado</th></tr>{corpo}</table></div>"
             f"<div style='padding:10px;text-align:center;color:#9aa3b0;font-size:11px'>"
             f"Enviado automaticamente pelo Orbi. As fotos e os registros completos ficam em "
             f"Z:\\Orbi\\ocorrencias\\{html.escape(computador)}.</div></div>")
    return assunto, texto[:59000], html_[:199000]


def enfileirar(usuario, para, assunto, texto, html_, origem):
    """Grava o pedido em orbiEmails; o Agente Fiscal ativo envia."""
    id_ = uuid.uuid4().hex[:20]
    campos = {"para": para, "assunto": assunto[:200], "texto": texto, "html": html_, "origem": origem[:80],
              "porUid": usuario.uid, "status": "pendente"}
    _pedir(usuario, "POST", COMMIT, {"writes": [{
        "update": {"name": f"{RAIZ}/orbiEmails/{id_}", "fields": {k: para_valor(v) for k, v in campos.items()}},
        "currentDocument": {"exists": False},
        "updateTransforms": [{"fieldPath": "createdAt", "setToServerValue": "REQUEST_TIME"}]}]})
    return id_


def enviar_pendentes(usuario, computador, log, agora=None):
    """Monta e enfileira um resumo por destinatário. Devolve quantos foram enfileirados."""
    agora = agora or dt.datetime.now()
    marcas = _marcas()
    feitos = 0
    for para, regs in pendentes(agora).items():
        assunto, texto, html_ = montar(regs, computador, agora)
        try:
            enfileirar(usuario, para, assunto, texto, html_, computador)
        except Exception as e:      # noqa: BLE001 — sem internet/permissão: tenta no próximo horário
            log(f"Resumo por e-mail para {para}: não consegui enviar ({e}).")
            continue
        marcas[para] = max(r["quando"] for r in regs)
        feitos += 1
        log(f"Resumo do dia enviado por e-mail para {para} ({len(regs)} registro(s)).")
    if feitos:
        _salvar_marcas(marcas)
    return feitos


def hora_de_enviar(cfg, agora, ultimo_dia):
    """Já passou do horário de hoje e o resumo de hoje ainda não saiu?"""
    if not cfg.get("resumo_email", True):
        return False
    try:
        h, m = (int(x) for x in str(cfg.get("resumo_email_hora", "17:45")).split(":"))
    except ValueError:
        h, m = 17, 45
    return agora.time() >= dt.time(h, m) and ultimo_dia != agora.date().isoformat()
