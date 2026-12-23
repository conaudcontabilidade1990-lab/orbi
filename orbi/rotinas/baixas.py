"""Baixa de parcelas: Movimentos > Baixas > Entradas / Saídas / Serviços.

Por empresa: período (Entrada/Emissão de X a Y), situação Aberta/Paga (Recebida) parcial, Buscar, Todos,
Pagar/Receber, Gerar (pode demorar) e, se débito = crédito (e não zerados), Gravar; senão Cancelar e pular.
A data de pagamento de cada parcela fica a do vencimento (não usa 'Alterar a data de pagamento').
"""
import calendar
import datetime as dt
import re
import time

from .. import dominio as d
from .. import importacao as imp
from .. import pesadas
from ..tela import Parar
from .base import Rotina

MENU_MOVIMENTOS = [
    "entradas", "saidas", "servicos", "reducoes z - modelo 2d", "cupom fiscal eletronico - cf-e", "outros",
    "estoque", "baixas", "apuracao", "parcelamento de impostos trimestrais", "parcelamento de impostos",
    "parcelamento de simples nacional", "pagamento de impostos",
    "pagamento de impostos via portal de servicos da rfb", "integracao contabil", "integracao honorarios",
    "rotinas automaticas", "enviar contas a pagar para conta azul", "movimentos"]
MENU_BAIXAS = ["entradas", "saidas", "servicos", "cupons fiscais", "rescisao de contrato imobiliario",
               "contratos de empresa simples de credito", "cupons fiscais eletronicos - cf-e"]

# a partir do [X] da janela "Parcelas a Pagar/Receber"
L_DATA_INI, L_DATA_FIM = (-750, 60), (-618, 60)
L_LER_INI, L_LER_FIM = (-760, 49, 70, 22), (-627, 49, 70, 22)
L_RADIO_PERIODO, L_RADIO_ABERTA = (-839, 60), (-482, 59)
L_BUSCAR, L_LER_BUSCAR = (-187, 462), (-213, 452, 70, 20)
L_TODOS, L_PAGAR, L_FECHAR = (-804, 462), (-55, 47), (-55, 111)
# a partir do [X] da janela "Baixa de Parcelas"
B_GERAR, B_GRAVAR, B_CANCELAR = (-168, 492), (-45, 47), (-45, 79)
B_DEBITO, B_CREDITO = (-552, 431, 125, 19), (-272, 431, 115, 19)   # o valor encosta na borda direita


def _r(xis, off):
    x, y = xis
    return (x + off[0], y + off[1]) if len(off) == 2 else (x + off[0], y + off[1], off[2], off[3])


def valor(txt):
    """'1.234,56' (ou '0.76', como o OCR às vezes lê) -> 1234.56; sem número -> None."""
    m = re.search(r"-?\d[\d.]*[.,]\d{2}(?!\d)", txt or "")
    if not m:
        return None
    bruto = m.group(0).replace(" ", "")
    inteiro, dec = bruto[:-3], bruto[-2:]
    return float(re.sub(r"[.,]", "", inteiro) + "." + dec)


def data_confere(txt, data):
    """O OCR às vezes lê a barra '/' como 1, l ou |: aceita '01110/2026' para 01/10/2026."""
    sep = r"[/1l|i!\\'´`.,:\-]?"
    padrao = rf"{data:%d}{sep}{data:%m}{sep}{data:%Y}"
    return re.search(padrao, (txt or "").replace(" ", "")) is not None


def _janela_lista(t):
    """[X] da janela 'Parcelas a Pagar/Receber' (o OCR às vezes lê 'parceias')."""
    for xis in t.botoes_fechar("area_janelas"):
        tit = imp._titulo_da_janela(t, xis)
        if ("pagar" in tit or "receber" in tit) and "baixa" not in tit:
            return xis
    return None


