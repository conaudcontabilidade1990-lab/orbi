"""Tela Executar do Orbi em três momentos:

1. Montar a rodada: três blocos (o quê → em quem → quando e como), atalhos para rodar de novo a
   última e rodadas favoritas, e o botão Iniciar dizendo exatamente o que vai fazer.
2. Rodando: progresso com previsão de término, linha do tempo empresa × etapa e o cartão do último
   problema (a empresa com erro é pulada na hora; ela volta na lista do fim).
3. Fim da rodada: placar e as pendências, cada uma com a explicação, a foto e "Rodar de novo".

É um "mixin" da classe App (usa self.cfg, self.fila, self.log, fonte etc.)."""
import datetime as dt
import os
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk
from PIL import Image

from . import comandos, estatisticas, historico_mes, pesadas, retomar
from . import config as cfgmod
from .graficos import COR, Anel, contar, cor
from .linha_tempo import LinhaDoTempo, duracao

ROTULO_CURTO = {"importar_xml": "Importar XML", "parcelas_todas": "Gerar parcelas", "baixas_todas": "Baixar parcelas",
                "regerar_lancamentos": "Regerar", "emitir_das": "Emitir DAS"}
CAMPOS_CONFIG = ("rotina", "fonte", "codigos", "selecao", "comp_ini", "comp_fim", "periodo_ini", "periodo_fim",
                 "pasta_xml", "passos", "simular")


def _f(tam=13, peso="normal"):
    return ctk.CTkFont(family="Segoe UI", size=tam, weight=peso)


