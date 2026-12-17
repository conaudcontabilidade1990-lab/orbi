"""Emitir a guia do Simples Nacional (DAS): Relatórios > Guias > Federais > DAS.

Por empresa e competência: Mês/Ano, "Certificado digital por procuração", Emitir "Guia", OK. Depois o
Domínio carrega o PGDAS-D (pode demorar): escolhe o único certificado, responde Sim/OK aos avisos e,
em "Dados gerados com sucesso! Deseja salvar as informações e gerar a guia?", responde Yes (em
simulação responde No e não transmite nada). Com a guia aberta, clica em salvar e grava em
<Área de trabalho>\\Simples Nacional\\MM.AAAA\\<EMPRESA> - DAS - MM-AAAA.pdf (cria a pasta se faltar).
O arquivo aparecer na pasta é a confirmação de que deu certo.
"""
import os
import re
import time
import unicodedata
from pathlib import Path

from .. import dominio as d
from .. import importacao as imp
from ..tela import Parar, PararRodada, Pular
from .base import Rotina

MENU_RELATORIOS = ["livros", "informativos", "guias", "impostos", "acompanhamentos", "estoque", "cadastrais",
                   "contas a pagar e receber", "gerenciador de relatorios"]
MENU_GUIAS = ["federais", "estaduais", "municipais"]
MENU_FEDERAIS = ["darf normal", "darf quotas", "darf crf", "darf cosirf", "darf cide", "darf avulso",
                 "darf simples avulso", "gru", "das", "das parcelamento"]

# a partir do [X] da janela "DAS" (medido em 1366x768)
D_MES = (-618, 63)
D_LER_MES = (-642, 53, 64, 22)
D_TXT_MES = (-642, 51, 50, 26)      # só o texto (sem as setinhas)
D_PROCURACAO = (-692, 173)
D_GUIA = (-692, 231)
D_OK = (-53, 48)
# a partir do [X] da janela da guia (visualizador de PDF)
V_SALVAR = (-106, 61)
V_FECHAR = (-41, 481)
V_X_PADRAO = (1085, 128)     # onde o [X] do visualizador fica em 1366x768 (quando não dá para achar)
# janela "Certificados" (canto superior esquerdo da tela)
C_LINHA1 = (60, 122)
C_OK = (180, 259)

PERGUNTA_GUIA = ("deseja salvar as informacoes", "gerar a guia", "dados gerados com sucesso")
AVISOS = ("atencao", "aviso", "advertencia", "informacao", "confirma")
BOTOES_SIM = ("yes", "sim", "ok")


def _r(xis, off):
    return xis[0] + off[0], xis[1] + off[1]


def _nome_arquivo(nome):
    # sem acentos: o caminho é DIGITADO na tela de salvar (colar pelo GraphOn às vezes falha)
    nome = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode()
    nome = re.sub(r'[\\/:*?"<>|]+', " ", nome or "").strip(" .")
    return re.sub(r"\s+", " ", nome)


def _texto(pal):
    return " ".join(p[0] for p in pal)


def _botao(pal, opcoes, perto_de=None):
    """(x, y) do centro da palavra-botão (ex.: 'yes'), de preferência perto de um título."""
    cands = [p for p in pal if p[0].strip(".:") in opcoes]
    if perto_de:
        px, py = perto_de
        cands = [p for p in cands if 0 < p[2] - py < 260 and abs(p[1] - px) < 420] or []
    if not cands:
        return None
    p = sorted(cands, key=lambda p: opcoes.index(p[0].strip(".:")))[0]
    return int(p[1] + p[3] / 2), int(p[2] + p[4] / 2)


PALAVRAS_AVISO = ("atencao", "aviso", "advertencia", "informacao", "deseja", "verifique", "prosseguir",
                  "confirma", "alerta")