def periodo_da_competencia(comp):
    (a1, m1), (a2, m2) = comp
    return dt.date(a1, m1, 1), dt.date(a2, m2, calendar.monthrange(a2, m2)[1])


class BaixarParcelas(Rotina):
    departamento = "fiscal"
    usa_competencia = True
    usa_periodo = True

    def __init__(self, id_, nome, item, titulo, botao, radio_periodo):
        self.id, self.nome, self.item, self.titulo, self.botao = id_, nome, item, titulo, botao
        self.radio_periodo = radio_periodo
        self.periodo = None
        self.descricao = (f"Movimentos > Baixas > {item.capitalize()}: período ({radio_periodo}) de/até, situação "
                          f"aberta/parcial, Buscar, Todos, {botao}, Gerar e, se débito = crédito, Gravar "
                          "(senão cancela e pula a empresa). Em simulação vai até o Gerar e cancela.")

    # ---- telas ----
    def _abrir(self, t):
        W, H = t.cfg["resolucao"]
        toda = (0, 0, W, H - 40)
        t.clicar("menu_movimentos", espera=0.6)
        try:
            xb, _ = imp._item(t, "baixas", MENU_MOVIMENTOS, toda, "Baixas")
        except Parar:
            # o 1º clique às vezes só ativa a janela (GraphOn) e o menu não abre: tenta mais uma vez
            t.log("  o menu Movimentos não abriu — tentando de novo")
            t.dormir(1.0)
            t.clicar("menu_movimentos", espera=0.8)
            xb, _ = imp._item(t, "baixas", MENU_MOVIMENTOS, toda, "Baixas")
        imp._item(t, self.item, MENU_BAIXAS + MENU_MOVIMENTOS, (xb + 150, 0, W - xb - 150, H - 40),
                  self.item.capitalize())
        xis = t.aguardar(lambda: _janela_lista(t), 10, intervalo=0.4)
        if not xis:
            raise Parar(f"A tela 'Parcelas a {self.titulo}' não abriu.")
        return xis

    def _data(self, t, xis, clique, regiao, data, nome):
        alvo = data.strftime("%d/%m/%Y")
        lido = ""
        for _ in range(2):
            t.clicar_em(*_r(xis, clique), espera=0.2)
            t.teclas("home")
            t.digitar(data.strftime("%d%m%Y"), espera=0.3)
            t.teclas("tab")                      # sai do campo: o cursor atrapalhava a leitura
            t.dormir(0.6)
            x0, y0, w, h = _r(xis, regiao)
            # várias leituras: a região original, uma com folga só no texto, contraste e ampliações
            for reg in ((x0, y0, w, h), (x0 + 2, y0 - 2, w - 6, h + 4), (x0 - 4, y0 - 3, w + 4, h + 6)):
                for fator, binar, borda, contr in ((3, False, 0, False), (4, True, 10, False), (5, False, 10, False),
                                                   (3, False, 12, True), (2, False, 6, False)):
                    lido = t.ler(reg, fator=fator, binarizar=binar, borda=borda, contraste=contr) or lido
                    if data_confere(lido, data):
                        return
        raise Parar(f"Não consegui preencher a data {nome} com {alvo} (lido: '{lido}').")

    def _marcar(self, t, xis, off, nome):
        x, y = _r(xis, off)
        t.clicar_em(x, y, espera=0.3)
        if max(t.escuros_em(cx, y) for cx in range(x - 4, x + 5, 2)) < 9:
            raise Parar(f"Não consegui marcar a opção '{nome}'.")

    def _fechar_lista(self, t, xis):
        t.clicar_em(*_r(xis, L_FECHAR), espera=0.8)
        if not t.aguardar(lambda: not _janela_lista(t), 5, intervalo=0.4):
            d.fechar_janelas_abertas(t)

    def _totais(self, t, bx):
        """Total de débito e de crédito. Tenta várias leituras (o OCR às vezes não lê nada no 1º jeito)."""
        res, brutos = [], []
        for off in (B_DEBITO, B_CREDITO):
            x, y, w, h = _r(bx, off)
            v, bruto = None, ""
            for reg in ((x, y, w, h), (x - 6, y - 3, w + 12, h + 6), (x + 20, y - 2, w - 20, h + 4)):
                for fator, binar, borda, contr in ((None, False, 0, False), (3, False, 8, False),
                                                   (4, True, 10, False), (3, False, 12, True)):
                    k = dict(binarizar=binar, borda=borda, contraste=contr)
                    if fator:
                        k["fator"] = fator
                    bruto = t.ler(reg, **k) or bruto
                    v = valor(bruto)
                    if v is not None:
                        break
                if v is not None:
                    break
            res.append(v)
            brutos.append(bruto)
        self._ultimo_bruto = brutos
        # o OCR às vezes perde a vírgula ('15312' para 153,12): se os dígitos batem com o outro total, vale
        so = lambda x: re.sub(r"\D", "", x or "")  # noqa: E731
        for a, b in ((0, 1), (1, 0)):
            if res[a] is None and res[b] is not None and so(brutos[a]) and \
                    so(brutos[a]).lstrip("0") == so(f"{res[b]:.2f}").lstrip("0"):
                res[a] = res[b]
        # os dois sem vírgula ('9021' e '9021'): os mesmos dígitos -> o mesmo valor (centavos no fim)
        if res[0] is None and res[1] is None and so(brutos[0]) and so(brutos[0]) == so(brutos[1]) \
                and len(so(brutos[0])) >= 3:
            res[0] = res[1] = int(so(brutos[0])) / 100
        # reserva: lê a linha inteira dos totais ("Total de débito: 1,44 ... Total de crédito: 1,44")
        if res[0] is None or res[1] is None:
            x, y, _, _ = _r(bx, B_DEBITO)
            for k in (dict(fator=3, borda=8), dict(fator=3, contraste=True, borda=10)):
                linha = t.ler((x - 140, y - 3, 560, 25), **k)
                m = re.search(r"debito\W*([\d.,]+).*credito\W*([\d.,]+)", linha)
                if m:
                    d2, c2 = valor(m.group(1)), valor(m.group(2))
                    res[0] = res[0] if res[0] is not None else d2
                    res[1] = res[1] if res[1] is not None else c2
                    brutos.append(linha)
                    if res[0] is not None and res[1] is not None:
                        break
        return res[0], res[1]

    # ---- por empresa ----
    def executar_empresa(self, t, codigo, simular):
        d.trazer_para_frente(t)
        d.trocar_empresa(t, codigo)
        return self.baixar(t, codigo, simular)

    def baixar(self, t, codigo, simular):
        """A baixa em si, com a empresa já ativa. Empresa pesada (ou que falhou no período inteiro depois
        de muito tempo gerando) é feita por trimestres."""
        ini, fim = self.periodo or periodo_da_competencia(self.competencia)
        hoje = dt.date.today()
        if fim > hoje:          # o Domínio não aceita data futura no período (volta a data anterior)
            t.log(f"  data final {fim:%d/%m/%Y} é futura — uso hoje ({hoje:%d/%m/%Y})")
            fim = hoje
        if ini > fim:
            return f"período começa no futuro ({ini:%d/%m/%Y}) — nada a baixar"
        chave = f"{codigo}:{self.item}"
        partes = trimestres(ini, fim)
        if len(partes) > 1 and pesadas.tem(chave):
            t.log(f"  empresa pesada nesta baixa: faço por trimestres ({len(partes)} partes)")
            return self._por_partes(t, codigo, simular, partes)
        try:
            res = self._baixar_periodo(t, codigo, simular, ini, fim)
        except Parar:
            info = getattr(self, "_info", {})
            if len(partes) > 1 and not simular and info.get("abrir_s", 0) >= LIMITE_ABRIR_S:
                pesadas.marcar(chave)
                t.log("  empresa marcada como pesada: da próxima vez esta baixa vai por trimestres")
            raise
        info = getattr(self, "_info", {})
        demorou = max(info.get("gerar_s", 0), info.get("abrir_s", 0))
        if (len(partes) > 1 and not simular and not info.get("ok") and demorou >= LIMITE_PESADA_S):
            pesadas.marcar(chave)
            t.log(f"  o período inteiro não deu certo depois de {demorou // 60} min — "
                  f"refaço por trimestres e lembro esta empresa como pesada")
            return f"período inteiro: {res} · por trimestres: " + self._por_partes(t, codigo, simular, partes)
        if len(partes) > 1 and not simular and info.get("abrir_s", 0) >= LIMITE_PESADA_S:
            pesadas.marcar(chave)
            t.log(f"  a tela de baixa levou {info['abrir_s'] // 60} min para abrir: da próxima vez faço esta "
                  "empresa por trimestres")
        return res

    def _por_partes(self, t, codigo, simular, partes):
        saidas = []
        for a, b in partes:
            t.log(f"  · trimestre {a:%d/%m/%Y} a {b:%d/%m/%Y}")
            saidas.append(f"{a:%m/%Y}–{b:%m/%Y}: {self._baixar_periodo(t, codigo, simular, a, b)}")
        return " | ".join(saidas)

    def _baixar_periodo(self, t, codigo, simular, ini, fim):
        self._info = {"ok": False, "gerar_s": 0}
        xis = self._abrir(t)
        self._marcar(t, xis, L_RADIO_PERIODO, self.radio_periodo)
        self._data(t, xis, L_DATA_INI, L_LER_INI, ini, "inicial")
        self._data(t, xis, L_DATA_FIM, L_LER_FIM, fim, "final")
        self._marcar(t, xis, L_RADIO_ABERTA, "Aberta/parcial")
        t.clicar_em(*_r(xis, L_BUSCAR), espera=0.8)

        W, H = t.cfg["resolucao"]

        def busca():
            if any(k in t.ler("mensagem") for k in d.MSG["vazio"]) or \
                    any(k in t.ler((W // 2 - 300, H // 2 - 150, 600, 300)) for k in d.MSG["vazio"]):
                return "vazio"
            return "lista" if "selecionar" in t.ler(_r(xis, L_LER_BUSCAR)) else None
        # empresa grande demora a buscar: espera até 5 min (o tempo da configuração é o mínimo)
        r = t.aguardar(busca, max(t.T["busca"], 300), intervalo=1.0)
        if r == "vazio":
            t.teclas("enter")
            t.dormir(0.6)
            self._fechar_lista(t, xis)
            return f"sem parcelas em aberto de {ini:%d/%m/%Y} a {fim:%d/%m/%Y}"
        if r != "lista":
            raise Parar("A busca das parcelas não terminou (nem lista nem 'Não foram encontrados registros').")

        t.clicar_em(*_r(xis, L_TODOS), espera=0.6)
        t.clicar_em(*_r(xis, L_PAGAR), espera=1.0)
        # com muitas parcelas o Domínio demora para montar a tela de baixa (já levou 24 min): espera até 90 min
        bx, esperado = None, 0
        inicio_pagar = __import__("time").time()
        while not bx and esperado < LIMITE_ABRIR_S:
            bx = t.aguardar(lambda: imp._janela(t, "baixa de"), 30, intervalo=0.5)
            esperado += 30
            if not bx:
                m = t.ler("mensagem") + " " + t.ler((W // 2 - 300, H // 2 - 150, 600, 300))
                # lista vazia: o Domínio avisa "Você deve selecionar uma parcela" (só OK) — nada a baixar
                if "deve selecionar" in m or "selecionar uma parc" in m:
                    t.teclas("enter")
                    t.dormir(0.6)
                    self._fechar_lista(t, xis)
                    return f"sem parcelas em aberto de {ini:%d/%m/%Y} a {fim:%d/%m/%Y}"
                if "selecione" in m or "nenhuma parcela" in m:
                    raise Parar(f"O Domínio avisou depois do {self.botao}: '{m[:120]}'. Não respondi nada.")
                if esperado <= 300 or esperado % 120 == 0:
                    t.log(f"  aguardando a tela 'Baixa de Parcelas' abrir... {esperado // 60} min {esperado % 60} s")
        if not bx:
            self._info = {"ok": False, "gerar_s": 0, "abrir_s": esperado}
            raise Parar(f"A tela 'Baixa de Parcelas' não abriu em {LIMITE_ABRIR_S // 60} min depois do "
                        f"{self.botao} (período grande demais para o Domínio).")

        abrir_s = __import__("time").time() - inicio_pagar
        self._abrir_s = abrir_s
        # quanto mais parcelas, mais demora: o tempo que a tela levou para abrir dá a medida.
        # Com totais zerados/diferentes, só desiste depois de max(10 min, 3x esse tempo) sem mudança.
        paciencia = int(max(600, 3 * abrir_s))
        # enquanto gera, os lançamentos entram aos poucos e débito = crédito o tempo todo: só considera
        # pronto quando os totais ficam parados por um bom tempo (mín. 1 min, até 5 min em empresa grande)
        estavel_s = int(max(60, min(300, abrir_s / 4)))
        self._regerou = False
        t.clicar_em(*_r(bx, B_GERAR), espera=1.5)
        t.log(f"  gerando os lançamentos contábeis... (pode demorar; espero até {paciencia // 60} min sem mudança)")
        t0_gerar = time.time()
        # espera o Domínio terminar: totais iguais por 3 leituras seguidas, sem 'aguarde' na tela
        limite, iguais, ultimo, esperado = 3 * 3600, 0, None, 0
        while esperado < limite:
            t.dormir(2)
            esperado += 2
            if t.ocupado() or any(k in t.ler("mensagem") for k in ("aguarde", "processando", "gerando")):
                iguais = 0                       # Domínio trabalhando (cursor de espera ou aviso na tela)
                continue
            atual = self._totais(t, bx)
            iguais = iguais + 1 if atual == ultimo else 0
            ultimo = atual
            deb, cred = atual
            pronto = deb is not None and cred is not None and deb == cred and deb > 0
            # pronto: débito = crédito estável; zerado/diferente: só desiste depois da 'paciencia' sem mudar nada
            # sem conseguir ler os totais, não desiste (cancelar com o Domínio gerando atrapalha tudo):
            # segue esperando até o limite
            lidos = deb is not None and cred is not None
            # zerado e parado há 60 s logo no começo: o clique no Gerar pode não ter pegado (Domínio remoto
            # às vezes só ativa a janela). Gerar de novo com nada gerado não duplica nada.
            if (lidos and deb == 0 and cred == 0 and iguais * 2 >= 60 and esperado <= 300
                    and not getattr(self, "_regerou", False)):
                self._regerou = True
                t.log("  totais zerados e parados: o clique no Gerar pode não ter pegado — clico de novo")
                t.clicar_em(*_r(bx, B_GERAR), espera=1.5)
                iguais = 0
                continue
            if (pronto and iguais * 2 >= estavel_s) or (lidos and iguais * 2 >= paciencia):
                break
            if esperado % 300 == 0:
                extra = "" if lidos else f" (ainda não consegui ler os totais: {getattr(self, '_ultimo_bruto', '')})"
                t.log(f"  ainda gerando... {esperado // 60} min{extra}")
                if not lidos and esperado >= 600:
                    # 10 min sem ler nada: confere o que há na tela (foto para conferência, janela ainda
                    # aberta?, aviso só de OK na frente?)
                    if esperado == 600:
                        t.log(f"  foto da tela para conferência: {t.foto(f'baixa_sem_totais_{codigo}').name}")
                    meio = t.ler((W // 2 - 320, H // 2 - 170, 640, 340), fator=2)
                    if any(k in meio for k in d.AVISOS_SO_OK):
                        t.log(f"  aviso do Domínio na frente: '{meio[:100]}' — respondo OK")
                        t.teclas("enter")
                        t.dormir(1.0)
                    elif not imp._janela(t, "baixa de") and not t.ocupado():
                        t.foto(f"baixa_sumiu_{codigo}")
                        raise Parar("A tela 'Baixa de Parcelas' sumiu enquanto gerava (sem eu clicar em nada). "
                                    f"Na tela: '{meio[:120]}'. Confira se a baixa foi gravada.")
        deb, cred = ultimo or (None, None)
        ok = deb is not None and cred is not None and deb == cred and deb > 0
        self._info = {"ok": ok, "gerar_s": int(time.time() - t0_gerar), "abrir_s": int(getattr(self, "_abrir_s", 0))}
        if simular or not ok:
            foto = t.foto(f"{'simulacao' if simular else 'nao_gravado'}_{codigo}")
            t.log(f"  tela salva: {foto.name}")
            t.clicar_em(*_r(bx, B_CANCELAR), espera=1.0)
            t.aguardar(lambda: not imp._janela(t, "baixa de"), 10, intervalo=0.5)
            self._fechar_lista(t, xis)
            if simular:
                return f"SIMULAÇÃO — débito {deb} / crédito {cred}; cancelado, nada gravado"
            if deb == 0 and cred == 0:
                # Central de Soluções (Domínio, código 4660): o Gerar usa a "Conta de pagamento/recebimento"
                # do acumulador (Arquivos > Acumuladores > Contabilidade > Parcelas). Sem ela, nada é gerado.
                t.aviso("o Domínio não gerou nenhum lançamento contábil (Gerar clicado 2 vezes)")
                return ("NÃO gravado — o Domínio não gerou lançamentos contábeis para esta baixa. Confira, nos "
                        "acumuladores das notas, Arquivos > Acumuladores > Contabilidade > Parcelas: 'Conta de "
                        "pagamento/recebimento' e histórico (e se a empresa está configurada para gerar os "
                        "lançamentos). Cancelei e pulei")
            t.aviso(f"débito {deb} ≠ crédito {cred}: não gravei (lido: {getattr(self, '_ultimo_bruto', '')})")
            return f"NÃO gravado — débito {deb} e crédito {cred} diferentes; cancelei e pulei"

        t.log(f"  totais iguais e parados há {estavel_s} s (débito = crédito = {deb:.2f}) — gravando")
        t.clicar_em(*_r(bx, B_GRAVAR), espera=1.0)

        W, H = t.cfg["resolucao"]
        inicio, aviso, sumiu = time.time(), 300, 0
        # no Domínio remoto o 1º clique às vezes só ativa a janela e o Gravar não acontece: se a tela de baixa
        # continuar igual e o Domínio parado (sem ampulheta) por 90 s, clica no Gravar de novo (até 2 vezes).
        # Se já estivesse gravando, a tela teria fechado ou o Domínio estaria ocupado.
        igual_desde, anterior, recliques = time.time(), None, 0
        while True:
            m = t.ler("mensagem") + " | " + t.ler((W // 2 - 320, H // 2 - 170, 640, 340), fator=2)
            if m != anterior or t.ocupado():
                igual_desde, anterior = time.time(), m
            elif (recliques < 2 and time.time() - igual_desde >= 90 and imp._janela(t, "baixa de")
                  and not any(k in m for k in ("deseja", "?", "atencao", "aviso", "erro"))):
                recliques += 1
                t.log(f"  a tela de baixa continua igual há 90 s e o Domínio está parado — clico no Gravar de novo "
                      f"({recliques}ª vez)")
                t.foto(f"regravar_{recliques}")
                t.clicar_em(*_r(bx, B_GRAVAR), espera=1.0)
                igual_desde = time.time()
            if ("lancamento" in m or "baixa" in m) and any(k in m for k in ("realizad", "gravad", "sucesso")):
                t.log("  Domínio confirmou a gravação")
                t.teclas("enter")
                t.dormir(1.0)
                break
            # sem mensagem, mas a tela 'Baixa de Parcelas' fechou e o Domínio não está trabalhando
            if not imp._janela(t, "baixa de") and not t.ocupado():
                sumiu += 1
                if sumiu >= 3:
                    t.log("  a tela 'Baixa de Parcelas' fechou sem mensagem — considero gravado")
                    break
            else:
                sumiu = 0
            passou = time.time() - inicio
            if passou >= aviso:
                t.log(f"  ainda gravando... {int(passou) // 60} min (na tela: '{m[:120]}')")
                aviso += 300
            if passou >= 3 * 3600:
                raise Parar("Não vi a mensagem de lançamentos realizados/gravados em 3 horas depois do Gravar. "
                            "Não cliquei em mais nada.")
            t.dormir(2.0)
        if imp._janela(t, "baixa de"):
            raise Parar("Depois de gravar, a tela 'Baixa de Parcelas' continuou aberta. Parei para conferir.")
        self._fechar_lista(t, xis)
        return f"baixado e gravado — débito = crédito = {deb:.2f}"


LIMITE_ABRIR_S = 90 * 60       # espera máxima para a tela 'Baixa de Parcelas' abrir depois do Pagar/Receber
LIMITE_PESADA_S = 20 * 60      # gerando há mais que isso e não deu certo: a empresa é "pesada"


def trimestres(ini, fim):
    """Divide o período em blocos de até 3 meses de calendário (01/01–31/03, 01/04–30/06…)."""
    partes, a = [], ini
    while a <= fim:
        m = ((a.month - 1) // 3 + 1) * 3                  # último mês do trimestre de 'a'
        ult = dt.date(a.year, m, calendar.monthrange(a.year, m)[1])
        b = min(ult, fim)
        partes.append((a, b))
        a = b + dt.timedelta(days=1)
    return partes


TIPOS_BAIXA = (
    ("entradas", "Pagar", "Entrada", "Entradas"),
    ("saidas", "Receber", "Emissão", "Saídas"),
    ("servicos", "Receber", "Emissão", "Serviços"),
)


class BaixarParcelasTodas(BaixarParcelas):
    """Entradas, Saídas e Serviços numa rodada só: troca de empresa uma vez e faz as três baixas."""

    def __init__(self):
        super().__init__("baixas_todas", "Baixar parcelas — Entradas, Saídas e Serviços", "entradas",
                         "Pagar", "Pagar", "Entrada")
        self.descricao = ("Para cada empresa (trocando uma vez só): baixa de Entradas, depois Saídas, depois "
                          "Serviços — período de/até, situação aberta/parcial, Buscar, Todos, Pagar/Receber, "
                          "Gerar e, se débito = crédito, Gravar (senão cancela aquele tipo e segue). "
                          "Em simulação vai até o Gerar e cancela.")

    def executar_empresa(self, t, codigo, simular):
        d.trazer_para_frente(t)
        d.trocar_empresa(t, codigo)
        partes = []
        for item, botao, radio, rotulo in TIPOS_BAIXA:
            r = BaixarParcelas(f"baixas_{item}", rotulo, item, botao, botao, radio)
            r.periodo, r.competencia = self.periodo, self.competencia
            t.log(f"  — {rotulo} —")
            res = r.baixar(t, codigo, simular)
            t.log(f"    {rotulo}: {res}")
            partes.append(f"{rotulo}: {res}")
        return " · ".join(partes)