class ExecutarMixin:
    # =========================================================================================
    # 1. montar a rodada
    # =========================================================================================
    def _pagina_executar(self):
        pg = ctk.CTkFrame(self.conteudo, fg_color="transparent")
        corpo = ctk.CTkFrame(pg, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=24, pady=(18, 4))
        self.corpo_exec = corpo
        if not self.rotinas:
            self._titulo(corpo, "Executar", "Três passos: o quê, em quem e como.")
            ctk.CTkLabel(corpo, text="Seu usuário não tem acesso, no portal, a nenhum departamento com rotinas "
                         "no Orbi. Peça a um administrador para liberar o departamento.",
                         font=_f(13), text_color=COR["texto"], wraplength=600, justify="left").pack(anchor="w")
            return pg

        self.fr_cfg = ctk.CTkFrame(corpo, fg_color="transparent")
        self.fr_run = ctk.CTkFrame(corpo, fg_color="transparent")
        self.fr_fim = ctk.CTkFrame(corpo, fg_color="transparent")
        self._montar_config(self.fr_cfg)
        self._montar_rodando(self.fr_run)
        self.modo_exec = None
        self._ver_exec("config")
        self._tema_graficos()
        self._filtrar_rotinas(manter=self._ultima.nome)
        self._mostrar_fonte()
        self._atualizar_fonte()
        self._modo_mudou()
        self.root.after(200, self._mostrar_retomar)
        self._em_thread(self._carregar_pesadas)
        return pg

    def _ver_exec(self, modo):
        if getattr(self, "modo_exec", None) == modo:
            return
        for fr in (self.fr_cfg, self.fr_run, self.fr_fim):
            fr.pack_forget()
        {"config": self.fr_cfg, "rodando": self.fr_run, "fim": self.fr_fim}[modo].pack(fill="both", expand=True)
        self.modo_exec = modo
        if modo == "config":
            self.root.after(50, self._mostrar_retomar)

    def _bloco(self, master, numero, titulo):
        c = self._cartao(master)
        f = ctk.CTkFrame(c, fg_color="transparent")
        f.pack(fill="both", expand=True, padx=16, pady=14)
        ctk.CTkLabel(f, text=numero, font=_f(11, "bold"), text_color=COR["azul"], anchor="w").pack(fill="x")
        ctk.CTkLabel(f, text=titulo, font=_f(15, "bold"), text_color=COR["texto"], anchor="w").pack(fill="x", pady=(0, 8))
        return c, f

    def _rotulo(self, master, txt):
        ctk.CTkLabel(master, text=txt, font=_f(11, "bold"), text_color=COR["suave"], anchor="w").pack(fill="x")

    def _montar_config(self, raiz):
        from .rotinas.sequencia import ORDEM, ROTULOS
        from . import conta

        topo = ctk.CTkFrame(raiz, fg_color="transparent")
        topo.pack(fill="x")
        tit = ctk.CTkFrame(topo, fg_color="transparent")
        tit.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(tit, text="Executar", font=_f(24, "bold"), text_color=COR["texto"], anchor="w").pack(fill="x")
        ctk.CTkLabel(tit, text="Três passos: o quê, em quem e como.", font=_f(13), text_color=COR["suave"],
                     anchor="w").pack(fill="x")
        self.fr_atalhos = ctk.CTkFrame(topo, fg_color="transparent")
        self.fr_atalhos.pack(side="right", anchor="s")
        self._desenhar_atalhos()

        # aviso "continuar de onde parou"
        self.fr_retomar = ctk.CTkFrame(raiz, fg_color=COR["advertencia_fundo"], corner_radius=10, border_width=1,
                                       border_color=COR["advertencia"])
        self.lbl_retomar = ctk.CTkLabel(self.fr_retomar, text="", font=_f(12), text_color=COR["texto"],
                                        justify="left", anchor="w", wraplength=520)
        self.lbl_retomar.pack(side="left", fill="x", expand=True, padx=12, pady=8)
        ctk.CTkButton(self.fr_retomar, text="Descartar", width=90, height=30, corner_radius=8, fg_color=COR["borda"],
                      hover_color=COR["trilho"], text_color=COR["texto"], command=self._descartar_retomar
                      ).pack(side="right", padx=(4, 10))
        ctk.CTkButton(self.fr_retomar, text="Continuar de onde parou", height=30, corner_radius=8,
                      command=self._continuar_retomar).pack(side="right", padx=4)

        self.grade_cfg = ctk.CTkFrame(raiz, fg_color="transparent")
        self.grade_cfg.pack(fill="both", expand=True, pady=(12, 10))
        self.grade_cfg.columnconfigure((0, 1, 2), weight=1, uniform="bloco")
        self.grade_cfg.rowconfigure(0, weight=1)

        # ---- 1 · o quê ----
        c1, f = self._bloco(self.grade_cfg, "1 · O QUÊ", "Rotina")
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        deps = [d for d in conta.DEPARTAMENTOS if any(r.departamento == d for r in self.rotinas)]
        self._ultima = next((r for r in self.rotinas if r.id == self.cfg.get("ultima_rotina")), self.rotinas[0])
        menu = dict(height=34, corner_radius=8, font=_f(12), dropdown_font=_f(12), dynamic_resizing=False,
                    fg_color=COR["caixa"], text_color=COR["texto"], button_color=COR["borda"],
                    button_hover_color=COR["trilho"])
        self.var_dep = tk.StringVar(value=conta.DEPARTAMENTOS[self._ultima.departamento])
        self.om_dep = ctk.CTkOptionMenu(f, variable=self.var_dep, values=[conta.DEPARTAMENTOS[d] for d in deps],
                                        command=lambda v: self._filtrar_rotinas(), **menu)
        if len(deps) > 1:
            self.om_dep.pack(fill="x", pady=(0, 6))
        self.var_rotina = tk.StringVar(value=self._ultima.nome)
        self.om_rot = ctk.CTkOptionMenu(f, variable=self.var_rotina, values=[self._ultima.nome],
                                        command=lambda v: self._descricao(), **menu)
        self.om_rot.pack(fill="x")
        self.lbl_desc = ctk.CTkLabel(f, text="", font=_f(11), text_color=COR["suave"], anchor="w",
                                     justify="left", wraplength=240)
        self.lbl_desc.pack(fill="x", pady=(6, 8))
        f.bind("<Configure>", lambda e: self.lbl_desc.configure(wraplength=max(160, e.width - 6)))
        self.fr_passos = ctk.CTkFrame(f, fg_color="transparent")
        self._rotulo(self.fr_passos, "ETAPAS (em ordem)")
        grade = ctk.CTkFrame(self.fr_passos, fg_color="transparent")
        grade.pack(fill="x", pady=(4, 0))
        marcados = set(self.cfg.get("sequencia_passos") or ORDEM)
        self.var_passos = {}
        for k, pid in enumerate(ORDEM):
            v = tk.BooleanVar(value=pid in marcados)
            self.var_passos[pid] = v
            ctk.CTkCheckBox(grade, text=ROTULOS[pid], variable=v, font=_f(12), text_color=COR["texto"],
                            checkbox_width=18, checkbox_height=18, command=self._passos_mudaram
                            ).grid(row=k, column=0, sticky="w", pady=2)

        # ---- 2 · em quem ----
        c2, f = self._bloco(self.grade_cfg, "2 · EM QUEM", "Empresas")
        c2.grid(row=0, column=1, sticky="nsew", padx=6)
        self.var_fonte = tk.StringVar(value=self.cfg.get("fonte_empresas", "Códigos"))
        ctk.CTkSegmentedButton(f, values=["Códigos", "Seleção salva"], variable=self.var_fonte, height=30,
                               font=_f(12), selected_color=COR["azul"], selected_hover_color=COR["azul_hover"],
                               command=lambda v: self._mostrar_fonte()).pack(fill="x")
        self.box_fonte = ctk.CTkFrame(f, fg_color="transparent")
        self.box_fonte.pack(fill="x", pady=(8, 4))
        self.txt_emp = ctk.CTkTextbox(self.box_fonte, height=74, corner_radius=8, font=("Consolas", 13), border_width=1,
                                      border_color=COR["borda"], fg_color=COR["caixa"], text_color=COR["texto"])
        self.txt_emp.insert("1.0", self.cfg.get("ultimas_empresas", ""))
        self.txt_emp.bind("<KeyRelease>", lambda e: self._resumo_empresas())
        self.var_sel = tk.StringVar(value=self.cfg.get("ultima_selecao", ""))
        self.om_sel = ctk.CTkOptionMenu(self.box_fonte, variable=self.var_sel, values=["(nenhuma seleção salva)"],
                                        command=lambda v: self._resumo_empresas(), **menu)
        resumo = ctk.CTkFrame(f, fg_color=COR["caixa"], corner_radius=10)
        resumo.pack(fill="x", pady=(4, 0))
        self.lbl_emp_n = ctk.CTkLabel(resumo, text="", font=_f(13, "bold"), text_color=COR["texto"], anchor="w")
        self.lbl_emp_n.pack(fill="x", padx=12, pady=(8, 0))
        self.lbl_emp = ctk.CTkLabel(resumo, text="", font=_f(11), text_color=COR["suave"], anchor="w",
                                    justify="left", wraplength=230)
        self.lbl_emp.pack(fill="x", padx=12, pady=(0, 8))
        resumo.bind("<Configure>", lambda e: self.lbl_emp.configure(wraplength=max(160, e.width - 24)))

        # ---- 3 · quando e como ----
        c3, f = self._bloco(self.grade_cfg, "3 · QUANDO E COMO", "Competência e modo")
        c3.grid(row=0, column=2, sticky="nsew", padx=(6, 0))
        self.col3 = f
        entrada = dict(height=32, corner_radius=8, font=_f(12), fg_color=COR["caixa"], border_color=COR["borda"])
        self.fr_comp = ctk.CTkFrame(f, fg_color="transparent")
        self.fr_comp.pack(fill="x", pady=(0, 8))
        cab = ctk.CTkFrame(self.fr_comp, fg_color="transparent")
        cab.pack(fill="x")
        ctk.CTkLabel(cab, text="COMPETÊNCIA", font=_f(11, "bold"), text_color=COR["suave"]).pack(side="left")
        self.lbl_comp = ctk.CTkLabel(cab, text="", font=_f(11), text_color=COR["suave"])
        self.lbl_comp.pack(side="left", padx=6)
        lin = ctk.CTkFrame(self.fr_comp, fg_color="transparent")
        lin.pack(fill="x", pady=(2, 0))
        ini, fim = self._competencia_padrao()
        self.var_comp_ini = tk.StringVar(value=self.cfg.get("comp_ini") or ini)
        self.var_comp_fim = tk.StringVar(value=self.cfg.get("comp_fim") or fim)
        self.ent_comp = []
        for k, var in enumerate((self.var_comp_ini, self.var_comp_fim)):
            if k:
                ctk.CTkLabel(lin, text="até", font=_f(12), text_color=COR["suave"]).pack(side="left", padx=6)
            en = ctk.CTkEntry(lin, textvariable=var, width=84, placeholder_text="MM/AAAA", **entrada)
            en.pack(side="left")
            self.ent_comp.append(en)
            var.trace_add("write", lambda *a: self._atualizar_iniciar())

        self.fr_periodo = ctk.CTkFrame(f, fg_color="transparent")
        self._rotulo(self.fr_periodo, "PERÍODO DA BAIXA (dd/mm/aaaa)")
        lin = ctk.CTkFrame(self.fr_periodo, fg_color="transparent")
        lin.pack(fill="x", pady=(2, 0))
        hoje = dt.date.today()
        ini_padrao = (hoje.replace(day=1) - dt.timedelta(days=1)).replace(day=1)
        fim_padrao = hoje.replace(day=1) - dt.timedelta(days=1)
        self.var_per_ini = tk.StringVar(value=self.cfg.get("periodo_ini") or ini_padrao.strftime("%d/%m/%Y"))
        self.var_per_fim = tk.StringVar(value=self.cfg.get("periodo_fim") or fim_padrao.strftime("%d/%m/%Y"))
        for k, var in enumerate((self.var_per_ini, self.var_per_fim)):
            if k:
                ctk.CTkLabel(lin, text="até", font=_f(12), text_color=COR["suave"]).pack(side="left", padx=6)
            ctk.CTkEntry(lin, textvariable=var, width=96, **entrada).pack(side="left")

        self.fr_pasta = ctk.CTkFrame(f, fg_color="transparent")
        self._rotulo(self.fr_pasta, "PASTA DOS XML")
        lin = ctk.CTkFrame(self.fr_pasta, fg_color="transparent")
        lin.pack(fill="x", pady=(2, 0))
        self.var_pasta_xml = tk.StringVar(value=self.cfg.get("pasta_xml") or self._pasta_xml_padrao())
        ctk.CTkEntry(lin, textvariable=self.var_pasta_xml, **entrada).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(lin, text="…", width=34, height=32, corner_radius=8, fg_color=COR["borda"],
                      hover_color=COR["trilho"], text_color=COR["texto"], command=self._escolher_pasta_xml).pack(side="left")

        self.fr_modo = ctk.CTkFrame(f, fg_color="transparent")
        self.fr_modo.pack(fill="x", pady=(4, 0))
        self._rotulo(self.fr_modo, "MODO")
        bts = ctk.CTkFrame(self.fr_modo, fg_color="transparent")
        bts.pack(fill="x", pady=(4, 0))
        bts.columnconfigure((0, 1), weight=1, uniform="modo")
        self.var_simular = tk.BooleanVar(value=True)
        self.var_simular.trace_add("write", lambda *a: self._modo_mudou())
        self.bt_sim = ctk.CTkButton(bts, text="Simulação", height=46, corner_radius=10,
                                    font=_f(13, "bold"), border_width=2, command=lambda: self.var_simular.set(True))
        self.bt_sim.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.bt_real = ctk.CTkButton(bts, text="Geração real", height=46, corner_radius=10,
                                     font=_f(13, "bold"), border_width=2, command=lambda: self.var_simular.set(False))
        self.bt_real.grid(row=0, column=1, sticky="ew", padx=(4, 0))
        self.lbl_modo = ctk.CTkLabel(self.fr_modo, text="", font=_f(11), text_color=COR["suave"], anchor="w",
                                     justify="left", wraplength=240)
        self.lbl_modo.pack(fill="x", pady=(4, 0))
        self.lbl_estimativa = ctk.CTkLabel(f, text="", font=_f(11), text_color=COR["suave"], anchor="w",
                                           justify="left", wraplength=240)
        self.lbl_estimativa.pack(side="bottom", fill="x")
        f.bind("<Configure>", lambda e: self.lbl_estimativa.configure(wraplength=max(160, e.width - 6)))

        self.bt_iniciar = ctk.CTkButton(raiz, text="▶  Iniciar", height=58, corner_radius=12, font=_f(13, "bold"),
                                        fg_color=COR["azul"], hover_color=COR["azul_hover"], command=self.iniciar)
        self.bt_iniciar.pack(fill="x")

    # ---- textos e estados da montagem ----
    def _descricao(self):
        r = self._rotina()
        if r and r.id == "sequencia" and hasattr(self, "var_passos"):
            r.definir_passos([p for p, v in self.var_passos.items() if v.get()])
        self.lbl_desc.configure(text=(r.descricao if r else "")[:330])
        if r and r.id == "sequencia":
            self.fr_passos.pack(fill="x")
        else:
            self.fr_passos.pack_forget()
        usa = bool(r and r.usa_competencia)
        for en in self.ent_comp:
            en.configure(state="normal" if usa else "disabled")
        self.lbl_comp.configure(text="" if usa else "(não usada)")
        if r and getattr(r, "usa_periodo", False):
            self.fr_periodo.pack(fill="x", pady=(0, 8), before=self.fr_modo)
        else:
            self.fr_periodo.pack_forget()
        if r and r.usa_pasta_xml:
            self.fr_pasta.pack(fill="x", pady=(0, 8), before=self.fr_modo)
        else:
            self.fr_pasta.pack_forget()
        self._atualizar_iniciar()

    def _modo_mudou(self):
        if not hasattr(self, "bt_sim"):
            return
        sim = self.var_simular.get()
        self.bt_sim.configure(fg_color=COR["azul_fundo"] if sim else COR["caixa"],
                              border_color=COR["azul"] if sim else COR["borda"],
                              text_color=COR["azul"] if sim else COR["suave"], hover_color=COR["azul_fundo"])
        self.bt_real.configure(fg_color=COR["real_fundo"] if not sim else COR["caixa"],
                               border_color=COR["real"] if not sim else COR["borda"],
                               text_color=COR["real"] if not sim else COR["suave"], hover_color=COR["real_fundo"])
        self.lbl_modo.configure(text="Confere tudo e cancela antes de gravar." if sim
                                else "Grava de verdade no Domínio (pede confirmação).",
                                text_color=COR["suave"] if sim else COR["real"])
        self._atualizar_iniciar()

    def _atualizar_iniciar(self):
        if not hasattr(self, "bt_iniciar") or not hasattr(self, "bt_sim"):
            return
        try:
            r = self._rotina()
            n = len(self._empresas_escolhidas())
        except (tk.TclError, AttributeError):
            return
        sim = self.var_simular.get()
        partes = []
        if r:
            if r.id == "sequencia":
                etapas = " → ".join(ROTULO_CURTO.get(p, p) for p in r.passos)
                partes.append(etapas if len(etapas) <= 70 else f"Sequência de {len(r.passos)} etapas")
            else:
                partes.append(r.nome)
        partes.append(f"{n} empresa{'s' if n != 1 else ''}")
        if r and r.usa_competencia:
            a, b = self.var_comp_ini.get().strip(), self.var_comp_fim.get().strip()
            partes.append(a if a == b else f"{a} a {b}")
        self.bt_iniciar.configure(text=("▶  Iniciar simulação" if sim else "▶  Iniciar GERAÇÃO REAL") + "\n"
                                  + "  ·  ".join(partes),
                                  fg_color=COR["azul"] if sim else COR["real"],
                                  hover_color=COR["azul_hover"] if sim else COR["real_hover"])
        # estimativa pelo tempo médio por empresa das últimas rodadas reais desta rotina
        txt = ""
        if r and n:
            try:
                med = estatisticas.tempo_medio(r.nome)
            except Exception:       # noqa: BLE001
                med = None
            txt = (f"Tempo estimado: ~{duracao(med * n)} (média de {duracao(med)} por empresa nas últimas rodadas)"
                   if med else "Tempo estimado: aparece depois da primeira rodada real desta rotina.")
        self.lbl_estimativa.configure(text=txt)

    def _carregar_pesadas(self):
        try:
            self._pesadas = pesadas.codigos()
        except Exception:       # noqa: BLE001
            self._pesadas = set()
        self.fila.put(("chamar", self._resumo_empresas))

    def _detalhe_empresas(self, esc):
        """Linha extra do bloco 'Em quem': empresas pesadas e códigos fora do cadastro."""
        extras = []
        pes = [c for c, _ in esc if c in (getattr(self, "_pesadas", None) or set())]
        if pes:
            extras.append(f"{len(pes)} marcada(s) como pesada(s) — baixa por trimestres")
        return extras

    # ---- atalhos: rodar de novo a última e favoritas ----
    def _config_atual(self):
        r = self._rotina()
        return {"rotina": r.id if r else "", "fonte": self.var_fonte.get(),
                "codigos": " ".join(c for c, _ in self._empresas_escolhidas()) if self.var_fonte.get() == "Códigos" else "",
                "selecao": self.var_sel.get(), "comp_ini": self.var_comp_ini.get().strip(),
                "comp_fim": self.var_comp_fim.get().strip(), "periodo_ini": self.var_per_ini.get().strip(),
                "periodo_fim": self.var_per_fim.get().strip(), "pasta_xml": self.var_pasta_xml.get().strip(),
                "passos": [p for p, v in self.var_passos.items() if v.get()], "simular": bool(self.var_simular.get())}

    def _aplicar_config(self, c):
        from . import conta
        rot = next((r for r in self.rotinas if r.id == c.get("rotina")), None)
        if rot is None:
            messagebox.showwarning("Orbi", "Essa rotina não está liberada para o seu usuário (ou não existe mais).")
            return False
        self._ver_exec("config")
        self.var_dep.set(conta.DEPARTAMENTOS.get(rot.departamento, self.var_dep.get()))
        if c.get("passos"):
            for pid, v in self.var_passos.items():
                v.set(pid in c["passos"])
            self.cfg["sequencia_passos"] = list(c["passos"])
        self._filtrar_rotinas(manter=rot.nome)
        self.var_fonte.set(c.get("fonte") or "Códigos")
        if self.var_fonte.get() == "Códigos":
            self.txt_emp.delete("1.0", "end")
            self.txt_emp.insert("1.0", c.get("codigos", ""))
        elif c.get("selecao"):
            self.var_sel.set(c["selecao"])
        for chave, var in (("comp_ini", self.var_comp_ini), ("comp_fim", self.var_comp_fim),
                           ("periodo_ini", self.var_per_ini), ("periodo_fim", self.var_per_fim),
                           ("pasta_xml", self.var_pasta_xml)):
            if c.get(chave):
                var.set(c[chave])
        self.var_simular.set(bool(c.get("simular", True)))
        self._mostrar_fonte()
        self._descricao()
        return True

    def _desenhar_atalhos(self):
        fr = self.fr_atalhos
        for w in fr.winfo_children():
            w.destroy()
        chip = dict(height=30, corner_radius=15, font=_f(12), fg_color=COR["cartao"], border_width=1,
                    border_color=COR["borda"], text_color=COR["texto"], hover_color=COR["trilho"])
        if self.cfg.get("ultima_execucao"):
            ctk.CTkButton(fr, text="↻  Rodar de novo a última", command=self._rodar_ultima, **chip
                          ).pack(side="left", padx=(0, 6))
        for fav in (self.cfg.get("favoritas") or [])[:4]:
            b = ctk.CTkButton(fr, text=f"★  {fav.get('nome', '')[:26]}", command=lambda x=fav: self._usar_favorita(x),
                              **chip)
            b.pack(side="left", padx=(0, 6))
            b.bind("<Button-3>", lambda e, x=fav: self._apagar_favorita(x))
        ctk.CTkButton(fr, text="☆  Salvar como favorita", command=self._salvar_favorita,
                      **{**chip, "text_color": COR["suave"]}).pack(side="left")

    def _rodar_ultima(self):
        c = self.cfg.get("ultima_execucao")
        if c and not self.rodando and self._aplicar_config(c):
            self.iniciar()

    def _usar_favorita(self, fav):
        if self.rodando:
            return
        if self._aplicar_config(fav):
            self.lbl_status.configure(text=f"Favorita \"{fav.get('nome')}\" carregada — confira e clique em Iniciar.")

    def _salvar_favorita(self):
        d = ctk.CTkInputDialog(text="Nome da favorita (ex.: Fechamento do mês · Simples):", title="Orbi")
        nome = (d.get_input() or "").strip()
        if not nome:
            return
        fav = {**self._config_atual(), "nome": nome[:40]}
        favs = [f for f in (self.cfg.get("favoritas") or []) if f.get("nome") != fav["nome"]]
        self.cfg["favoritas"] = ([fav] + favs)[:8]
        cfgmod.salvar(self.cfg)
        self._desenhar_atalhos()
        self.lbl_status.configure(text=f"Favorita \"{fav['nome']}\" salva. Clique com o botão direito nela para apagar.")

    def _apagar_favorita(self, fav):
        if not messagebox.askyesno("Orbi", f"Apagar a favorita \"{fav.get('nome')}\"?"):
            return
        self.cfg["favoritas"] = [f for f in (self.cfg.get("favoritas") or []) if f.get("nome") != fav.get("nome")]
        cfgmod.salvar(self.cfg)
        self._desenhar_atalhos()

    def _guardar_ultima(self):
        try:
            self.cfg["ultima_execucao"] = self._config_atual()
            self._desenhar_atalhos()
        except (tk.TclError, AttributeError):
            pass

    # ---- continuar de onde parou ----
    def _mostrar_retomar(self):
        fr = getattr(self, "fr_retomar", None)
        if fr is None or not fr.winfo_exists():
            return
        e = retomar.carregar()
        if not e or self.rodando:
            fr.pack_forget()
            return
        prim = e["pendentes"][0]
        self.lbl_retomar.configure(text=(
            f"A rodada \"{e.get('nome_rotina', e['rotina'])}\" de {e.get('quando', '')} parou na empresa {prim} "
            f"— faltam {len(e['pendentes'])} de {e.get('total', '?')}"
            + (" (simulação)" if e.get("simular") else "") + "."))
        fr.pack(fill="x", pady=(10, 0), before=self.grade_cfg)

    # =========================================================================================
    # 2. rodando
    # =========================================================================================
    def _montar_rodando(self, raiz):
        cab = self._cartao(raiz)
        cab.pack(fill="x")
        dentro = ctk.CTkFrame(cab, fg_color="transparent")
        dentro.pack(fill="x", padx=16, pady=12)
        self.anel = Anel(dentro, tamanho=76, espessura=8)
        self.anel.c.pack(side="left")
        self.anel.definir(0, "0%", "")
        txt = ctk.CTkFrame(dentro, fg_color="transparent")
        txt.pack(side="left", fill="x", expand=True, padx=14)
        self.lbl_run_tit = ctk.CTkLabel(txt, text="", font=_f(17, "bold"), text_color=COR["texto"], anchor="w",
                                        justify="left", wraplength=560)
        self.lbl_run_tit.pack(fill="x")
        self.lbl_run_sub = ctk.CTkLabel(txt, text="", font=_f(12), text_color=COR["suave"], anchor="w")
        self.lbl_run_sub.pack(fill="x")
        self.bt_parar = ctk.CTkButton(dentro, text="Parar", width=96, height=40, corner_radius=10, font=_f(13, "bold"),
                                      fg_color="transparent", border_width=1, border_color=COR["erro"],
                                      text_color=COR["erro_texto"], hover_color=COR["erro_fundo"],
                                      command=self.parar.set, state="disabled")
        self.bt_parar.pack(side="right")
        self.cont_exec = {}
        conts = ctk.CTkFrame(dentro, fg_color="transparent")
        conts.pack(side="right", padx=14)
        for st, ic in (("sucesso", "✓"), ("advertencia", "!"), ("erro", "✕")):
            ctk.CTkLabel(conts, text=ic, font=_f(13, "bold"), text_color=COR[st + "_texto"]).pack(side="left", padx=(8, 2))
            n = ctk.CTkLabel(conts, text="0", font=_f(15, "bold"), text_color=COR[st + "_texto"])
            n.pack(side="left")
            self.cont_exec[st] = n

        baixo = ctk.CTkFrame(raiz, fg_color="transparent")
        baixo.pack(fill="both", expand=True, pady=(12, 0))
        self.card_agora = self._cartao(baixo, width=300)
        self.card_agora.pack(side="right", fill="y")
        self.card_agora.pack_propagate(False)
        esq = self._cartao(baixo)
        esq.pack(side="left", fill="both", expand=True, padx=(0, 12))

        topo = ctk.CTkFrame(esq, fg_color="transparent")
        topo.pack(fill="x", padx=16, pady=(12, 4))
        ctk.CTkLabel(topo, text="Linha do tempo", font=_f(15, "bold"), text_color=COR["texto"]).pack(side="left")
        self.var_vista = tk.StringVar(value="Linha do tempo")
        ctk.CTkSegmentedButton(topo, values=["Linha do tempo", "Registro"], variable=self.var_vista, height=28,
                               font=_f(11), selected_color=COR["azul"], selected_hover_color=COR["azul_hover"],
                               command=lambda v: self._trocar_vista()).pack(side="right")
        self.box_vista = ctk.CTkFrame(esq, fg_color="transparent")
        self.box_vista.pack(fill="both", expand=True, padx=12)
        self.lt = LinhaDoTempo(self.box_vista, ao_passar=lambda t: self.lbl_lt_dica.configure(text=t))
        self.txt_log = ctk.CTkTextbox(self.box_vista, corner_radius=10, font=("Consolas", 11), border_width=1,
                                      border_color=COR["borda"], state="disabled", fg_color=COR["caixa"],
                                      text_color=COR["texto"])
        self.lt.c.pack(fill="both", expand=True)
        self.lbl_lt_dica = ctk.CTkLabel(esq, text="", font=_f(11), text_color=COR["suave"], anchor="w")
        self.lbl_lt_dica.pack(fill="x", padx=16, pady=(2, 8))

        # cartão da direita: agora + último problema
        a = ctk.CTkFrame(self.card_agora, fg_color="transparent")
        a.pack(fill="both", expand=True, padx=16, pady=14)
        ctk.CTkLabel(a, text="AGORA", font=_f(11, "bold"), text_color=COR["azul"], anchor="w").pack(fill="x")
        self.lbl_agora_emp = ctk.CTkLabel(a, text="—", font=_f(14, "bold"), text_color=COR["texto"], anchor="w",
                                          justify="left", wraplength=262)
        self.lbl_agora_emp.pack(fill="x")
        self.lbl_agora_etapa = ctk.CTkLabel(a, text="", font=_f(11), text_color=COR["suave"], anchor="w",
                                            justify="left", wraplength=262)
        self.lbl_agora_etapa.pack(fill="x", pady=(2, 10))
        self.fr_problema = ctk.CTkFrame(a, fg_color=COR["erro_fundo"], corner_radius=12)
        self.lbl_prob_tit = ctk.CTkLabel(self.fr_problema, text="", font=_f(13, "bold"), text_color=COR["erro_texto"],
                                         anchor="w", justify="left", wraplength=240)
        self.lbl_prob_tit.pack(fill="x", padx=12, pady=(10, 2))
        self.lbl_prob_txt = ctk.CTkLabel(self.fr_problema, text="", font=_f(11), text_color=COR["texto"], anchor="w",
                                         justify="left", wraplength=240)
        self.lbl_prob_txt.pack(fill="x", padx=12)
        self.lbl_prob_foto = ctk.CTkLabel(self.fr_problema, text="", cursor="hand2")
        self.lbl_prob_foto.pack(fill="x", padx=12, pady=6)
        self.lbl_prob_foto.bind("<Button-1>", lambda e: self._abrir_foto(getattr(self, "_prob_foto", None)))
        self.lbl_prob_nota = ctk.CTkLabel(self.fr_problema, text="", font=_f(11), text_color=COR["suave"], anchor="w",
                                          justify="left", wraplength=240)
        self.lbl_prob_nota.pack(fill="x", padx=12, pady=(0, 10))
        ctk.CTkLabel(a, text="Durante a rodada esta janela fica minimizada: o Orbi precisa ver o Domínio. "
                     "Emergência: mouse no canto superior esquerdo da tela.", font=_f(10),
                     text_color=COR["suave"], justify="left", wraplength=262, anchor="w").pack(side="bottom", fill="x")

    def _trocar_vista(self):
        if self.var_vista.get() == "Registro":
            self.lt.c.pack_forget()
            self.txt_log.pack(fill="both", expand=True, pady=(0, 8))
        else:
            self.txt_log.pack_forget()
            self.lt.c.pack(fill="both", expand=True)

    def _comecar(self, rot, empresas, simular):
        from .rotinas.sequencia import ROTULOS
        self.parar.clear()
        self.rodando = True
        self.total_exec = len(empresas)
        self.feitos_exec = 0
        self.num_exec = {s: 0 for s in estatisticas.STATUS}
        self.exec_res, self.exec_pulos = [], {}
        self.exec_empresas = list(empresas)
        self.exec_simular = bool(simular)
        self.ultima_rodada = {"rot": rot, "simular": bool(simular)}
        self._t_inicio = time.time()
        self._dt_inicio = dt.datetime.now()
        self._cmd_vistos = getattr(self, "_cmd_vistos", set())
        self._comps_exec = historico_mes.competencias(rot.competencia, getattr(rot, "periodo", None))
        if rot.id == "sequencia":
            self.exec_cols = [(p, ROTULOS.get(p, p)) for p in rot.passos]
            rot.ao_etapa = lambda c, e, s, t: self.fila.put(("etapa", (c, e, s, t)))
        else:
            self.exec_cols = [(rot.id, ROTULO_CURTO.get(rot.id, rot.nome))]
        for st, lbl in self.cont_exec.items():
            lbl.configure(text="0")
        self.anel.definir(0, "0%", "")
        ag = getattr(self, "agendamento_atual", None)
        self.lbl_run_tit.configure(text=("Agenda · " + ag.get("nome", "") + " · " if ag else "")
                                   + (" → ".join(r for _, r in self.exec_cols) if rot.id == "sequencia" else rot.nome)
                                   + ("  ·  SIMULAÇÃO" if simular else ""))
        self._eta_texto()
        self.lt.comecar(self.exec_cols, empresas, getattr(self, "nomes_exec", {}))
        self.lbl_agora_emp.configure(text="Começando…")
        self.lbl_agora_etapa.configure(text="")
        self.fr_problema.pack_forget()
        self.var_vista.set("Linha do tempo")
        self._trocar_vista()
        self._ver_exec("rodando")
        self.bt_iniciar.configure(state="disabled")
        self.bt_parar.configure(state="normal")
        try:
            self.borda.mostrar(self.parar.set)
            self.borda.progresso(0, len(empresas), f"{rot.nome} · começando…")
        except Exception as e:
            self.log(f"(borda azul indisponível: {e})")
        self._ultimo_log = self._ultimo_drenar = time.time()
        self.root.after(1000, self._tique)
        self.root.after(5000, self._vigiar_comando)
        threading.Thread(target=self._vigia, daemon=True).start()
        self._em_thread(lambda: self._executar_seguro(rot, empresas, simular))

    def _tique(self):
        """Relógio da rodada: atualiza o tempo da etapa em andamento e a previsão."""
        if not self.rodando:
            return
        try:
            if self.modo_exec == "rodando" and self.var_vista.get() == "Linha do tempo":
                self.lt.desenhar()
            self._eta_texto()
        except tk.TclError:
            return
        self.root.after(1000, self._tique)

    def _eta_texto(self):
        n, feitos = max(1, self.total_exec), len(getattr(self, "exec_res", []))
        corrido = time.time() - getattr(self, "_t_inicio", time.time())
        txt = f"{feitos} de {self.total_exec} empresas · começou às {self._dt_inicio:%H:%M} · {duracao(corrido)} até agora"
        if feitos and feitos < n:
            fim = dt.datetime.now() + dt.timedelta(seconds=corrido / feitos * (n - feitos))
            txt += f" · termina por volta das {fim:%H:%M}"
        elif not feitos:
            txt += " · calculando a previsão…"
        self.lbl_run_sub.configure(text=txt)

    def _vigiar_comando(self):
        """Parar à distância (botão Parar do painel Computadores ou da Visão do mês em outro computador)."""
        if not self.rodando:
            return
        desde, vistos = self._dt_inicio, set(self._cmd_vistos)

        def trabalho():
            try:
                cmd = comandos.pendente(desde, vistos)
            except Exception:       # noqa: BLE001
                cmd = None
            if cmd:
                self.fila.put(("parar_remoto", cmd))
        self._em_thread(trabalho)
        self.root.after(5000, self._vigiar_comando)

    def _parar_remoto(self, cmd):
        if cmd.get("id") in self._cmd_vistos:
            return
        self._cmd_vistos.add(cmd.get("id"))
        if self.rodando and not self.parar.is_set():
            self.log(f"Parado à distância por {cmd.get('por') or 'outro computador'} (painel Computadores).")
            self.parar.set()

    def _progresso(self, i, n, codigo):
        self.anel.definir((i - 1) / n, f"{round(100 * (i - 1) / n)}%", "")
        try:
            self.borda.progresso(i - 1, n, f"Empresa {codigo} · {i} de {n}")
        except Exception:
            pass
        nome = (getattr(self, "nomes_exec", {}) or {}).get(codigo, "")
        self.lbl_agora_emp.configure(text=f"Empresa {codigo}" + (f" · {nome[:40]}" if nome else "") + f"  ({i} de {n})")
        self.lbl_status.configure(text=f"Empresa {codigo} ({i}/{n})")

    def _contar_resultado(self, dados):
        codigo, status = dados
        self.feitos_exec += 1
        antes = self.num_exec[status]
        self.num_exec[status] += 1
        contar(self.cont_exec[status], antes, self.num_exec[status], passos=12)
        n = max(1, self.total_exec)
        self.anel.definir(self.feitos_exec / n, f"{round(100 * self.feitos_exec / n)}%", "")
        try:
            self.borda.progresso(self.feitos_exec, n, f"Empresa {codigo}: {status}")
        except Exception:
            pass

    def _etapa_evento(self, cod, etapa, estado, texto):
        self.lt.etapa(cod, etapa, estado, texto)
        if estado == "rodando":
            rot = dict(self.exec_cols).get(etapa, etapa)
            self.lbl_agora_etapa.configure(text=f"{rot}…")
        else:
            col = historico_mes.coluna_de(etapa)
            nome = (getattr(self, "nomes_exec", {}) or {}).get(cod, "")
            try:
                historico_mes.registrar(cod, nome, col, estado, texto, self._comps_exec, self.exec_simular)
            except Exception:       # noqa: BLE001
                pass

    def _empresa_fim(self, d):
        """Uma empresa terminou (bem, com aviso ou com erro e pulada)."""
        cod, status = d["cod"], d["status"]
        d["nome"] = (getattr(self, "nomes_exec", {}) or {}).get(cod, "")
        self.exec_res.append(d)
        if self.ultima_rodada["rot"].id != "sequencia":       # na sequência, cada etapa já foi anotada
            try:
                col = self.exec_cols[0][0]
                historico_mes.registrar(cod, d["nome"], historico_mes.coluna_de(col), status, d.get("texto", ""),
                                        self._comps_exec, self.exec_simular)
            except Exception:       # noqa: BLE001
                pass
        self.lt.empresa_fim(cod, status, _curto(d.get("texto", "")))
        if status == "erro":
            self._mostrar_problema(d)
        self._eta_texto()

    def _desfazer_empresa(self, cod):
        """2ª tentativa: tira o resultado anterior da empresa dos contadores, da lista e da linha do tempo."""
        antes = next((r for r in getattr(self, "exec_res", []) if r["cod"] == cod), None)
        if not antes:
            return
        self.exec_res.remove(antes)
        st = antes["status"]
        if self.num_exec.get(st):
            self.num_exec[st] -= 1
            self.cont_exec[st].configure(text=str(self.num_exec[st]))
        self.feitos_exec = max(0, self.feitos_exec - 1)
        for c, _ in self.exec_cols:
            self.lt.cel[(cod, c)] = {"estado": "aguardando"}
        self.lt.desenhar()

    def _mostrar_problema(self, d):
        erros = [r for r in self.exec_res if r["status"] == "erro"]
        nome = f" · {d['nome'][:30]}" if d.get("nome") else ""
        self.lbl_prob_tit.configure(text=f"✕  Empresa {d['cod']}{nome} — pulada")
        self.lbl_prob_txt.configure(text=_explicar(d.get("texto", "")))
        self._prob_foto = d.get("foto")
        img = None
        try:
            if self._prob_foto and Path(self._prob_foto).exists():
                im = Image.open(self._prob_foto)
                im.thumbnail((480, 270))
                w = 240
                img = ctk.CTkImage(im, size=(w, int(w * im.height / max(1, im.width))))
        except Exception:       # noqa: BLE001
            img = None
        try:
            if img:
                self._prob_imgs = (getattr(self, "_prob_imgs", ()) + (img,))[-3:]   # mantém viva a imagem em uso
                self.lbl_prob_foto.configure(image=img, text="")
                self.lbl_prob_foto.pack(fill="x", padx=12, pady=6, before=self.lbl_prob_nota)
            else:
                self.lbl_prob_foto.pack_forget()
        except tk.TclError:
            self.lbl_prob_foto.pack_forget()
        outros = len(erros) - 1
        self.lbl_prob_nota.configure(text="Já segui para a próxima empresa; ela fica na lista do fim para rodar de "
                                          "novo." + (" Clique na foto para ampliar." if img else "")
                                          + (f"\n+{outros} outro(s) problema(s) nesta rodada." if outros > 0 else ""))
        self.fr_problema.pack(fill="x")

    def _abrir_foto(self, caminho):
        if caminho and Path(caminho).exists():
            try:
                os.startfile(str(caminho))
            except Exception as e:      # noqa: BLE001
                messagebox.showwarning("Orbi", f"Não consegui abrir a foto: {e}")

    # =========================================================================================
    # 3. fim da rodada
    # =========================================================================================
    def _fim(self):
        self.rodando = False
        try:
            self.borda.esconder()
        except Exception:
            pass
        try:
            self.bt_iniciar.configure(state="normal")
            self.bt_parar.configure(state="disabled")
            self.lbl_status.configure(text="Concluído.")
        except tk.TclError:
            pass
        ag, self.agendamento_atual = self.agendamento_atual, None
        if ag:
            c = getattr(self, "num_exec", {})
            nao = self.total_exec - getattr(self, "feitos_exec", 0)
            resumo = (f"{c.get('sucesso', 0)} ok, {c.get('advertencia', 0)} com advertência, {c.get('erro', 0)} com erro"
                      + (f", {nao} não processada(s)" if nao else "") + (" (simulação)" if ag.get("simular") else ""))
            self._resultado_agenda(ag, resumo, c)
        try:
            if hasattr(self, "fr_fim") and self.fr_fim.winfo_exists() and hasattr(self, "exec_res"):
                self._montar_fim(ag)
        except Exception:       # noqa: BLE001
            import sys
            self._erro_interface(*sys.exc_info())
        if not self.oculto:
            self.root.deiconify()
            self.root.lift()
            self._aparecer()

    def _grupos_fim(self):
        feitos = {r["cod"] for r in self.exec_res}
        precisam = [r for r in self.exec_res if r["status"] == "erro"]
        precisam += [{"cod": c, "status": "erro", "texto": "Não chegou a rodar (a rodada foi interrompida antes).",
                      "nome": (getattr(self, "nomes_exec", {}) or {}).get(c, ""), "nao_rodou": True}
                     for c in self.exec_empresas if c not in feitos and c not in self.exec_pulos]
        adv = [r for r in self.exec_res if r["status"] == "advertencia"]
        ok = [r for r in self.exec_res if r["status"] == "sucesso"]
        ok += [{"cod": c, "status": "nada", "texto": f"Nada a fazer: {m}",
                "nome": (getattr(self, "nomes_exec", {}) or {}).get(c, "")} for c, m in self.exec_pulos.items()]
        return precisam, adv, ok

    def _montar_fim(self, ag=None):
        raiz = self.fr_fim
        for w in raiz.winfo_children():
            w.destroy()
        precisam, adv, ok = self._grupos_fim()
        corrido = time.time() - self._t_inicio
        topo = ctk.CTkFrame(raiz, fg_color="transparent")
        topo.pack(fill="x")
        tit = ctk.CTkFrame(topo, fg_color="transparent")
        tit.pack(side="left", fill="x", expand=True)
        interrompida = self.parar.is_set() or any(r.get("nao_rodou") for r in precisam)
        ctk.CTkLabel(tit, text=f"Rodada {'interrompida' if interrompida else 'terminada'} · "
                     f"{len(self.exec_empresas)} empresa(s) em {duracao(corrido)}",
                     font=_f(22, "bold"), text_color=COR["texto"], anchor="w").pack(fill="x")
        ctk.CTkLabel(tit, text=self.lbl_run_tit.cget("text") + ("" if self.exec_simular else "  ·  geração real"),
                     font=_f(12), text_color=COR["suave"], anchor="w").pack(fill="x")
        placar = ctk.CTkFrame(raiz, fg_color="transparent")
        placar.pack(fill="x", pady=(12, 10))
        placar.columnconfigure((0, 1, 2), weight=1, uniform="placar")
        for k, (n, rot_txt, chave) in enumerate(((len(ok), "Feitas", "sucesso"), (len(adv), "Com advertência", "advertencia"),
                                                 (len(precisam), "Precisam de você", "erro"))):
            destaque = chave == "erro" and n
            c = ctk.CTkFrame(placar, fg_color=COR["cartao"], corner_radius=14, border_width=2 if destaque else 1,
                             border_color=COR["erro"] if destaque else COR["borda"])
            c.grid(row=0, column=k, sticky="nsew", padx=(0 if k == 0 else 6, 0 if k == 2 else 6))
            lbl = ctk.CTkLabel(c, text="0", font=_f(26, "bold"), text_color=COR[chave + "_texto"], anchor="w")
            lbl.pack(fill="x", padx=16, pady=(10, 0))
            contar(lbl, 0, n)
            ctk.CTkLabel(c, text=rot_txt, font=_f(12), text_color=COR["suave"], anchor="w").pack(fill="x", padx=16,
                                                                                                pady=(0, 10))

        lista = self._cartao(raiz)
        lista.pack(fill="both", expand=True)
        abas = {f"Precisam de você ({len(precisam)})": precisam, f"Advertência ({len(adv)})": adv,
                f"Feitas ({len(ok)})": ok}
        nomes = list(abas)
        inicial = nomes[0] if precisam else (nomes[1] if adv else nomes[2])
        self.var_aba_fim = tk.StringVar(value=inicial)
        cab = ctk.CTkFrame(lista, fg_color="transparent")
        cab.pack(fill="x", padx=16, pady=(12, 6))
        ctk.CTkSegmentedButton(cab, values=nomes, variable=self.var_aba_fim, height=30, font=_f(12),
                               selected_color=COR["azul"], selected_hover_color=COR["azul_hover"],
                               command=lambda v: self._listar_fim(abas[v])).pack(side="left")
        sec = dict(height=32, corner_radius=8, font=_f(12), fg_color="transparent", border_width=1,
                   border_color=COR["borda"], text_color=COR["texto"], hover_color=COR["trilho"])
        if precisam:
            ctk.CTkButton(cab, text=f"↻  Rodar só as {len(precisam)} pendente(s)", height=32, corner_radius=8,
                          font=_f(12, "bold"), fg_color=COR["azul"], hover_color=COR["azul_hover"],
                          command=lambda: self._rerodar([r["cod"] for r in precisam])).pack(side="right")
        if getattr(self, "_ultimo_relatorio", None):
            ctk.CTkButton(cab, text="Abrir relatório", width=110, command=lambda: self._abrir_foto(self._ultimo_relatorio),
                          **sec).pack(side="right", padx=6)
        ctk.CTkButton(cab, text="Nova rodada", width=100, command=lambda: self._ver_exec("config"), **sec
                      ).pack(side="right")
        self.box_fim = ctk.CTkScrollableFrame(lista, fg_color="transparent")
        self.box_fim.pack(fill="both", expand=True, padx=8)
        rodape = []
        if self.cfg.get("resumo_email", True) and not self.exec_simular:
            rodape.append(f"✉  O resumo do dia vai para o seu e-mail às {self.cfg.get('resumo_email_hora', '17:45')}.")
        pes = [r["cod"] for r in self.exec_res if "trimestre" in (r.get("texto") or "").lower()]
        if pes:
            rodape.append(f"{', '.join(pes[:5])} feita(s) por trimestres (empresa pesada).")
        if rodape:
            ctk.CTkLabel(lista, text="   ·   ".join(rodape), font=_f(11), text_color=COR["suave"], anchor="w"
                         ).pack(fill="x", padx=16, pady=(4, 10))
        self._listar_fim(abas[inicial])
        self._ver_exec("fim")

    def _listar_fim(self, itens):
        box = self.box_fim
        for w in box.winfo_children():
            w.destroy()
        if not itens:
            ctk.CTkLabel(box, text="Nada aqui.", font=_f(12), text_color=COR["suave"]
                         ).pack(pady=24)
            return
        icone = {"erro": ("✕", "erro"), "advertencia": ("!", "advertencia"), "sucesso": ("✓", "sucesso"),
                 "nada": ("–", "sucesso")}
        for r in itens[:300]:
            ic, chave = icone.get(r["status"], ("?", "erro"))
            l = ctk.CTkFrame(box, fg_color=COR["caixa"], corner_radius=10, border_width=1, border_color=COR["borda"])
            l.pack(fill="x", pady=3, padx=4)
            ctk.CTkLabel(l, text=ic, width=24, height=24, corner_radius=12, fg_color=COR[chave], text_color="#ffffff",
                         font=_f(12, "bold")).pack(side="left", padx=(10, 10), pady=10)
            txt = ctk.CTkFrame(l, fg_color="transparent")
            txt.pack(side="left", fill="x", expand=True, pady=6)
            nome = f" · {r['nome'][:40]}" if r.get("nome") else ""
            dur = f"  ·  {duracao(r['dur'])}" if r.get("dur") else ""
            ctk.CTkLabel(txt, text=f"Empresa {r['cod']}{nome}{dur}", font=_f(12, "bold"), text_color=COR["texto"],
                         anchor="w").pack(fill="x")
            explic = _explicar(r.get("texto", "")) if r["status"] == "erro" else _curto(r.get("texto", ""), 160)
            ctk.CTkLabel(txt, text=explic, font=_f(11), text_color=COR["suave"], anchor="w", justify="left",
                         wraplength=560).pack(fill="x")
            if r["status"] in ("erro", "advertencia"):
                ctk.CTkButton(l, text="Rodar de novo", width=110, height=32, corner_radius=8, font=_f(12, "bold"),
                              fg_color=COR["azul_fundo"], text_color=COR["azul"], hover_color=COR["trilho"],
                              command=lambda c=r["cod"]: self._rerodar([c])).pack(side="right", padx=(4, 10))
            if r.get("foto"):
                ctk.CTkButton(l, text="Ver foto", width=80, height=32, corner_radius=8, font=_f(12),
                              fg_color="transparent", border_width=1, border_color=COR["borda"],
                              text_color=COR["texto"], hover_color=COR["trilho"],
                              command=lambda f=r["foto"]: self._abrir_foto(f)).pack(side="right", padx=4)

    def _rerodar(self, cods):
        if self.rodando or not cods or not getattr(self, "ultima_rodada", None):
            return
        rot, simular = self.ultima_rodada["rot"], self.ultima_rodada["simular"]
        if not simular and not messagebox.askyesno(
                "Orbi — GERAÇÃO REAL", f"{rot.nome}\n\nRodar de novo, GERANDO DE VERDADE, em {len(cods)} empresa(s):\n"
                f"{' '.join(cods[:20])}{' …' if len(cods) > 20 else ''}?", icon="warning"):
            return
        self.agendamento_atual = None
        self.log(f"Rodando de novo {len(cods)} empresa(s): {' '.join(cods[:30])}")
        self._comecar(rot, list(cods), simular)

    # =========================================================================================
    # para a Visão do mês: deixar a rodada pronta (sem iniciar)
    # =========================================================================================
    def preparar_execucao(self, rotina_id, cods, comp):
        if self.rodando:
            messagebox.showinfo("Orbi", "Já existe uma rotina em execução neste computador.")
            return
        a, m = int(comp[:4]), int(comp[5:7])
        ini = dt.date(a, m, 1)
        fim = (dt.date(a + (m == 12), 1 if m == 12 else m + 1, 1) - dt.timedelta(days=1))
        c = {**self._config_atual(), "rotina": rotina_id, "fonte": "Códigos", "codigos": " ".join(cods),
             "comp_ini": f"{m:02d}/{a}", "comp_fim": f"{m:02d}/{a}", "periodo_ini": ini.strftime("%d/%m/%Y"),
             "periodo_fim": fim.strftime("%d/%m/%Y"), "simular": True}
        self.mostrar("executar")
        if self._aplicar_config(c):
            self.lbl_status.configure(text=f"Rodada montada com {len(cods)} empresa(s) — confira o modo e clique em "
                                           "Iniciar.")