def _sim_do_dialogo(pal):
    """Botão Sim/Yes de uma caixa Sim/Não, ou OK de uma caixa de aviso. None se não houver."""
    pal = [(p[0].strip(".:!?"),) + tuple(p[1:]) for p in pal]
    for w in pal:
        if w[0] in ("yes", "sim"):
            if any(n[0] in ("no", "nao") and abs(n[2] - w[2]) < 12 and 0 < n[1] - w[1] < 260 for n in pal):
                return int(w[1] + w[3] / 2), int(w[2] + w[4] / 2)
    for w in pal:
        if w[0] == "ok":
            if any(k[0] in PALAVRAS_AVISO and abs(k[1] - w[1]) < 450 and 0 < w[2] - k[2] < 230 for k in pal):
                return int(w[1] + w[3] / 2), int(w[2] + w[4] / 2)
    return None


def _janela(t, *trechos):
    for xis in t.botoes_fechar("area_janelas"):
        titulo = imp._titulo_da_janela(t, xis)
        if any(tr in titulo for tr in trechos):
            return xis
    return None


# mensagens que valem para todas as empresas (Central de Soluções da Domínio)
PROBLEMAS_GERAIS = (
    (("impedido por protecao captcha", "comportamento de robo"),
     "A Receita bloqueou a emissão robotizada do PGDAS (proteção Captcha, das 08:00 às 18:00). As demais "
     "empresas dariam o mesmo erro: rode o DAS depois das 18h (dá para agendar na Agenda)."),
    (("nao possui certificado digital instalado", "nao possuem certificado digital instalado",
      "nao possui(em) certificado"),
     "O certificado digital do contador não está instalado/informado (Controle > Contadores > Certificado "
     "Digital e Gerenciador de Certificados do Domínio Web). Corrija e rode de novo."),
)


def _problema_geral(texto):
    for chaves, explicacao in PROBLEMAS_GERAIS:
        if any(k in texto for k in chaves):
            return explicacao
    return ""


