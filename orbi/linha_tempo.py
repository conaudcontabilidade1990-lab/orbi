"""Linha do tempo da rodada: uma linha por empresa, uma coluna por etapa, com o estado e o tempo de
cada célula. Desenhada num Canvas (rápida mesmo com muitas empresas) e com rolagem."""
import time
import tkinter as tk
import tkinter.font as tkfont

from .graficos import cor

ALT = 34          # altura de cada linha
CAB = 26          # altura do cabeçalho
NOME = 170        # largura da coluna da empresa


def duracao(s):
    s = int(max(0, s or 0))
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    return f"{s // 3600} h {(s % 3600) // 60:02d}"


_medidas = {}


def caber(texto, largura, fonte):
    """Corta o texto (com …) para caber na largura em pixels."""
    texto = str(texto)
    try:
        f = _medidas.get(fonte) or _medidas.setdefault(fonte, tkfont.Font(font=fonte))
        if f.measure(texto) <= largura:
            return texto
        while texto and f.measure(texto + "…") > largura:
            texto = texto[:-1]
        return texto + "…"
    except tk.TclError:
        n = max(3, int(largura / 7))
        return texto if len(texto) <= n else texto[:n - 1] + "…"


def _corrido(s):
    s = int(max(0, s))
    return f"{s // 60}:{s % 60:02d}" if s < 3600 else f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}"


