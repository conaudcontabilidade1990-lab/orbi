"""Regerar lançamentos contábeis: Utilitários > Regerar > Lançamentos Contábeis.

Por empresa: período = competência inicial (dia 1) até a final (último dia); Opções: só as duas primeiras
marcadas ("Não regerar lançamentos alterados manualmente" e "... conciliados"); Lançamentos: só Entradas,
Saídas e Serviços; Baixas e Seleção desmarcadas. Regerar -> espera (pode demorar muito) -> Gravar ->
espera (pode demorar). Nunca clica duas vezes em Regerar nem em Gravar.
"""
import time

from .. import dominio as d
from .. import importacao as imp
from ..tela import Parar
from .base import Rotina
from .baixas import _r, data_confere, periodo_da_competencia

MENU_REGERAR = ["lancamentos contabeis"]

# a partir do [X] da janela "Regerar Lançamentos Contábeis" (medido em 1366x768)
R_DATA_INI, R_DATA_FIM = (-724, 58), (-724, 83)
R_LER_INI, R_LER_FIM = (-756, 48, 82, 21), (-756, 73, 82, 21)
# leitura só do texto da data (sem a borda e sem as setinhas), com folga ao redor
R_TXT_INI, R_TXT_FIM = (-756, 46, 68, 25), (-756, 71, 68, 25)
R_REGERAR, R_GRAVAR, R_FECHAR = (-42, 46), (-42, 78), (-42, 110)
OPCOES_MARCAR = {"não regerar lançamentos alterados manualmente": (-491, 52),
                 "não regerar lançamentos conciliados": (-491, 71)}
LANC_MARCAR = {"Entradas": (-858, 179), "Saídas": (-858, 198), "Serviços": (-858, 217)}
# demais caixas habilitadas que devem ficar DESMARCADAS
DESMARCAR = ([(-858, y) for y in (236, 350, 369, 388, 407, 426, 464, 483, 502, 521, 540, 559)]   # Lançamentos
             + [(-491, y) for y in (174, 193, 212, 231, 250, 269)]                                 # Baixas
             + [(-491, y) for y in (385, 431, 477, 521)])                                          # Seleção

FIM_OK = ("sucesso", "gravad", "regerad", "concluid", "finalizad", "realizad")
NADA = ("nenhum", "nao ha", "nao existe", "nao foram encontrad", "nao possui")
PERGUNTA = ("deseja", "confirma")
# perguntas que só abrem relatório/visualização: responde Não (senão abre uma tela e trava a rodada)
PERGUNTA_NAO = ("visualiz", "imprimir", "exibir", "ver os", "listar")


def _trecho(msg, chaves):
    """O pedaço da leitura em volta da palavra-chave encontrada (para o registro)."""
    for k in chaves:
        i = msg.find(k)
        if i >= 0:
            return msg[max(0, i - 60):i + 60].strip()
    return msg[:120]


def _janela(t):
    for xis in t.botoes_fechar("area_janelas"):
        if "regerar" in imp._titulo_da_janela(t, xis):
            return xis
    return None