class EmitirDas(Rotina):
    id = "emitir_das"
    departamento = "fiscal"
    nome = "Emitir guia do Simples Nacional (DAS)"
    usa_competencia = True
    pula_em_erro = True       # qualquer erro/mensagem diferente: deixa a empresa para depois e segue
    descricao = ("Relatórios > Guias > Federais > DAS por certificado digital por procuração: gera a guia no "
                 "PGDAS-D e salva em Área de trabalho\\Simples Nacional\\MM.AAAA\\EMPRESA - DAS - MM-AAAA.pdf. "
                 "Em simulação vai até a pergunta de salvar e gerar a guia, tira foto do resumo e responde Não. "
                 "Qualquer erro numa empresa pula só ela; no fim grava 'Não emitidas - data.txt' na pasta do mês.")

    def aviso_antes(self, agora):
        # Central de Soluções (Domínio, códigos 11211 e 9693): a Receita bloqueia o acesso robotizado ao
        # PGDAS das 08:00 às 18:00 ("Impedido por proteção Captcha"); a recomendação é emitir fora desse
        # horário (por exemplo às 19h, pela Agenda).
        if agora.weekday() < 5 and 8 <= agora.hour < 18:
            return ("DAS: a Receita costuma bloquear a emissão robotizada do PGDAS das 08:00 às 18:00 (Central "
                    "de Soluções da Domínio). Se aparecer o bloqueio, o Orbi para a rodada. Melhor agendar para "
                    "depois das 18h na Agenda.")
        return ""

    # ---- pasta ----
    def _pasta_local(self, ano, mes):
        desk = Path(os.environ.get("USERPROFILE") or Path.home()) / "Desktop"
        return desk / "Simples Nacional" / f"{mes:02d}.{ano}"

    def _no_dominio(self, t, caminho):
        p = str(caminho)
        mapa = {k.upper(): v for k, v in (t.cfg.get("unidades_dominio")
                                          or {"C:": t.cfg.get("dominio_unidade", "M:")}).items()}
        if p[:2].upper() not in mapa:
            raise Parar(f"Não sei como o Domínio enxerga o disco {p[:2]} (pasta '{p}').")
        return mapa[p[:2].upper()] + p[2:]

    # ---- tela DAS ----
    def _abrir(self, t):
        W, H = t.cfg["resolucao"]
        toda = (0, 0, W, H - 40)
        mx, my = t.P["menu_utilitarios"]
        t.clicar_em(mx - 84, my, espera=0.6)                  # Relatórios fica à esquerda de Utilitários
        conhecidos = MENU_RELATORIOS + imp.MENU_UTILITARIOS
        imp._item(t, "guias", conhecidos, toda, "Guias")
        conhecidos += MENU_GUIAS
        xf, _ = imp._item(t, "federais", conhecidos, toda, "Federais")
        imp._item(t, "das", conhecidos + MENU_FEDERAIS, (xf + 60, 0, W - xf - 60, H - 40), "DAS")
        xis = t.aguardar(lambda: _janela(t, "das"), 30, intervalo=0.5)
        if not xis:
            raise Parar("A tela 'DAS' não abriu.")
        t.dormir(1.0)
        return xis

    def _mes(self, t, xis, ano, mes):
        """Preenche Mês/Ano. Devolve True se conseguiu ler de volta; se a leitura falhar, segue e a
        competência é conferida mais adiante no PGDAS ('Período de Apuração') antes do Yes."""
        alvo = f"{mes:02d}{ano}"
        lido = ""
        for _ in range(2):
            t.clicar_em(*_r(xis, D_MES), espera=0.2)
            t.teclas("home")
            t.digitar(alvo, espera=0.3)
            t.teclas("tab")
            t.dormir(0.6)
            for reg in (D_TXT_MES, D_LER_MES):
                for fator, binar, borda, contr in ((3, False, 0, False), (4, True, 10, False),
                                                   (5, False, 10, False), (3, False, 12, True), (2, False, 6, False)):
                    lido = t.ler(_r(xis, reg) + reg[2:], fator=fator, binarizar=binar, borda=borda,
                                 contraste=contr) or lido
                    if re.sub(r"\D", "", lido) == alvo:
                        return True
        t.log(f"  não consegui ler a competência na tela DAS (lido: '{lido}') — confiro no PGDAS antes de gerar")
        return False

    def _radio(self, t, xis, off, nome):
        x, y = _r(xis, off)
        marcado = lambda: max(t.escuros_em(cx, y) for cx in (x - 1, x, x + 1)) >= 9  # noqa: E731
        if marcado():
            return
        t.clicar_em(x, y, espera=0.3)
        if not t.aguardar(marcado, 3, intervalo=0.3):
            raise Parar(f"Não consegui marcar '{nome}' na tela DAS.")

    # ---- uma competência ----
    def _emitir(self, t, nome, ano, mes, simular):
        W, H = t.cfg["resolucao"]
        pasta = self._pasta_local(ano, mes)
        arquivo = pasta / f"{_nome_arquivo(nome)} - DAS - {mes:02d}-{ano}.pdf"
        antes = arquivo.stat().st_mtime if arquivo.exists() else None

        xis = self._abrir(t)
        self._mes(t, xis, ano, mes)
        self._radio(t, xis, D_PROCURACAO, "Certificado digital por procuração")
        self._radio(t, xis, D_GUIA, "Guia")
        t.log(f"  emitindo DAS {mes:02d}/{ano}...")
        t.clicar_em(*_r(xis, D_OK), espera=1.5)

        inicio, aviso = time.time(), 300
        respondeu_guia = salvou = False
        das_parada = None
        ultimo_aviso = ""
        while True:
            if salvou and arquivo.exists() and (antes is None or arquivo.stat().st_mtime > antes):
                t.log(f"  guia salva: {arquivo}")
                return arquivo
            pal = t.palavras((0, 0, W, H - 40))
            txt = _texto(pal)

            # 1) escolher o certificado (janela no canto superior esquerdo)
            if "selecione um certificado" in txt or ("certificados" in txt and "view certificate" in txt):
                t.log("  escolhendo o certificado")
                t.clicar_em(*C_LINHA1, espera=0.4)
                t.clicar_em(*C_OK, espera=2.0)
                continue

            # 2) substituir arquivo que já existe
            if salvou and ("already exists" in txt or "ja existe" in txt or "deseja substitui" in txt):
                b = _botao(pal, ("yes", "sim"))
                t.log("  o arquivo já existia — substituindo")
                if b:
                    t.clicar_em(*b, espera=1.5)
                else:
                    t.teclas("alt", "y")
                    t.dormir(1.5)
                continue

            # 3) tela de salvar: digita o caminho completo no nome do arquivo
            if ("save as" in txt or "salvar como" in txt) and ("file name" in txt or "nome do arquivo" in txt
                                                                or "nome:" in txt):
                pasta.mkdir(parents=True, exist_ok=True)
                destino = self._no_dominio(t, arquivo)
                t.log(f"  salvando em {destino}")
                t.teclas("alt", "n")
                t.dormir(0.3)
                t.teclas("ctrl", "a")
                if destino.isascii():
                    t.digitar(destino, espera=0.5)
                else:
                    t.colar(destino, espera=2.0)
                t.dormir(0.4)
                t.teclas("enter")
                salvou = True
                fim = time.time() + 60
                while time.time() < fim and not (arquivo.exists() and
                                                   (antes is None or arquivo.stat().st_mtime > antes)):
                    if "already exists" in t.ler((W // 2 - 300, H // 2 - 150, 600, 300)) or \
                            "ja existe" in t.ler((W // 2 - 300, H // 2 - 150, 600, 300)):
                        break
                    t.dormir(1.0)
                continue

            # 4) a guia aberta (visualizador de PDF): salva. Os botões Publicar/Anexar são pequenos e o OCR da
            #    tela inteira nem sempre lê; reconhece também pelo PDF no meio da tela.
            meio_pdf = ""
            if not salvou and not ("publicar" in txt and "anexar" in txt):
                meio_pdf = t.ler((W // 2 - 380, H // 2 - 220, 760, 440), fator=2)
            if not salvou and (("publicar" in txt and "anexar" in txt) or ".pdf" in meio_pdf
                               or "documento de arrecadacao" in meio_pdf):
                if self._clicar_salvar(t, W, H):
                    continue

            # 5) "Dados gerados com sucesso! Deseja salvar as informações e gerar a guia?"
            if any(k in txt for k in PERGUNTA_GUIA) and not respondeu_guia:
                if not any(re.sub(r"\D", "", p[0]) == f"{mes:02d}{ano}" for p in pal):
                    t.foto(f"das_{mes:02d}{ano}_periodo")
                    b = _botao(pal, ("no", "nao"), next(((p[1], p[2]) for p in pal if p[0] == "atencao"), None))
                    if b:
                        t.clicar_em(*b, espera=1.5)
                    raise Parar(f"Não achei o período de apuração {mes:02d}/{ano} no PGDAS — respondi Não e não "
                                "gerei a guia.")
                titulo = next(((p[1], p[2]) for p in pal if p[0] == "atencao"), None)
                if simular:
                    t.foto(f"simulacao_das_{mes:02d}{ano}")
                    b = _botao(pal, ("no", "nao"), titulo)
                    t.log("  SIMULAÇÃO: cheguei em 'Deseja salvar as informações e gerar a guia?' — respondo Não")
                    if b:
                        t.clicar_em(*b, espera=1.5)
                    else:
                        t.teclas("tab")
                        t.teclas("enter")
                    return None
                b = _botao(pal, ("yes", "sim"), titulo)
                t.log("  dados gerados — salvando as informações e gerando a guia (Yes)")
                if b:
                    t.clicar_em(*b, espera=2.0)
                else:
                    t.teclas("enter")
                    t.dormir(2.0)
                respondeu_guia = True
                continue

            # 5b) problemas que valem para TODAS as empresas (Central de Soluções da Domínio): não adianta
            #     pular para a próxima — para a rodada com a explicação
            geral = _problema_geral(txt + " " + (t.ler((W // 2 - 380, H // 2 - 220, 760, 440), fator=2)
                                                  if "captcha" in txt or "certificado" in txt else ""))
            if geral:
                t.foto(f"das_{mes:02d}{ano}_bloqueio")
                t.teclas("enter")
                raise PararRodada(geral)

            # 6) qualquer outra tela de atenção/advertência/aviso: Sim/Yes/OK.
            #    O título ("Atenção") vem cinza e o OCR nem sempre lê: reconhece pela dupla de botões
            #    Yes/No (ou Sim/Não) na mesma linha, ou por um OK com texto de aviso logo acima.
            if not any(k in txt for k in PERGUNTA_GUIA) and "captcha" not in txt:   # página do gov.br: não mexe
                b = _sim_do_dialogo(pal)
                if b:
                    perto = " ".join(p[0] for p in pal if abs(p[1] - b[0]) < 450 and 0 <= b[1] - p[2] < 230)
                    if simular and any(k in perto for k in ("guia", "salvar", "gerad", "transmit")):
                        t.foto(f"simulacao_das_{mes:02d}{ano}")
                        n = _botao(pal, ("no", "nao"))
                        t.log(f"  SIMULAÇÃO: '{perto[:160]}' — respondo Não e paro aqui")
                        if n:
                            t.clicar_em(*n, espera=1.5)
                        return None
                    if perto != ultimo_aviso:
                        t.log(f"  aviso do Domínio: '{perto[:180]}' — respondo Sim/OK")
                        ultimo_aviso = perto
                    t.clicar_em(*b, espera=2.0)
                    continue

            # 7) reserva: lê o meio da tela ampliado (o OCR da tela inteira às vezes não pega a caixinha).
            #    Caixa Sim/Não -> tecla Y (o "Yes" tem o Y sublinhado); caixa de aviso -> Enter (OK).
            meio = t.ler((W // 2 - 380, H // 2 - 220, 760, 440), fator=2)
            # aviso só de OK (ex.: "Outros dados não digitados!"): OK e segue; se a tela DAS ficar parada
            # depois disso, a empresa é pulada mais abaixo
            k_ok = next((k for k in ("nao digitad", "nao informad") if k in meio), None)
            if k_ok and not salvou and meio != ultimo_aviso:
                i = meio.find(k_ok)
                t.log(f"  aviso do Domínio: '…{meio[max(0, i - 40):i + 60]}…' — respondo OK")
                ultimo_aviso = meio
                t.teclas("enter")
                t.dormir(2.0)
                continue
            k_erro = next((k for k in ("nao foi possivel", "erro ao", "falha", "nao encontrad", "obrigatori",
                                       "invalid", "nao optante", "nao e optante") if k in meio), None)
            if k_erro and not salvou:
                t.foto(f"das_{mes:02d}{ano}_erro")
                t.teclas("enter")
                i = meio.find(k_erro)
                raise Parar(f"O Domínio avisou: '…{meio[max(0, i - 60):i + 100]}…'")
            if any(k in meio for k in ("deseja", "verifique")) and "hcaptcha" not in meio \
                    and not salvou and "publicar" not in txt and ".pdf" not in meio:
                guia = any(k in meio for k in PERGUNTA_GUIA) or ("guia" in meio and "salvar" in meio)
                if guia and respondeu_guia:
                    pass
                elif guia or (simular and any(k in meio for k in ("salvar", "gerad", "transmit"))):
                    if not any(re.sub(r"\D", "", w) == f"{mes:02d}{ano}" for w in txt.split()):
                        t.foto(f"das_{mes:02d}{ano}_periodo")
                        t.teclas("n")
                        raise Parar(f"Não achei o período de apuração {mes:02d}/{ano} no PGDAS — respondi Não "
                                    "e não gerei a guia.")
                    if simular:
                        t.foto(f"simulacao_das_{mes:02d}{ano}")
                        t.log("  SIMULAÇÃO: cheguei na pergunta de salvar e gerar a guia — respondo Não")
                        t.teclas("n")
                        t.dormir(1.5)
                        return None
                    t.log("  dados gerados — salvando as informações e gerando a guia (Yes)")
                    t.teclas("y")
                    t.dormir(2.0)
                    respondeu_guia = True
                    continue
                else:
                    if meio != ultimo_aviso:
                        t.log(f"  aviso do Domínio: '{meio[:180]}' — respondo Sim/OK")
                        ultimo_aviso = meio
                    t.teclas("y" if ("deseja" in meio or "?" in meio) else "enter")
                    t.dormir(2.0)
                    continue

            # a tela DAS continua na frente, parada, sem carregar o PGDAS: alguma mensagem que não reconheci
            if ("forma de gerar" in meio or "forma de gerar" in txt) and "carregando" not in meio \
                    and "aguarde" not in meio and not salvou:
                das_parada = das_parada or time.time()
                if time.time() - das_parada > (60 if respondeu_guia else 45):
                    t.foto(f"das_{mes:02d}{ano}_parada")
                    if respondeu_guia:
                        raise Parar("Depois do Yes a guia não abriu: o Domínio voltou para a tela DAS. "
                                    "Confira no PGDAS se a declaração foi transmitida.")
                    raise Parar(f"A tela DAS ficou parada depois do OK (na tela: '{meio[:160]}').")
            else:
                das_parada = None

            passou = time.time() - inicio
            if int(passou) // 20 != int(passou - 2.5) // 20 and passou > 15:
                t.log(f"  (esperando; na tela: '{txt[:150]}' | meio: '{meio[:120]}')")
            if passou >= aviso:
                t.log(f"  ainda carregando o PGDAS... {int(passou) // 60} min")
                aviso += 300
            if passou >= 3600:
                t.foto(f"das_{mes:02d}{ano}_demorou")
                raise Parar("O PGDAS/guia não terminou em 1 hora. Deixei a tela como está.")
            t.dormir(2.0)

    def _ha_tela_salvar(self, t, W, H):
        txt = _texto(t.palavras((0, 0, W, H - 40)))
        return ("save as" in txt or "salvar como" in txt) and ("file name" in txt or "nome do arquivo" in txt
                                                               or "nome:" in txt)

    def _visualizador(self, t):
        """[X] da janela da guia (visualizador de PDF): a barra preta do PDF fica logo abaixo do título."""
        cands = [x for x in t.botoes_fechar("area_janelas") if x[1] > 60] + [V_X_PADRAO]
        for xis in cands:
            if t.escuros_em(xis[0] - 300, xis[1] + 61) >= 60 and t.escuros_em(xis[0] - 600, xis[1] + 61) >= 60:
                return xis
        return None

    def _clicar_salvar(self, t, W, H):
        """Abre a tela de salvar da guia: ícone da setinha (ao lado da impressora) e, se não abrir,
        Ctrl+S com o foco no PDF."""
        v = self._visualizador(t)
        tentativas = []
        if v:
            tentativas.append(("ícone de salvar", lambda: t.clicar_em(*_r(v, V_SALVAR), espera=0.5)))
        tentativas.append(("Ctrl+S", lambda: (t.clicar_em(W // 2 + 120, H // 2, espera=0.4), t.teclas("ctrl", "s"))))
        for nome, acao in tentativas:
            t.log(f"  guia aberta — salvando ({nome})")
            acao()
            if t.aguardar(lambda: self._ha_tela_salvar(t, W, H), 10, intervalo=1.0):
                return True
        t.foto("das_salvar")
        return False

    def _fechar_tudo(self, t):
        W, H = t.cfg["resolucao"]
        v = self._visualizador(t)
        if v:
            t.log("  fechando a guia")
            t.clicar_em(*_r(v, V_FECHAR), espera=1.5)
        pal = t.palavras((W - 260, H - 90, 260, 70))
        f = _botao(pal, ("fechar",))
        if f:
            t.log("  fechando o PGDAS")
            t.clicar_em(*f, espera=1.5)
        # a tela DAS (ou outra que sobrou) pelo [X]
        for _ in range(3):
            xs = [x for x in t.botoes_fechar("area_janelas")]
            if not xs:
                break
            t.clicar_em(*xs[0], espera=1.2)
        d.fechar_janelas_abertas(t)

    def depois_do_erro(self, t):
        """Deixa o Domínio limpo para a próxima empresa: responde OK/Não a mensagens que sobraram (nunca Sim)
        e fecha guia, PGDAS e DAS."""
        W, H = t.cfg["resolucao"]
        for _ in range(2):      # caixa de aviso que sobrou (Esc fecha OK; nunca responde Sim)
            meio = t.ler((W // 2 - 380, H // 2 - 220, 760, 440), fator=2)
            if not any(k in meio for k in ("aviso", "atencao", "digitad", "nao foi", "deseja", "erro")):
                break
            t.teclas("esc")
            t.dormir(1.0)
        for _ in range(4):
            pal = t.palavras((0, 0, W, H - 40))
            tit = next(((p[1], p[2]) for p in pal if p[0].strip(":") in AVISOS + ("erro",)), None)
            b = _botao(pal, ("ok", "no", "nao", "cancel", "cancelar", "fechar"), tit) if tit else None
            if not b:
                break
            t.clicar_em(*b, espera=1.5)
        self._fechar_tudo(t)

    def ao_terminar(self, resultados, nomes, simular, log):
        falhas = [r for r in resultados if not r.ok]
        if not falhas or not self.competencia:
            return
        agora = time.localtime()
        (a0, m0), (a1, m1) = self.competencia
        linhas = [f"Guias do Simples Nacional NÃO emitidas — competência {m0:02d}/{a0}"
                  + (f" a {m1:02d}/{a1}" if (a0, m0) != (a1, m1) else "")
                  + f" — rodada de {time.strftime('%d/%m/%Y %H:%M', agora)}"
                  + (" (SIMULAÇÃO)" if simular else ""), ""]
        for r in falhas:
            motivo = re.sub(r"\s*\(tela salva:.*?\)\s*$", "", r.texto.split(": ", 1)[-1])
            linhas.append(f"{r.empresa} - {nomes.get(r.empresa, '') or '(sem nome)'} - {motivo}")
        pasta = self._pasta_local(a0, m0)
        pasta.mkdir(parents=True, exist_ok=True)
        arq = pasta / (f"Não emitidas - {time.strftime('%d-%m-%Y %Hh%M', agora)}"
                       + (" (simulação)" if simular else "") + ".txt")
        arq.write_text("\r\n".join(linhas) + "\r\n", encoding="utf-8-sig")
        log(f"Empresas não emitidas ({len(falhas)}) salvas em: {arq}")

    # ---- por empresa ----
    def executar_empresa(self, t, codigo, simular):
        d.trazer_para_frente(t)
        d.trocar_empresa(t, codigo)
        nome = getattr(t, "nome_esperado", "") or f"Empresa {codigo}"
        (a0, m0), (a1, m1) = self.competencia
        meses = []
        a, m = a0, m0
        while (a, m) <= (a1, m1):
            meses.append((a, m))
            a, m = (a + 1, 1) if m == 12 else (a, m + 1)
        feitos = []
        for ano, mes in meses:
            try:
                arq = self._emitir(t, nome, ano, mes, simular)
            finally:
                try:
                    self._fechar_tudo(t)
                except Parar:
                    pass
            feitos.append(f"{mes:02d}/{ano}: " + ("simulado (respondi Não, nada transmitido)" if arq is None
                                                  else f"salva ({arq.name})"))
        if not feitos:
            raise Pular("Nenhuma competência escolhida.")
        return " · ".join(feitos)
