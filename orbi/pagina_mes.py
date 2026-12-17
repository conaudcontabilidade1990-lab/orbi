"""Página "Visão do mês": empresas × etapas da competência, com o que já foi feito (em qualquer um dos
computadores) e o que falta; um clique monta a rodada do que falta. Ao lado, os computadores, com
Parar à distância e a foto do último erro."""
import datetime as dt
import os
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from . import comandos, historico_mes, portal, status_pc
from .graficos import COR, cor
from .linha_tempo import caber

COLUNAS = historico_mes.COLUNAS
ALT, CAB, NOME, FALTA = 30, 26, 170, 80
COM_REGISTRO = "Empresas com registro no mês"


def _f(tam=13, peso="normal"):
    return ctk.CTkFont(family="Segoe UI", size=tam, weight=peso)


def falta(dados_emp, cols):
    """Etapas (entre as escolhidas) sem registro de sucesso/advertência."""
    return [c for c in cols if (dados_emp or {}).get(c, {}).get("status") not in ("sucesso", "advertencia")]


class Grade:
    """Grade empresas × etapas desenhada num Canvas (rápida com centenas de empresas)."""

    def __init__(self, master, ao_clicar):
        self.c = tk.Canvas(master, highlightthickness=0, bd=0)
        self.escuro, self.linhas, self.cols, self.ao_clicar = False, [], [], ao_clicar
        self._areas = []
        self.c.bind("<Configure>", lambda e: self.desenhar())
        self.c.bind("<Button-1>", self._clique)
        self.c.bind("<Motion>", self._mover)
        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.c.bind(ev, self._rolar)
        self.dica = None

    def tema(self, escuro, fundo):
        self.escuro = escuro
        self.c.configure(bg=fundo)
        self.desenhar()

    def definir(self, linhas, cols):
        self.linhas, self.cols = linhas, cols
        self.c.yview_moveto(0)
        self.desenhar()

    def _k(self, n):
        return cor(n, self.escuro)

    def desenhar(self):
        c = self.c
        try:
            c.delete("all")
            w = max(400, c.winfo_width())
        except tk.TclError:
            return
        self._areas = []
        n = max(1, len(self.cols))
        larg = (w - NOME - FALTA) / n
        fb, fn = ("Segoe UI", 9, "bold"), ("Segoe UI", 9)
        c.create_text(4, CAB / 2, text="EMPRESA", anchor="w", fill=self._k("suave"), font=fb)
        for j, (col, rot) in enumerate(self.cols):
            c.create_text(NOME + j * larg + 4, CAB / 2, text=caber(rot.upper(), larg - 8, fb),
                          anchor="w", fill=self._k("suave"), font=fb)
        c.create_text(NOME + n * larg + 8, CAB / 2, text="FALTA", anchor="w", fill=self._k("suave"), font=fb)
        for i, (cod, nome, dados) in enumerate(self.linhas):
            y = CAB + i * ALT
            c.create_text(6, y + ALT / 2, text=caber(f"{cod}  {nome}", NOME - 14, fn), anchor="w", fill=self._k("texto"), font=fn)
            for j, (col, _) in enumerate(self.cols):
                reg = (dados or {}).get(col)
                st = (reg or {}).get("status")
                x0, x1 = NOME + j * larg + 2, NOME + (j + 1) * larg - 4
                y0, y1 = y + 4, y + ALT - 4
                if st in ("sucesso", "advertencia", "erro"):
                    c.create_rectangle(x0, y0, x1, y1, fill=self._k(st), outline="")
                else:
                    c.create_rectangle(x0, y0, x1, y1, fill="", outline=self._k("borda"), dash=(3, 2))
                self._areas.append((x0, y0, x1, y1, cod, col, reg))
            fal = falta(dados, [c_ for c_, _ in self.cols])
            erro = any((dados or {}).get(c_, {}).get("status") == "erro" for c_, _ in self.cols)
            txt = "pronta" if not fal else (f"{len(fal)} etapa(s)" if not erro else f"erro · {len(fal)}")
            corx = self._k("sucesso_texto") if not fal else (self._k("erro_texto") if erro else self._k("texto"))
            c.create_text(NOME + n * larg + 8, y + ALT / 2, text=txt, anchor="w", fill=corx, font=fb if not fal else fn)
        c.configure(scrollregion=(0, 0, w, CAB + len(self.linhas) * ALT + 4))

    def _achar(self, e):
        x, y = self.c.canvasx(e.x), self.c.canvasy(e.y)
        for x0, y0, x1, y1, cod, col, reg in self._areas:
            if x0 <= x <= x1 and y0 <= y <= y1:
                return cod, col, reg
        return None

    def _clique(self, e):
        a = self._achar(e)
        if a:
            self.ao_clicar(*a)

    def _mover(self, e):
        a = self._achar(e)
        self.c.configure(cursor="hand2" if a else "")
        if self.dica:
            if not a:
                self.dica("")
                return
            cod, col, reg = a
            nome = dict(self.cols).get(col, col)
            if reg:
                q = reg.get("quando", "")
                self.dica(f"{cod} · {nome}: {reg.get('status')} em {q[8:10]}/{q[5:7]} {q[11:16]} — "
                          f"{reg.get('texto', '')[:120]}  (clique para rodar de novo)")
            else:
                self.dica(f"{cod} · {nome}: ainda não feito neste mês (clique para montar a rodada)")

    def _rolar(self, e):
        passo = -1 if (getattr(e, "num", 0) == 4 or getattr(e, "delta", 0) > 0) else 1
        self.c.yview_scroll(passo * 2, "units")