class RegerarLancamentos(Rotina):
    id = "regerar_lancamentos"
    departamento = "fiscal"
    nome = "Regerar lançamentos contábeis — Entradas, Saídas e Serviços"
    usa_competencia = True
    descricao = ("Utilitários > Regerar > Lançamentos Contábeis: período da competência de/até, opções 'não "
                 "regerar alterados manualmente' e 'conciliados', lançamentos de Entradas, Saídas e Serviços; "
                 "Regerar, espera, Gravar, espera. Em simulação confere a tela e fecha sem regerar.")

    # ---- tela ----
    def _abrir(self, t):
        W, H = t.cfg["resolucao"]
        toda = (0, 0, W, H - 40)
        t.clicar("menu_utilitarios", espera=0.6)
        xr, _ = imp._item(t, "regerar", imp.MENU_UTILITARIOS, toda, "Regerar")
        imp._item(t, "lancamentos contabeis", imp.MENU_UTILITARIOS + MENU_REGERAR,
                  (xr + 120, 0, W - xr - 120, H - 40), "Lançamentos Contábeis")
        xis = t.aguardar(lambda: _janela(t), 30, intervalo=0.5)
        if not xis:
            raise Parar("A tela 'Regerar Lançamentos Contábeis' não abriu.")
        t.dormir(1.0)          # deixa terminar de desenhar
        return xis

    def _ler_data(self, t, xis, regioes, data):
        lidos = []
        for reg in regioes:
            for fator, binar, borda, contr in ((3, False, 0, False), (4, True, 10, False), (5, False, 10, False),
                                               (3, False, 12, True), (2, False, 6, False)):
                lido = t.ler(_r(xis, reg), fator=fator, binarizar=binar, borda=borda, contraste=contr)
                if data_confere(lido, data):
                    return True, lido
                lidos.append(lido)
        return False, next((x for x in lidos if x), "")

    def _data(self, t, xis, clique, regioes, data, nome):
        lido = ""
        for _ in range(2):
            t.clicar_em(*_r(xis, clique), espera=0.2)
            t.teclas("home")
            t.digitar(data.strftime("%d%m%Y"), espera=0.3)
            t.teclas("tab")
            t.dormir(0.6)
            ok, lido = self._ler_data(t, xis, regioes, data)
            if ok:
                return
        t.log(f"  [X] da janela em {xis}; leitura da data {nome}: '{lido}'")
        raise Parar(f"Não consegui preencher a data {nome} com {data:%d/%m/%Y} (lido: '{lido}').")

    @staticmethod
    def _marcada(t, x, y):
        return max(t.escuros_em(cx, y) for cx in (x - 1, x, x + 1)) >= 9

    def _deixar(self, t, xis, off, marcar, nome):
        x, y = _r(xis, off)
        if self._marcada(t, x, y) == marcar:
            return
        t.clicar_em(x, y, espera=0.3)
        # o Domínio às vezes demora a redesenhar a caixa: confere por até 3 s antes de desistir
        if not t.aguardar(lambda: self._marcada(t, x, y) == marcar, 3, intervalo=0.3):
            raise Parar(f"Não consegui {'marcar' if marcar else 'desmarcar'} '{nome}'.")

    def _gravar_habilitado(self, t, xis):
        x, y = _r(xis, R_GRAVAR)
        return sum(t.escuros_em(cx, y) for cx in range(x - 16, x + 17, 8)) >= 12

    def _mensagem(self, t, base):
        """Texto novo no meio da tela (caixa de mensagem), ignorando o que já estava na janela."""
        W, H = t.cfg["resolucao"]
        txt = t.ler((W // 2 - 320, H // 2 - 170, 640, 340))
        return "" if txt == base else txt

    def _esperar(self, t, xis, base, pronto, etapa, limite=4 * 3600):
        """Espera a etapa terminar: mensagem de fim/nada/pergunta, ou pronto() estável sem ampulheta."""
        inicio, aviso, estavel = time.time(), 300, 0
        while True:
            t.dormir(3)
            msg = self._mensagem(t, base)
            if msg:
                if any(p in msg for p in PERGUNTA):
                    if any(p in msg for p in PERGUNTA_NAO):
                        t.log(f"  pergunta do Domínio: '…{_trecho(msg, PERGUNTA)}…' — respondo Não")
                        t.teclas("n")
                        t.dormir(1.5)
                        if any(p in self._mensagem(t, base) for p in PERGUNTA_NAO):  # N não funcionou: Tab até o Não
                            t.teclas("tab")
                            t.teclas("enter")
                            t.dormir(1.5)
                    else:
                        t.log(f"  pergunta do Domínio: '…{_trecho(msg, PERGUNTA)}…' — respondo Sim (Enter)")
                        t.teclas("enter")
                        t.dormir(1.5)
                    continue
                if any(p in msg for p in NADA):
                    t.log(f"  Domínio: '…{_trecho(msg, NADA)}…'")
                    t.teclas("enter")
                    return "nada"
                if any(p in msg for p in FIM_OK):
                    t.log(f"  Domínio: '…{_trecho(msg, FIM_OK)}…'")
                    t.teclas("enter")
                    t.dormir(1.0)
                    return "ok"
                if "erro" in msg or "atencao" in msg or "aviso" in msg:
                    t.foto(f"regerar_{etapa}_mensagem")
                    raise Parar(f"Mensagem inesperada ao {etapa}: '{msg[:160]}'. Deixei a mensagem na tela.")
            if not t.ocupado() and pronto():
                estavel += 1
                if estavel >= 3:
                    return "pronto"
            else:
                estavel = 0
            passou = time.time() - inicio
            if passou >= aviso:
                t.log(f"  ainda {etapa}... {int(passou) // 60} min")
                aviso += 300
            if passou >= limite:
                t.foto(f"regerar_{etapa}_demorou")
                raise Parar(f"O Domínio não terminou de {etapa} em {limite // 3600} h. Não cliquei em nada.")

    # ---- por empresa ----
    def executar_empresa(self, t, codigo, simular):
        d.trazer_para_frente(t)
        d.trocar_empresa(t, codigo)
        ini, fim = periodo_da_competencia(self.competencia)
        xis = self._abrir(t)

        t.log(f"  tela Regerar aberta ([X] em {xis[0]},{xis[1]})")
        self._data(t, xis, R_DATA_INI, (R_TXT_INI, R_LER_INI), ini, "inicial")
        self._data(t, xis, R_DATA_FIM, (R_TXT_FIM, R_LER_FIM), fim, "final")
        for nome, off in OPCOES_MARCAR.items():
            self._deixar(t, xis, off, True, nome)
        for nome, off in LANC_MARCAR.items():
            self._deixar(t, xis, off, True, f"Lançamentos: {nome}")
        for off in DESMARCAR:
            self._deixar(t, xis, off, False, "outra opção")
        periodo = f"{ini:%d/%m/%Y} a {fim:%d/%m/%Y}"

        if simular:
            t.foto(f"simulacao_regerar_{codigo}")
            t.clicar_em(*_r(xis, R_FECHAR), espera=1.0)
            return f"SIMULAÇÃO ok — tela conferida ({periodo}), nada regerado"

        W, H = t.cfg["resolucao"]
        base = t.ler((W // 2 - 320, H // 2 - 170, 640, 340))
        t.log(f"  regerando {periodo} (Entradas, Saídas e Serviços)...")
        t.clicar_em(*_r(xis, R_REGERAR), espera=1.5)
        r = self._esperar(t, xis, base, lambda: self._gravar_habilitado(t, xis), "regerar")
        if r == "nada" or not self._gravar_habilitado(t, xis):
            t.clicar_em(*_r(xis, R_FECHAR), espera=1.0)
            return f"nada para regerar ({periodo})"

        base = t.ler((W // 2 - 320, H // 2 - 170, 640, 340))
        t.log("  regerado — gravando...")
        t.clicar_em(*_r(xis, R_GRAVAR), espera=1.5)
        self._esperar(t, xis, base, lambda: not self._gravar_habilitado(t, xis), "gravar")
        xis2 = _janela(t)
        if xis2:
            t.clicar_em(*_r(xis2, R_FECHAR), espera=1.0)
        return f"regerado e gravado ({periodo})"