def _curto(txt, n=60):
    txt = " ".join(str(txt or "").split())
    return txt if len(txt) <= n else txt[:n - 1] + "…"


def _explicar(txt):
    """Texto do erro em linguagem do dia a dia (o original vai junto, resumido)."""
    import unicodedata

    def sem_acento(x):
        return "".join(c for c in unicodedata.normalize("NFKD", x.lower()) if not unicodedata.combining(c))
    t = str(txt or "")
    b = sem_acento(t)
    dicas = [
        # Central de Soluções da Domínio
        ("captcha", "A Receita bloqueou o acesso robotizado ao PGDAS (08:00 às 18:00). Rode o DAS depois das 18h."),
        ("certificado digital", "Problema com o certificado digital do contador no Domínio."),
        ("carregando p", "O PGDAS ficou carregando: costuma ser uma mensagem escondida da Receita (dados da empresa "
                         "ou procuração). Tente de novo mais tarde e confira a procuração."),
        ("volume", "O Domínio não aguentou o volume do período; o Orbi tenta mês a mês."),
        ("período fechado", "O período está fechado ou fora do Período de Trabalho da empresa no Domínio."),
        ("não foram regerados", "Alguns lançamentos não foram regerados: confira o relatório do Domínio (coluna "
                                "Motivo)."),
        ("fora do periodo de trabalho", "Lançamento fora do Período de Trabalho da empresa (Controle > Período de "
                                        "Trabalho no Domínio)."),
        ("conta debito igual", "Conta débito igual à conta crédito no cadastro do acumulador/fornecedor."),
        ("nao possui parametros", "A empresa não tem os parâmetros da Contabilidade configurados no Domínio."),
        ("nao gerou lancamentos", "O Domínio não gerou lançamentos na baixa: falta a Conta de pagamento/recebimento "
                                  "no acumulador (Contabilidade > Parcelas)."),
        ("relacao de acumulador", "Falta relacionar o acumulador ao CFOP/CST na Configuração de Importação."),
        ("descompactar", "O Domínio não conseguiu abrir o arquivo .zip (corrompido ou com senha)."),
        ("empresa ativa não ficou", "O Domínio não trocou para esta empresa (código não encontrado ou tela ocupada)."),
        ("não abriu", "Uma janela do Domínio não abriu a tempo."),
        ("nao abriu", "Uma janela do Domínio não abriu a tempo."),
        ("débito", "Os totais de débito e crédito não bateram, então nada foi gravado. Confira no Domínio."),
        ("debito", "Os totais de débito e crédito não bateram, então nada foi gravado. Confira no Domínio."),
        ("das não emitido", "A guia do DAS não foi emitida."),
        ("não emitid", "A guia do DAS não foi emitida."),
        ("pasta", "Problema com a pasta dos arquivos."),
        ("tempo", "O Domínio demorou mais do que o limite de espera."),
    ]
    frase = next((d for k, d in dicas if sem_acento(k) in b), "")
    resumo = _curto(t, 170)
    return f"{frase} ({resumo})" if frase else resumo or "Erro sem descrição."