class LinhaDoTempo:
    def __init__(self, master, ao_passar=None):
        self.c = tk.Canvas(master, highlightthickness=0, bd=0, height=200)
        self.escuro = False
        self.fundo = "#ffffff"
        self.cols, self.rows, self.nomes, self.cel = [], [], {}, {}
        self.atual = None
        self.ao_passar = ao_passar
        self._fonte = ("Segoe UI", 9)
        self._fonte_b = ("Segoe UI", 9, "bold")
        self._areas = []
        self.c.bind("<Configure>", lambda e: self.desenhar())
        self.c.bind("<Motion>", self._mover)
        self.c.bind("<Leave>", lambda e: self.ao_passar and self.ao_passar(""))
        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.c.bind(ev, self._rolar)

    # ---- dados ----
    def comecar(self, cols, empresas, nomes):
        self.cols = list(cols)
        self.rows = list(empresas)
        self.nomes = dict(nomes or {})
        self.cel = {(e, c): {"estado": "aguardando"} for e in self.rows for c, _ in self.cols}
        self.atual = None
        self.c.yview_moveto(0)
        self.desenhar()

    def etapa(self, empresa, col, estado, texto=""):
        if empresa not in self.rows:
            self.rows.append(empresa)
        k = (empresa, col)
        d = self.cel.setdefault(k, {"estado": "aguardando"})
        agora = time.time()
        if estado == "rodando":
            d.update(estado="rodando", ini=agora, texto="")
            self.atual = empresa
            self._mostrar_atual()
        else:
            if d.get("ini") and "dur" not in d:
                d["dur"] = agora - d["ini"]
            d.update(estado=estado, texto=texto or d.get("texto", ""))
        self.desenhar()

    def empresa_fim(self, empresa, status, texto=""):
        """Fecha a linha da empresa: o que ainda roda recebe o status final; o que não chegou a rodar
        fica marcado como não feito."""
        agora = time.time()
        for c, _ in self.cols:
            d = self.cel.setdefault((empresa, c), {"estado": "aguardando"})
            if d["estado"] == "rodando":
                d["dur"] = agora - d.get("ini", agora)
                d.update(estado=status, texto=texto)
            elif d["estado"] == "aguardando":
                d.update(estado="pulada" if status == "erro" else "aguardando")
        self.desenhar()

    def pular_checagem(self, empresa, motivo):
        for c, _ in self.cols:
            self.cel[(empresa, c)] = {"estado": "nada", "texto": motivo}
        self.desenhar()

    # ---- tema e desenho ----
    def tema(self, escuro, fundo):
        self.escuro, self.fundo = escuro, fundo
        self.c.configure(bg=fundo)
        self.desenhar()

    def _k(self, nome):
        return cor(nome, self.escuro)

    def _estilo(self, d):
        e = d["estado"]
        if e == "sucesso":
            return self._k("sucesso_fundo"), self._k("sucesso_texto"), f"✓ {duracao(d.get('dur'))}"
        if e == "advertencia":
            return self._k("advertencia_fundo"), self._k("advertencia_texto"), f"! {duracao(d.get('dur'))} · aviso"
        if e == "erro":
            return self._k("erro_fundo"), self._k("erro_texto"), f"✕ {d.get('texto') or 'erro'}"
        if e == "rodando":
            return self._k("azul"), "#ffffff", f"● rodando… {_corrido(time.time() - d.get('ini', time.time()))}"
        if e == "pulada":
            return None, self._k("suave"), "— não feita"
        if e == "nada":
            return None, self._k("suave"), "nada a fazer"
        return None, self._k("suave"), "a seguir"

    def desenhar(self):
        c = self.c
        try:
            c.delete("all")
            w = max(300, c.winfo_width())
        except tk.TclError:
            return
        self._areas = []
        n = max(1, len(self.cols))
        larg = (w - NOME - 8) / n
        suave, texto = self._k("suave"), self._k("texto")
        c.create_text(4, CAB / 2, text="EMPRESA", anchor="w", fill=suave, font=self._fonte_b)
        for j, (_, rot) in enumerate(self.cols):
            c.create_text(NOME + j * larg + 6, CAB / 2, text=caber(rot.upper(), larg - 12, self._fonte_b),
                          anchor="w", fill=suave, font=self._fonte_b)
        for i, emp in enumerate(self.rows):
            y = CAB + i * ALT
            if emp == self.atual:
                c.create_rectangle(0, y + 1, w, y + ALT - 1, fill=self._k("azul_fundo"), outline="")
            nome = (self.nomes.get(emp) or "").strip()
            rot = f"{emp}  {nome}" if nome else str(emp)
            c.create_text(6, y + ALT / 2, text=caber(rot, NOME - 14, self._fonte), anchor="w", fill=texto,
                          font=self._fonte)
            for j, (col, _) in enumerate(self.cols):
                d = self.cel.get((emp, col), {"estado": "aguardando"})
                fundo, cor_txt, txt = self._estilo(d)
                x0, x1 = NOME + j * larg + 2, NOME + (j + 1) * larg - 4
                if fundo:
                    self._pilula(x0, y + 6, x1, y + ALT - 6, fundo)
                c.create_text(x0 + 8, y + ALT / 2, text=caber(txt, x1 - x0 - 14, self._fonte),
                              anchor="w", fill=cor_txt, font=self._fonte)
                self._areas.append((x0, y, x1, y + ALT, emp, col, d))
        c.configure(scrollregion=(0, 0, w, CAB + len(self.rows) * ALT + 4))

    def _pilula(self, x0, y0, x1, y1, fill, r=6):
        c = self.c
        pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
               x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        c.create_polygon(pts, smooth=True, fill=fill, outline="")

    def _mostrar_atual(self):
        if self.atual not in self.rows:
            return
        total = CAB + len(self.rows) * ALT
        y = CAB + self.rows.index(self.atual) * ALT
        try:
            h = self.c.winfo_height()
            topo = self.c.canvasy(0)
            if y < topo or y + ALT > topo + h:
                self.c.yview_moveto(max(0, (y - ALT * 2)) / max(1, total))
        except tk.TclError:
            pass

    def _rolar(self, e):
        passo = -1 if (getattr(e, "num", 0) == 4 or getattr(e, "delta", 0) > 0) else 1
        self.c.yview_scroll(passo * 2, "units")

    def _mover(self, e):
        if not self.ao_passar:
            return
        x, y = self.c.canvasx(e.x), self.c.canvasy(e.y)
        for x0, y0, x1, y1, emp, col, d in self._areas:
            if x0 <= x <= x1 and y0 <= y <= y1:
                nome = dict(self.cols).get(col, col)
                t = d.get("texto") or {"aguardando": "ainda não começou", "rodando": "em andamento",
                                       "pulada": "não feita (a empresa teve erro antes)"}.get(d["estado"], "")
                self.ao_passar(f"Empresa {emp} · {nome}: {t}"[:220])
                return
        self.ao_passar("")