class PaginaMes:
    def __init__(self, app):
        self.app = app
        self.dados = {}
        hoje = dt.date.today()
        ant = hoje.replace(day=1) - dt.timedelta(days=1)
        self.comp = (ant.year, ant.month)
        pg = self.pg = ctk.CTkFrame(app.conteudo, fg_color="transparent")
        corpo = ctk.CTkFrame(pg, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=24, pady=(18, 4))

        topo = ctk.CTkFrame(corpo, fg_color="transparent")
        topo.pack(fill="x")
        tit = ctk.CTkFrame(topo, fg_color="transparent")
        tit.pack(side="left", fill="x", expand=True)
        self.lbl_tit = ctk.CTkLabel(tit, text="", font=_f(24, "bold"), text_color=COR["texto"], anchor="w")
        self.lbl_tit.pack(fill="x")
        ctk.CTkLabel(tit, text="O que já foi feito em cada empresa, em qualquer computador. Clique numa célula para "
                     "montar a rodada.", font=_f(12), text_color=COR["suave"], anchor="w").pack(fill="x")
        nav = ctk.CTkFrame(topo, fg_color="transparent")
        nav.pack(side="right", anchor="s")
        bt = dict(width=34, height=32, corner_radius=8, font=_f(13, "bold"), fg_color=COR["cartao"], border_width=1,
                  border_color=COR["borda"], text_color=COR["texto"], hover_color=COR["trilho"])
        ctk.CTkButton(nav, text="◀", command=lambda: self.mudar_mes(-1), **bt).pack(side="left")
        ctk.CTkButton(nav, text="▶", command=lambda: self.mudar_mes(1), **bt).pack(side="left", padx=(4, 0))
        ctk.CTkButton(nav, text="↻", command=self.carregar, **bt).pack(side="left", padx=(4, 0))

        filtros = ctk.CTkFrame(corpo, fg_color="transparent")
        filtros.pack(fill="x", pady=(10, 8))
        self.var_univ = tk.StringVar(value=app.cfg.get("mes_universo") or COM_REGISTRO)
        self.om_univ = ctk.CTkOptionMenu(filtros, variable=self.var_univ, values=[COM_REGISTRO], width=250, height=30,
                                         corner_radius=8, font=_f(12), dropdown_font=_f(12), dynamic_resizing=False,
                                         fg_color=COR["caixa"], text_color=COR["texto"], button_color=COR["borda"],
                                         button_hover_color=COR["trilho"], command=lambda v: self._universo_mudou())
        self.om_univ.pack(side="left")
        self.var_so_falta = tk.BooleanVar(value=bool(app.cfg.get("mes_so_falta", False)))
        ctk.CTkSwitch(filtros, text="Só o que falta", variable=self.var_so_falta, font=_f(12), text_color=COR["texto"],
                      progress_color=COR["azul"], command=self._filtro_mudou).pack(side="left", padx=14)
        escolhidas = set(app.cfg.get("mes_colunas") or [c for c, _ in COLUNAS])
        self.var_cols = {}
        for col, rot in COLUNAS:
            v = tk.BooleanVar(value=col in escolhidas)
            self.var_cols[col] = v
            ctk.CTkCheckBox(filtros, text=rot, variable=v, font=_f(12), text_color=COR["texto"], checkbox_width=16,
                            checkbox_height=16, width=20, command=self._filtro_mudou).pack(side="left", padx=(8, 0))

        baixo = ctk.CTkFrame(corpo, fg_color="transparent")
        baixo.pack(fill="both", expand=True)
        self.card_pcs = app._cartao(baixo, width=250)
        self.card_pcs.pack(side="right", fill="y")
        self.card_pcs.pack_propagate(False)
        esq = app._cartao(baixo)
        esq.pack(side="left", fill="both", expand=True, padx=(0, 12))
        self.box = ctk.CTkFrame(esq, fg_color="transparent")
        self.box.pack(fill="both", expand=True, padx=12, pady=(10, 0))
        self.grade = Grade(self.box, self.clicou)
        self.grade.c.pack(fill="both", expand=True)
        self.lbl_dica = ctk.CTkLabel(esq, text="", font=_f(11), text_color=COR["suave"], anchor="w")
        self.lbl_dica.pack(fill="x", padx=16)
        self.grade.dica = lambda t: self.lbl_dica.configure(text=t)
        acao = ctk.CTkFrame(esq, fg_color="transparent")
        acao.pack(fill="x", padx=14, pady=(4, 12))
        self.lbl_resumo = ctk.CTkLabel(acao, text="", font=_f(12), text_color=COR["texto"], anchor="w")
        self.lbl_resumo.pack(side="left")
        self.bt_montar = ctk.CTkButton(acao, text="Montar rodada com o que falta", height=36, corner_radius=10,
                                       font=_f(12, "bold"), fg_color=COR["azul"], hover_color=COR["azul_hover"],
                                       command=self.montar_rodada)
        self.bt_montar.pack(side="right")
        self.var_col_acao = tk.StringVar(value=COLUNAS[-1][1])
        self.om_col = ctk.CTkOptionMenu(acao, variable=self.var_col_acao, values=[r for _, r in COLUNAS], width=120,
                                        height=36, corner_radius=8, font=_f(12), dropdown_font=_f(12),
                                        fg_color=COR["caixa"], text_color=COR["texto"], button_color=COR["borda"],
                                        button_hover_color=COR["trilho"], command=lambda v: self._resumir())
        self.om_col.pack(side="right", padx=8)

        ctk.CTkLabel(self.card_pcs, text="Computadores", font=_f(15, "bold"), text_color=COR["texto"],
                     anchor="w").pack(fill="x", padx=14, pady=(12, 4))
        self.box_pcs = ctk.CTkScrollableFrame(self.card_pcs, fg_color="transparent")
        self.box_pcs.pack(fill="both", expand=True, padx=4, pady=(0, 8))
        self._titulo()
        self.atualizar_selecoes()

    # ---- dados ----
    def _titulo(self):
        a, m = self.comp
        self.lbl_tit.configure(text=f"Visão do mês · {m:02d}/{a}")

    def mudar_mes(self, d):
        a, m = self.comp
        m += d
        if m == 0:
            a, m = a - 1, 12
        elif m == 13:
            a, m = a + 1, 1
        self.comp = (a, m)
        self._titulo()
        self.carregar()

    def atualizar_selecoes(self):
        nomes = [COM_REGISTRO] + [s.get("nome", "") for s in self.app.selecoes]
        self.om_univ.configure(values=nomes)
        if self.var_univ.get() not in nomes:
            self.var_univ.set(COM_REGISTRO)

    def carregar(self):
        a, m = self.comp
        comp = f"{a:04d}-{m:02d}"
        self.lbl_resumo.configure(text="Carregando…")

        def trabalho():
            try:
                dados = historico_mes.ler(comp)
            except Exception as e:      # noqa: BLE001
                dados = e
            try:
                pcs = status_pc.ler_todos()
            except Exception:       # noqa: BLE001
                pcs = []
            self.app.fila.put(("chamar", lambda: self._chegou(comp, dados, pcs)))
        self.app._em_thread(trabalho)

    def _chegou(self, comp, dados, pcs):
        if not self.pg.winfo_exists():
            return
        if isinstance(dados, Exception):
            self.dados = {}
            self.desenhar()
            self.lbl_resumo.configure(text=f"Não consegui ler o histórico ({dados}).")
        else:
            self.dados = dados
            self.desenhar()
        self._mostrar_pcs(pcs)

    def _universo_mudou(self):
        self.app.cfg["mes_universo"] = self.var_univ.get()
        self.desenhar()

    def _filtro_mudou(self):
        self.app.cfg["mes_so_falta"] = bool(self.var_so_falta.get())
        self.app.cfg["mes_colunas"] = [c for c, v in self.var_cols.items() if v.get()]
        self.desenhar()

    def cols(self):
        return [(c, r) for c, r in COLUNAS if self.var_cols[c].get()]

    def linhas(self):
        por = {e["codigo"]: e.get("nome", "") for e in self.app.empresas if e.get("codigo")}
        if self.var_univ.get() == COM_REGISTRO:
            cods = sorted(self.dados, key=lambda c: (len(c), c))
        else:
            sel = next((s for s in self.app.selecoes if s.get("nome") == self.var_univ.get()), None)
            lista = portal.aplicar_filtros(self.app.empresas, (sel or {}).get("filtros") or {})
            cods = [e["codigo"] for e in lista if e.get("codigo")]
        cols = [c for c, _ in self.cols()]
        out = []
        for c in cods:
            d = self.dados.get(c, {})
            if self.var_so_falta.get() and not falta(d, cols):
                continue
            out.append((c, (por.get(c) or d.get("nome") or "")[:40], d))
        return out

    def desenhar(self):
        self.grade.definir(self.linhas(), self.cols())
        self._resumir()

    def _resumir(self):
        col = next((c for c, r in COLUNAS if r == self.var_col_acao.get()), "das")
        faltam = self._faltam(col)
        n = len(self.grade.linhas)
        rot = dict(COLUNAS)[col]
        self.lbl_resumo.configure(text=f"{n} empresa(s)  ·  {rot}: falta em {len(faltam)}")
        self.bt_montar.configure(state="normal" if faltam else "disabled")

    def _faltam(self, col):
        return [c for c, _, d in self.grade.linhas if (d or {}).get(col, {}).get("status") not in ("sucesso", "advertencia")]

    # ---- ações ----
    def _comp_txt(self):
        a, m = self.comp
        return f"{a:04d}-{m:02d}"

    def clicou(self, cod, col, reg):
        rot = historico_mes.ROTINA_DA_COLUNA[col]
        self.app.preparar_execucao(rot, [cod], self._comp_txt())

    def montar_rodada(self):
        col = next((c for c, r in COLUNAS if r == self.var_col_acao.get()), "das")
        cods = self._faltam(col)
        if cods:
            self.app.preparar_execucao(historico_mes.ROTINA_DA_COLUNA[col], cods, self._comp_txt())

    # ---- computadores ----
    def _mostrar_pcs(self, pcs):
        box = self.box_pcs
        for w in box.winfo_children():
            w.destroy()
        if not pcs:
            ctk.CTkLabel(box, text="Nenhum computador enviou a situação ainda.", font=_f(11), text_color=COR["suave"],
                         wraplength=200).pack(pady=20)
            return
        for pc, d, online in pcs:
            self.app.cartao_pc_compacto(box, pc, d, online)
