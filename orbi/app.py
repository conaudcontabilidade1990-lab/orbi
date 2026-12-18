"""Janela do Orbi (CustomTkinter): login, Executar, Painel e Calibrar, com tema claro/escuro."""
import ctypes
import datetime as dt
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

try:  # coordenadas reais da tela, mesmo com escala do Windows
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import customtkinter as ctk
from PIL import Image

from . import central, retomar, VERSAO, agenda, atualizacao, conta, estatisticas, portal, sessao
from . import resumo_email, status_pc
from . import config as cfgmod
from .borda import Borda
from .graficos import COR, Anel, Barras, contar, cor
from .rotinas import ROTINAS, Resultado
from .tela import Cancelado, Parar, PararRodada, Pular, Tela
from .tela_executar import ExecutarMixin
from . import comandos, historico_mes

ctk.set_window_scaling(1.0)   # o app já é "DPI aware"; sem escala extra do CustomTkinter
ctk.set_widget_scaling(1.0)


def recurso(rel):
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    return base / rel


F = "Segoe UI"


def fonte(tam=13, peso="normal"):
    return ctk.CTkFont(family=F, size=tam, weight=peso)


STATUS_ROTULO = {"sucesso": "Sucesso", "advertencia": "Advertências", "erro": "Erros"}
STATUS_ICONE = {"sucesso": "✓", "advertencia": "!", "erro": "✕"}


# erros de cadastro/dados: tentar de novo na mesma rodada não muda nada
ERROS_DE_DADOS = ("período fechado", "periodo fechado", "fora do período", "período de trabalho",
                  "não achei o período", "débito", "certificado", "não é optante", "nao optante")


class App(ExecutarMixin):
    def __init__(self, root):
        self.root = root
        self.cfg = cfgmod.carregar()
        self.fila = queue.Queue()
        self.parar = threading.Event()
        self.rodando = False
        self.usuario = None
        self.paginas = {}
        self.pagina_atual = None
        self.borda = Borda(root)
        self._fonte = fonte
        self.empresas, self.empresas_quando = portal.empresas_guardadas()
        self.selecoes, self.selecoes_erro = [], ""
        self.pag_emp = None
        self.pag_mes = None
        self.computadores, self.agendamentos, self.agenda_erro = [], [], ""
        self.pag_ag = None
        self.ja_feitos = {}            # {id do agendamento: horário já executado/tentado aqui}
        self.avisou_bloqueio = {}
        self.agendamento_atual = None
        self.oculto = False
        self.tray = None
        self._ultimo_sinal = self._ultima_agenda = 0.0

        ctk.set_appearance_mode({"escuro": "dark", "claro": "light"}.get(self.cfg.get("tema"), "light"))
        root.title(f"Orbi — Robô da Conaud Contabilidade · v{VERSAO}")
        W, H = root.winfo_screenwidth(), root.winfo_screenheight()
        larg, alt = min(1100, W - 40), min(700, H - 80)
        root.geometry(f"{larg}x{alt}+{max(0, (W - larg) // 2)}+{max(0, (H - alt) // 2 - 20)}")
        root.minsize(min(900, larg), min(600, alt))
        root.configure(fg_color=COR["fundo"])
        self._icone()
        self.logo = ctk.CTkImage(Image.open(recurso("orbi/recursos/logo.png")), size=(46, 46))
        self.logo_grande = ctk.CTkImage(Image.open(recurso("orbi/recursos/logo.png")), size=(104, 104))

        self.base = ctk.CTkFrame(root, fg_color="transparent")
        self.base.pack(fill="both", expand=True)

        if self.cfg.get("_erro_config"):
            self.log(f"Aviso: config.json com erro, usando padrão ({self.cfg['_erro_config']}).")
        atualizacao.limpar_antigo()
        central.iniciar(self.cfg)
        central.linha(f"orbi_{dt.date.today():%Y%m%d}.log",
                      f"{dt.datetime.now():%H:%M:%S}  Orbi {VERSAO} aberto neste computador")
        if self.cfg.get("iniciar_windows") and atualizacao.eh_executavel():
            try:   # o Orbi pode ter mudado de pasta (instalado pelo servidor): atualiza o atalho de início
                self.definir_iniciar_windows(True)
            except Exception:
                pass
        threading.Thread(target=self._checar_atualizacao, daemon=True).start()
        root.report_callback_exception = self._erro_interface
        root.after(60, self._drenar)
        root.protocol("WM_DELETE_WINDOW", self._fechar)

        guardada = sessao.carregar()
        if guardada:
            self._tela_login(entrando=guardada[0])
            self._em_thread(lambda: self._login_trabalho(lambda: conta.renovar(*guardada), lembrar=True))
        else:
            self._tela_login()
        self._aparecer()

    # ------------------------------ utilidades ------------------------------
    def _icone(self):
        """Ícone nítido na barra de tarefas: .ico com todos os tamanhos e iconphoto em alta
        resolução (o Windows escolhe o tamanho certo em vez de ampliar o de 16 px)."""
        from PIL import ImageTk
        ico = recurso("orbi.ico")
        base = Image.open(recurso("orbi/recursos/logo.png"))
        self._fotos_icone = [ImageTk.PhotoImage(base.resize((s, s), Image.LANCZOS)) for s in (256, 128, 64, 48, 32, 16)]

        def aplicar():
            try:
                if ico.exists():
                    self.root.iconbitmap(str(ico))
                self.root.iconphoto(True, *self._fotos_icone)
            except tk.TclError:
                pass
        self.root.after(260, aplicar)

    @property
    def escuro(self):
        return ctk.get_appearance_mode() == "Dark"

    def _aparecer(self, passo=0):
        """Janela surge com um fade rápido."""
        try:
            self.root.attributes("-alpha", min(1.0, 0.15 + passo / 10))
        except tk.TclError:
            return
        if passo < 10:
            self.root.after(18, self._aparecer, passo + 1)

    def _limpar(self):
        for w in self.base.winfo_children():
            w.destroy()
        self.paginas = {}
        self.pagina_atual = None

    def _em_thread(self, alvo):
        threading.Thread(target=alvo, daemon=True).start()

    def log(self, msg, alvo="log"):
        linha = f"{dt.datetime.now():%H:%M:%S}  {msg}"
        if alvo == "log":
            # o arquivo é gravado na hora, mesmo que a janela do Orbi esteja ocupada/travada
            self._ultimo_log = time.time()
            self._gravar_log(linha)
            self.fila.put(("log_tela", linha))
        else:
            self.fila.put((alvo, linha))
        if alvo == "log" and getattr(self, "rodando", False):
            try:
                status_pc.atualizar(etapa=str(msg)[:200])
            except Exception:       # noqa: BLE001 — o painel nunca atrapalha a rotina
                pass

    def _erro_interface(self, tipo, valor, tb):
        """Erro num clique/botão: registra no log e avisa (antes ficava escondido)."""
        import traceback
        texto = "".join(traceback.format_exception(tipo, valor, tb))
        self._escrever("log", f"{dt.datetime.now():%H:%M:%S}  !! Erro na janela: {tipo.__name__}: {valor}\n{texto}")
        if getattr(self, "rodando", False):
            return      # com rotina rodando, não abre caixa de erro (ela travaria a tela até alguém clicar)
        try:
            messagebox.showerror("Orbi", f"Ocorreu um erro e a ação não foi concluída:\n\n{tipo.__name__}: {valor}\n\n"
                                         "Os detalhes ficaram no registro (pasta de logs).")
        except tk.TclError:
            pass

    # ------------------------------ login ------------------------------
    def _tela_login(self, entrando=None):
        self._limpar()
        cartao = ctk.CTkFrame(self.base, fg_color=COR["cartao"], corner_radius=22,
                              border_width=1, border_color=COR["borda"])
        cartao.place(relx=0.5, rely=0.5, anchor="center")
        dentro = ctk.CTkFrame(cartao, fg_color="transparent")
        dentro.pack(padx=46, pady=36)
        ctk.CTkLabel(dentro, text="", image=self.logo_grande).pack()
        ctk.CTkLabel(dentro, text="Orbi", font=fonte(30, "bold"), text_color=COR["texto"]).pack(pady=(10, 0))
        ctk.CTkLabel(dentro, text="Robô da Conaud Contabilidade", font=fonte(13, "bold"),
                     text_color=COR["azul"]).pack()
        ctk.CTkLabel(dentro, text="Entre com a sua conta do Portal Conaud", font=fonte(12),
                     text_color=COR["suave"]).pack(pady=(2, 18))

        self.var_email = tk.StringVar(value=entrando or self.cfg.get("ultimo_email", ""))
        self.var_senha = tk.StringVar()
        self.var_lembrar = tk.BooleanVar(value=self.cfg.get("lembrar", True))
        campo = dict(width=320, height=42, corner_radius=10, font=fonte(13), border_width=1,
                     border_color=COR["borda"], fg_color=COR["caixa"], text_color=COR["texto"])
        ctk.CTkLabel(dentro, text="E-mail", font=fonte(12, "bold"), text_color=COR["suave"], anchor="w").pack(fill="x")
        e_email = ctk.CTkEntry(dentro, textvariable=self.var_email, **campo)
        e_email.pack(pady=(2, 10))
        ctk.CTkLabel(dentro, text="Senha", font=fonte(12, "bold"), text_color=COR["suave"], anchor="w").pack(fill="x")
        e_senha = ctk.CTkEntry(dentro, textvariable=self.var_senha, show="•", **campo)
        e_senha.pack(pady=(2, 4))
        ctk.CTkCheckBox(dentro, text="Lembrar de mim neste computador", variable=self.var_lembrar,
                        font=fonte(12), text_color=COR["suave"], corner_radius=6,
                        checkbox_width=20, checkbox_height=20).pack(anchor="w", pady=(8, 4))
        self.bt_entrar = ctk.CTkButton(dentro, text="Entrar", width=320, height=44, corner_radius=12,
                                       font=fonte(14, "bold"), fg_color=COR["azul"],
                                       hover_color=COR["azul_hover"], command=self._entrar)
        self.bt_entrar.pack(pady=(14, 4))
        self.lbl_login = ctk.CTkLabel(dentro, text="", font=fonte(12), text_color=COR["erro"], wraplength=320)
        self.lbl_login.pack(pady=(6, 0))
        ctk.CTkLabel(dentro, text=f"v{VERSAO}", font=fonte(11), text_color=COR["suave"]).pack(pady=(10, 0))

        e_senha.bind("<Return>", lambda e: self._entrar())
        e_email.bind("<Return>", lambda e: e_senha.focus_set())
        def foco():
            alvo = e_senha if self.var_email.get() else e_email
            try:
                if alvo.winfo_exists():
                    alvo.focus_set()
            except tk.TclError:
                pass
        self.root.after(120, foco)
        if entrando:
            self.bt_entrar.configure(state="disabled", text="Entrando…")
            self.lbl_login.configure(text=f"Entrando como {entrando}…", text_color=COR["suave"])

    def _entrar(self):
        email, senha, lembrar = self.var_email.get().strip(), self.var_senha.get(), self.var_lembrar.get()
        self.bt_entrar.configure(state="disabled", text="Entrando…")
        self.lbl_login.configure(text="", text_color=COR["suave"])
        self._em_thread(lambda: self._login_trabalho(lambda: conta.entrar(email, senha), lembrar))

    def _login_trabalho(self, fazer, lembrar):
        try:
            u = fazer()
            if lembrar:
                try:
                    sessao.guardar(u.email, u.refresh_token)
                except Exception:
                    pass
            else:
                sessao.apagar()
            self.fila.put(("login_ok", (u, lembrar)))
        except conta.ErroLogin as e:
            self.fila.put(("login_erro", str(e)))
        except Exception as e:
            self.fila.put(("login_erro", f"Erro inesperado: {e}"))

    def _login_erro(self, msg):
        if not hasattr(self, "bt_entrar") or not self.bt_entrar.winfo_exists():
            self._tela_login()
        self.bt_entrar.configure(state="normal", text="Entrar")
        self.lbl_login.configure(text=msg, text_color=COR["erro"])

    def _login_ok(self, usuario, lembrar=True):
        self.usuario = usuario
        self.cfg["ultimo_email"] = usuario.email
        self.cfg["lembrar"] = bool(lembrar)
        cfgmod.salvar(self.cfg)
        self._tela_principal()
        self.carregar_empresas()
        self.carregar_agenda()
        self.dar_sinal()
        if not getattr(self, "_relogio_ligado", False):
            self._relogio_ligado = True
            self.root.after(20000, self._relogio)

    def _sair(self):
        if self.rodando:
            messagebox.showwarning("Orbi", "Pare a rotina em execução antes de sair.")
            return
        sessao.apagar()
        self.usuario = None
        self._tela_login()

    # ------------------------------ estrutura principal ------------------------------
    def _rotinas_liberadas(self):
        deps = self.usuario.departamentos() if self.usuario else set()
        return [r for r in ROTINAS if r.departamento in deps]

    def _tela_principal(self):
        self._limpar()
        lateral = ctk.CTkFrame(self.base, width=224, corner_radius=0, fg_color=COR["lateral"])
        lateral.pack(side="left", fill="y")
        lateral.pack_propagate(False)
        topo = ctk.CTkFrame(lateral, fg_color="transparent")
        topo.pack(fill="x", padx=18, pady=(20, 22))
        ctk.CTkLabel(topo, text="", image=self.logo).pack(side="left")
        nome = ctk.CTkFrame(topo, fg_color="transparent")
        nome.pack(side="left", padx=10)
        ctk.CTkLabel(nome, text="Orbi", font=fonte(22, "bold"), text_color=COR["texto"]).pack(anchor="w")
        ctk.CTkLabel(nome, text=f"Robô da Conaud\nContabilidade · v{VERSAO}", font=fonte(11),
                     text_color=COR["suave"], justify="left").pack(anchor="w")

        self.nav = {}
        itens = [("executar", "▶   Executar"), ("mes", "▥   Visão do mês"), ("empresas", "▤   Empresas"),
                 ("agenda", "◷   Agenda"),
                 ("painel", "▦   Painel"), ("computadores", "▣   Computadores")]
        if self.usuario.admin:
            itens.append(("calibrar", "⚙   Calibrar"))
        for chave, texto in itens:
            b = ctk.CTkButton(lateral, text=texto, anchor="w", height=42, corner_radius=10,
                              font=fonte(14), fg_color="transparent", text_color=COR["texto"],
                              hover_color=COR["trilho"], command=lambda k=chave: self.mostrar(k))
            b.pack(fill="x", padx=12, pady=3)
            self.nav[chave] = b

        rodape = ctk.CTkFrame(lateral, fg_color="transparent")
        rodape.pack(side="bottom", fill="x", padx=16, pady=16)
        self.var_escuro = tk.BooleanVar(value=self.escuro)
        ctk.CTkSwitch(rodape, text="Modo escuro", variable=self.var_escuro, command=self._trocar_tema,
                      font=fonte(12), text_color=COR["texto"], progress_color=COR["azul"]).pack(anchor="w", pady=(0, 14))
        ctk.CTkLabel(rodape, text=self.usuario.nome, font=fonte(13, "bold"), text_color=COR["texto"],
                     anchor="w").pack(fill="x")
        ctk.CTkLabel(rodape, text=("Administrador · " if self.usuario.admin else "Operador · ") + self.usuario.email,
                     font=fonte(11), text_color=COR["suave"], anchor="w", wraplength=190, justify="left").pack(fill="x")
        self.bt_atualizar = ctk.CTkButton(rodape, text="↻  Procurar atualização", height=32, corner_radius=8,
                                          font=fonte(12), fg_color="transparent", border_width=1,
                                          border_color=COR["borda"], text_color=COR["texto"],
                                          hover_color=COR["trilho"], command=self.procurar_atualizacao)
        self.bt_atualizar.pack(fill="x", pady=(10, 0))
        ctk.CTkButton(rodape, text="Sair", height=32, corner_radius=8, font=fonte(12),
                      fg_color="transparent", border_width=1, border_color=COR["borda"],
                      text_color=COR["texto"], hover_color=COR["trilho"], command=self._sair).pack(fill="x", pady=(6, 0))

        self.area = ctk.CTkFrame(self.base, fg_color="transparent")
        self.area.pack(side="left", fill="both", expand=True)
        self.lbl_status = ctk.CTkLabel(self.area, text="Pronto.", font=fonte(11), text_color=COR["suave"], anchor="w")
        self.lbl_status.pack(side="bottom", fill="x", padx=26, pady=(0, 8))
        self.conteudo = ctk.CTkFrame(self.area, fg_color="transparent")
        self.conteudo.pack(fill="both", expand=True)
        self.rotinas = self._rotinas_liberadas()
        self.mostrar("executar")

    def mostrar(self, chave):
        """Troca de página com um deslize suave."""
        if self.pagina_atual == chave:
            return
        for k, b in self.nav.items():
            ativo = k == chave
            b.configure(fg_color=COR["azul"] if ativo else "transparent",
                        text_color=("#ffffff", "#ffffff") if ativo else COR["texto"],
                        hover_color=COR["azul_hover"] if ativo else COR["trilho"])
        if self.pagina_atual in self.paginas:
            self.paginas[self.pagina_atual].place_forget()
        if chave not in self.paginas:
            self.paginas[chave] = getattr(self, f"_pagina_{chave}")()
        self.pagina_atual = chave
        pg = self.paginas[chave]
        if chave == "painel":
            self._atualizar_painel()
        if chave == "computadores":
            self._atualizar_computadores()
        if chave == "mes" and self.pag_mes:
            self.pag_mes.atualizar_selecoes()
            self.pag_mes.carregar()
        self._deslizar(pg, 0)

    def _deslizar(self, pg, i, passos=12):
        k = 1 - (1 - min(1.0, i / passos)) ** 3
        pg.place(relx=0.04 * (1 - k), rely=0, relwidth=1, relheight=1)
        if i < passos:
            self.root.after(14, self._deslizar, pg, i + 1, passos)

    def _cartao(self, master, **kw):
        return ctk.CTkFrame(master, fg_color=COR["cartao"], corner_radius=16, border_width=1,
                            border_color=COR["borda"], **kw)

    def _titulo(self, master, titulo, sub):
        ctk.CTkLabel(master, text=titulo, font=fonte(24, "bold"), text_color=COR["texto"], anchor="w").pack(fill="x")
        ctk.CTkLabel(master, text=sub, font=fonte(13), text_color=COR["suave"], anchor="w").pack(fill="x", pady=(0, 14))

    # ------------------------------ página Executar ------------------------------
    def _filtrar_rotinas(self, manter=None):
        dep = next((d for d, n in conta.DEPARTAMENTOS.items() if n == self.var_dep.get()), None)
        nomes = [r.nome for r in self.rotinas if r.departamento == dep]
        self.om_rot.configure(values=nomes or [""])
        self.var_rotina.set(manter if manter in nomes else (nomes[0] if nomes else ""))
        self._descricao()

    def _passos_mudaram(self):
        ids = [p for p, v in self.var_passos.items() if v.get()]
        self.cfg["sequencia_passos"] = ids
        try:
            cfgmod.salvar(self.cfg)
        except OSError:
            pass
        self._descricao()

    @staticmethod
    def _pasta_xml_padrao():
        return str(Path.home() / "Desktop" / "Configuração HubStrom")

    def _escolher_pasta_xml(self):
        from tkinter import filedialog
        p = filedialog.askdirectory(initialdir=self.var_pasta_xml.get() or str(Path.home()),
                                    title="Pasta base dos XML (HubStrom)")
        if p:
            self.var_pasta_xml.set(str(Path(p)))

    @staticmethod
    def _competencia_padrao():
        hoje = dt.date.today()
        mes = (hoje.replace(day=1) - dt.timedelta(days=1))
        txt = f"{mes.month:02d}/{mes.year}"
        return txt, txt

    @staticmethod
    def _ler_competencia(txt):
        m = re.fullmatch(r"\s*(\d{1,2})\s*/\s*(\d{4})\s*", txt or "")
        if not m or not 1 <= int(m.group(1)) <= 12:
            return None
        return int(m.group(2)), int(m.group(1))

    def _mostrar_fonte(self):
        if self.var_fonte.get() == "Códigos":
            self.om_sel.pack_forget()
            self.txt_emp.pack(fill="x")
        else:
            self.txt_emp.pack_forget()
            self.om_sel.pack(fill="x")
        self._resumo_empresas()

    def _atualizar_fonte(self):
        if not hasattr(self, "om_sel") or not self.om_sel.winfo_exists():
            return
        nomes = [s.get("nome", "") for s in self.selecoes]
        self.om_sel.configure(values=nomes or ["(nenhuma seleção salva)"])
        if self.var_sel.get() not in nomes:
            self.var_sel.set(nomes[0] if nomes else "(nenhuma seleção salva)")
        self._resumo_empresas()

    def _empresas_escolhidas(self):
        """[(codigo, nome)] conforme a fonte escolhida; nome vazio se não estiver no cadastro."""
        por_cod = {e["codigo"]: e for e in self.empresas if e["codigo"]}
        if self.var_fonte.get() == "Códigos":
            cods = [c for c in re.split(r"[\s,;]+", self.txt_emp.get("1.0", "end")) if c]
            return [(c, por_cod.get(c, {}).get("nome", "")) for c in cods]
        sel = next((s for s in self.selecoes if s.get("nome") == self.var_sel.get()), None)
        if not sel:
            return []
        lista = portal.aplicar_filtros(self.empresas, sel.get("filtros") or {})
        return [(e["codigo"], e["nome"]) for e in lista if e["codigo"]]

    def _resumo_empresas(self):
        if not hasattr(self, "lbl_emp") or not self.lbl_emp.winfo_exists():
            return
        n_lbl = getattr(self, "lbl_emp_n", None)
        if self.var_fonte.get() == "Seleção salva" and self.selecoes_erro:
            if n_lbl:
                n_lbl.configure(text="Seleções indisponíveis")
            self.lbl_emp.configure(text=self.selecoes_erro, text_color=COR["advertencia"])
            self._atualizar_iniciar()
            return
        esc = self._empresas_escolhidas()
        if n_lbl:
            n_lbl.configure(text=f"{len(esc)} empresa{'s' if len(esc) != 1 else ''}")
        if not esc:
            self.lbl_emp.configure(text="Nenhuma empresa." if self.var_fonte.get() != "Códigos"
                                   else "Digite os códigos do Domínio.", text_color=COR["suave"])
            self._atualizar_iniciar()
            return
        desconhecidos = [c for c, n in esc if not n]
        nomes = ", ".join(f"{c} {n.split()[0] if n else '?'}" for c, n in esc[:6]) + ("…" if len(esc) > 6 else "")
        extras = self._detalhe_empresas(esc)
        if desconhecidos and self.empresas:
            extras.append(f"{len(desconhecidos)} código(s) fora do cadastro do portal")
        self.lbl_emp.configure(text=nomes + "".join(f"\n{x}" for x in extras),
                               text_color=COR["advertencia"] if desconhecidos and self.empresas else COR["suave"])
        self._atualizar_iniciar()

    def _rotina(self):
        return next((r for r in getattr(self, "rotinas", []) if r.nome == self.var_rotina.get()), None)

    # ------------------------------ página Empresas ------------------------------
    def _pagina_empresas(self):
        from .pagina_empresas import PaginaEmpresas
        self.pag_emp = PaginaEmpresas(self)
        return self.pag_emp.pg

    def carregar_empresas(self):
        """Baixa empresas e seleções do portal em segundo plano (a cópia local já está em uso)."""
        u = self.usuario
        if not u:
            return
        if hasattr(self, "lbl_status") and self.lbl_status.winfo_exists():
            self.lbl_status.configure(text="Atualizando empresas do portal…")

        def trabalho():
            try:
                emp = portal.baixar_empresas(u)
                self.fila.put(("empresas", (emp, portal.empresas_guardadas()[1])))
            except Exception as e:
                self.fila.put(("status", f"Empresas: usando a cópia guardada ({e})."))
            try:
                self.fila.put(("selecoes", (portal.listar_selecoes(u), "")))
            except Exception as e:
                msg = ("As seleções compartilhadas ainda não estão liberadas no portal (falta publicar a regra)."
                       if "permiss" in str(e).lower() else f"Seleções indisponíveis: {e}")
                self.fila.put(("selecoes", ([], msg)))
        self._em_thread(trabalho)

    def usar_codigos(self, cods, aviso=""):
        """Vai para Executar com estes códigos (modo Códigos)."""
        self.mostrar("executar")
        if not hasattr(self, "txt_emp"):
            return
        if not self.rodando:
            self._ver_exec("config")
        self.var_fonte.set("Códigos")
        self.txt_emp.delete("1.0", "end")
        self.txt_emp.insert("1.0", " ".join(cods))
        self._mostrar_fonte()
        self.lbl_status.configure(text=f"{len(cods)} empresa(s) marcada(s) levadas para Executar. {aviso}".strip())

    def _empresas_chegaram(self, emp, quando):
        self.empresas, self.empresas_quando = emp, quando
        if hasattr(self, "lbl_status") and self.lbl_status.winfo_exists():
            self.lbl_status.configure(text=f"{len(emp)} empresas carregadas do portal.")
        if self.pag_emp and self.pag_emp.pg.winfo_exists():
            self.pag_emp.atualizar()
        self._atualizar_fonte()

    def _selecoes_chegaram(self, lista, erro):
        self.selecoes, self.selecoes_erro = lista, erro
        if self.pag_emp and self.pag_emp.pg.winfo_exists():
            self.pag_emp.desenhar_selecoes()
        if self.pag_mes and self.pag_mes.pg.winfo_exists():
            self.pag_mes.atualizar_selecoes()
        self._atualizar_fonte()

    # ------------------------------ página Visão do mês ------------------------------
    def _pagina_mes(self):
        from .pagina_mes import PaginaMes
        self.pag_mes = PaginaMes(self)
        self._tema_graficos()
        return self.pag_mes.pg

    # ------------------------------ página Agenda ------------------------------
    def _pagina_agenda(self):
        from .pagina_agenda import PaginaAgenda
        self.pag_ag = PaginaAgenda(self)
        return self.pag_ag.pg

    def todas_rotinas(self):
        return ROTINAS

    def definir_opcao(self, chave, valor):
        self.cfg[chave] = valor
        cfgmod.salvar(self.cfg)

    def definir_iniciar_windows(self, ligar):
        """Atalho no 'Executar' do Windows (HKCU\\...\\Run) para abrir o Orbi na bandeja ao entrar."""
        self.definir_opcao("iniciar_windows", bool(ligar))
        try:
            import winreg
            chave = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                                   0, winreg.KEY_SET_VALUE)
            if ligar:
                winreg.SetValueEx(chave, "Orbi", 0, winreg.REG_SZ, f'"{sys.executable}" --bandeja')
            else:
                try:
                    winreg.DeleteValue(chave, "Orbi")
                except FileNotFoundError:
                    pass
            winreg.CloseKey(chave)
        except Exception as e:
            messagebox.showwarning("Orbi", f"Não foi possível ajustar a abertura com o Windows: {e}")

    def dar_sinal(self):
        u = self.usuario
        if not u:
            return
        self._ultimo_sinal = time.time()
        apelido = self.cfg.get("apelido_pc", "")

        def trabalho():
            try:
                agenda.sinal(u, apelido)
            except Exception:
                pass
        self._em_thread(trabalho)

    def carregar_agenda(self):
        u = self.usuario
        if not u:
            return
        self._ultima_agenda = time.time()

        def trabalho():
            try:
                self.fila.put(("agenda", (agenda.listar_computadores(u), agenda.listar(u), "")))
            except Exception as e:
                msg = ("A Agenda ainda não está liberada no portal." if "permiss" in str(e).lower()
                       else f"Agenda indisponível: {e}")
                self.fila.put(("agenda", ([], [], msg)))
        self._em_thread(trabalho)

    def salvar_agenda(self, fazer):
        u = self.usuario

        def trabalho():
            try:
                fazer(u)
            except Exception as e:
                self.fila.put(("aviso", f"Não foi possível salvar a Agenda no portal:\n{e}"))
            self.carregar_agenda()
        self._em_thread(trabalho)

    def _agenda_chegou(self, pcs, ags, erro):
        self.computadores, self.agendamentos, self.agenda_erro = pcs, ags, erro
        if self.pag_ag and self.pag_ag.pg.winfo_exists():
            self.pag_ag.atualizar()

    def _relogio(self):
        """A cada 30 s: sinal de vida, agenda atualizada e agendamentos deste computador na hora."""
        try:
            if central.ERRO and central.ERRO != getattr(self, "_erro_central_mostrado", ""):
                self._erro_central_mostrado = central.ERRO
                self.log(f"Cópia dos registros no servidor não funcionou: {central.ERRO}")
            # computadores dedicados ficam dias na bandeja: procura versão nova a cada 30 min (parado)
            if not self.rodando and time.time() - getattr(self, "_ultima_checagem_atualizacao", 0) > 1800:
                self._ultima_checagem_atualizacao = time.time()
                threading.Thread(target=self._checar_atualizacao, daemon=True).start()
            if not self.rodando:
                status_pc.atualizar(forcar=True, estado="parado", versao=VERSAO,
                                    usuario=getattr(self.usuario, "email", "") if self.usuario else "")
            if self.usuario and not self.rodando:
                self._verificar_resumo_email()
            if self.usuario:
                agora_s = time.time()
                if agora_s - self._ultimo_sinal > 300:
                    self.dar_sinal()
                if agora_s - self._ultima_agenda > 120:
                    self.carregar_agenda()
                if not self.rodando:
                    self._verificar_agenda()
        except Exception:
            self._erro_interface(*sys.exc_info())
        self.root.after(30000, self._relogio)

    def _verificar_resumo_email(self):
        """Resumo do dia por e-mail (no horário; ou na volta, se o computador estava desligado)."""
        agora = dt.datetime.now()
        ultimo = self.cfg.get("resumo_email_ultimo_dia", "")
        atrasado = False
        if self.cfg.get("resumo_email", True) and ultimo != agora.date().isoformat():
            hoje0 = agora.replace(hour=0, minute=0, second=0).isoformat(timespec="seconds")
            atrasado = any(r.get("quando", "") < hoje0 for rs in resumo_email.pendentes(agora).values() for r in rs)
        if not (resumo_email.hora_de_enviar(self.cfg, agora, ultimo) or atrasado):
            return
        if getattr(self, "_resumo_em_andamento", False) or time.time() - getattr(self, "_resumo_tentativa", 0) < 1800:
            return
        self._resumo_em_andamento = True
        self._resumo_tentativa = time.time()
        u, pc = self.usuario, central.nome_computador()

        def trabalho():
            try:
                resumo_email.enviar_pendentes(u, pc, self.log, agora)
                if resumo_email.hora_de_enviar(self.cfg, agora, ultimo):
                    self.cfg["resumo_email_ultimo_dia"] = agora.date().isoformat()
                    cfgmod.salvar(self.cfg)
            except Exception as e:      # noqa: BLE001
                self.log(f"Resumo por e-mail: {e}")
            finally:
                self._resumo_em_andamento = False
        self._em_thread(trabalho)

    def _verificar_agenda(self):
        este, agora = agenda.este_computador(), dt.datetime.now()
        for ag in self.agendamentos:
            if ag.get("computador") != este:
                continue
            alvo = agenda.devido(ag, agora, self.ja_feitos)
            if not alvo:
                continue
            if agenda.tela_bloqueada():
                if self.avisou_bloqueio.get(ag["id"]) != alvo:
                    self.avisou_bloqueio[ag["id"]] = alvo
                    self.log(f"Agenda: \"{ag.get('nome')}\" adiado — o Windows está bloqueado. "
                             "Tento de novo a cada 30 s (até 2 h depois do horário).")
                continue
            self.ja_feitos[ag["id"]] = alvo
            self.executar_agendamento(ag)
            return

    def executar_agendamento(self, ag, manual=False):
        if self.rodando:
            if manual:
                messagebox.showinfo("Orbi", "Já existe uma rotina em execução.")
            return
        rot = next((r for r in ROTINAS if r.id == ag.get("rotina")), None)
        problema = ""
        if not rot:
            problema = f"rotina '{ag.get('rotina')}' não existe nesta versão do Orbi"
        elif rot.departamento not in self.usuario.departamentos():
            problema = "o usuário logado neste computador não tem acesso ao departamento da rotina"
        empresas, nomes = [], {}
        if not problema:
            if ag.get("fonte") == "selecao":
                sel = next((s for s in self.selecoes if s.get("id") == ag.get("selecaoId")), None)
                if not sel:
                    problema = f"a seleção \"{ag.get('selecaoNome')}\" não existe mais"
                else:
                    lista = [e for e in portal.aplicar_filtros(self.empresas, sel.get("filtros") or {}) if e["codigo"]]
                    empresas, nomes = [e["codigo"] for e in lista], {e["codigo"]: e["nome"] for e in lista}
            else:
                por = {e["codigo"]: e["nome"] for e in self.empresas if e["codigo"]}
                empresas = list(ag.get("codigos") or [])
                nomes = {c: por.get(c, "") for c in empresas}
            if not problema and not empresas:
                problema = "nenhuma empresa para processar"
        if problema:
            self.log(f"Agenda: \"{ag.get('nome')}\" não executado — {problema}.")
            self._resultado_agenda(ag, f"não executado: {problema}", {})
            return
        simular = bool(ag.get("simular"))
        if manual and not simular and not messagebox.askyesno(
                "Orbi — GERAÇÃO REAL", f"Executar agora \"{ag.get('nome')}\" em {len(empresas)} empresa(s), "
                                       "GERANDO DE VERDADE?", icon="warning"):
            return
        if rot.id == "sequencia":
            rot.definir_passos(ag.get("passos") or self.cfg.get("sequencia_passos"))
        rot.competencia = agenda.competencia_de(ag.get("competencia")) if rot.usa_competencia else None
        if rot.usa_pasta_xml:
            rot.pasta_base = self.cfg.get("pasta_xml") or self._pasta_xml_padrao()
        if getattr(rot, "usa_periodo", False):
            rot.periodo = None                     # na Agenda, o período é o da competência (meses inteiros)
        alerta = rot.aviso_antes(dt.datetime.now()) if not simular else ""
        if alerta:
            self.log(f"Agenda: atenção — {alerta}")
        self.nomes_exec = nomes
        self.agendamento_atual = ag
        self.mostrar("executar")
        self.log(f"Agenda: executando \"{ag.get('nome')}\" ({'manual' if manual else 'no horário'}).")
        self._comecar(rot, empresas, simular)

    def _resultado_agenda(self, ag, resumo, contagem):
        u = self.usuario
        pc = agenda.este_computador()

        def trabalho():
            try:
                agenda.registrar_execucao(u, ag, resumo, contagem, pc)
            except Exception as e:
                self.log(f"Agenda: não consegui gravar o resultado no portal ({e}).")
            self.carregar_agenda()
        self._em_thread(trabalho)
        self.notificar(f"{ag.get('nome')}: {resumo}")

    # ------------------------------ bandeja ------------------------------
    def iniciar_bandeja(self):
        try:
            import pystray
            img = Image.open(recurso("orbi/recursos/logo.png")).resize((64, 64))
            menu = pystray.Menu(pystray.MenuItem("Abrir o Orbi", lambda i, it: self.fila.put(("mostrar", None)), default=True),
                                pystray.MenuItem("Sair", lambda i, it: self.fila.put(("sair", None))))
            self.tray = pystray.Icon("Orbi", img, "Orbi — Robô da Conaud Contabilidade", menu)
            self.tray.run_detached()
        except Exception:
            self.tray = None

    def notificar(self, texto):
        try:
            if self.tray:
                self.tray.notify(texto[:250], "Orbi")
        except Exception:
            pass

    def mostrar_janela(self):
        self.oculto = False
        self.root.deiconify()
        self.root.lift()
        self._aparecer()

    def ocultar_na_bandeja(self):
        self.oculto = True
        self.root.withdraw()

    # ------------------------------ página Painel ------------------------------
    def _pagina_painel(self):
        pg = ctk.CTkFrame(self.conteudo, fg_color="transparent")
        corpo = ctk.CTkFrame(pg, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=26, pady=(22, 6))
        self._titulo(corpo, "Painel", "Rotinas realizadas neste computador (simulações não entram nos totais).")
        kpis = ctk.CTkFrame(corpo, fg_color="transparent")
        kpis.pack(fill="x")
        self.kpi = {}
        for i, (chave, titulo, corx) in enumerate([("sucesso", "Com sucesso", "sucesso"),
                                                   ("advertencia", "Com advertência", "advertencia"),
                                                   ("erro", "Com erro", "erro"), ("hoje", "Hoje", "azul")]):
            c = self._cartao(kpis)
            c.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 10, 0))
            kpis.columnconfigure(i, weight=1)
            ctk.CTkFrame(c, height=4, corner_radius=2, fg_color=COR[corx]).pack(fill="x", padx=16, pady=(14, 0))
            ctk.CTkLabel(c, text=titulo, font=fonte(12), text_color=COR["suave"], anchor="w").pack(fill="x", padx=16, pady=(8, 0))
            n = ctk.CTkLabel(c, text="0", font=fonte(30, "bold"), text_color=COR["texto"], anchor="w")
            n.pack(fill="x", padx=16, pady=(0, 12))
            self.kpi[chave] = n

        baixo = ctk.CTkFrame(corpo, fg_color="transparent")
        baixo.pack(fill="both", expand=True, pady=(12, 0))
        ult = self._cartao(baixo, width=290)
        ult.pack(side="right", fill="y")
        ult.pack_propagate(False)
        g = self._cartao(baixo)
        g.pack(side="left", fill="both", expand=True, padx=(0, 12))
        cab = ctk.CTkFrame(g, fg_color="transparent")
        cab.pack(fill="x", padx=18, pady=(14, 0))
        ctk.CTkLabel(cab, text="Últimos 14 dias", font=fonte(15, "bold"), text_color=COR["texto"]).pack(side="left")
        for st in ("erro", "advertencia", "sucesso"):
            ctk.CTkLabel(cab, text=f"● {STATUS_ROTULO[st]}", font=fonte(11), text_color=COR[st]).pack(side="right", padx=6)
        self.barras = Barras(g, largura=520, altura=230)
        self.barras.c.pack(padx=14, pady=10, fill="both", expand=True)
        self.lbl_sim = ctk.CTkLabel(g, text="", font=fonte(11), text_color=COR["suave"], anchor="w")
        self.lbl_sim.pack(fill="x", padx=18, pady=(0, 12))

        ctk.CTkLabel(ult, text="Últimas empresas", font=fonte(15, "bold"), text_color=COR["texto"],
                     anchor="w").pack(fill="x", padx=16, pady=(14, 6))
        self.lista_ult = ctk.CTkFrame(ult, fg_color="transparent")
        self.lista_ult.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self._tema_graficos()
        return pg

    def _atualizar_painel(self):
        if not hasattr(self, "kpi") or not self.kpi["sucesso"].winfo_exists():
            return
        r = estatisticas.resumo()
        for st in ("sucesso", "advertencia", "erro"):
            contar(self.kpi[st], 0, r["total"][st])
        contar(self.kpi["hoje"], 0, sum(r["hoje"].values()))
        self.barras.definir(r["por_dia"])
        self.lbl_sim.configure(text=f"Simulações realizadas: {r['simulacoes']}")
        for w in self.lista_ult.winfo_children():
            w.destroy()
        if not r["ultimos"]:
            ctk.CTkLabel(self.lista_ult, text="Nada por aqui ainda.", font=fonte(12),
                         text_color=COR["suave"]).pack(pady=20)
        for reg in r["ultimos"]:
            l = ctk.CTkFrame(self.lista_ult, fg_color=COR["fundo"], corner_radius=10)
            l.pack(fill="x", pady=3)
            st = reg.get("status", "erro")
            ctk.CTkLabel(l, text=STATUS_ICONE.get(st, "?"), width=22, height=22, corner_radius=11,
                         fg_color=COR.get(st, COR["erro"]), text_color="#ffffff",
                         font=fonte(11, "bold")).pack(side="left", padx=8, pady=6)
            sim = " · simulação" if reg.get("simulacao") else ""
            ctk.CTkLabel(l, text=f"Empresa {reg.get('empresa')}{sim}\n{reg.get('quando', '')[11:16]} · "
                         f"{reg.get('rotina', '')[:28]}", font=fonte(11), text_color=COR["texto"],
                         justify="left", anchor="w").pack(side="left", fill="x")

    # ------------------------------ página Computadores ------------------------------
    def _pagina_computadores(self):
        pg = ctk.CTkFrame(self.conteudo, fg_color="transparent")
        corpo = ctk.CTkFrame(pg, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=26, pady=(22, 6))
        topo = ctk.CTkFrame(corpo, fg_color="transparent")
        topo.pack(fill="x")
        self._titulo(topo, "Computadores", "O que cada computador com o Orbi está fazendo agora "
                     "(atualiza sozinho a cada 15 s).")
        self.lbl_comp_hora = ctk.CTkLabel(topo, text="", font=fonte(11), text_color=COR["suave"])
        self.lbl_comp_hora.pack(anchor="e")
        self.grade_comp = ctk.CTkScrollableFrame(corpo, fg_color="transparent")
        self.grade_comp.pack(fill="both", expand=True, pady=(6, 0))
        self.grade_comp.columnconfigure((0, 1), weight=1, uniform="pc")
        return pg

    def _atualizar_computadores(self):
        if not hasattr(self, "grade_comp") or not self.grade_comp.winfo_exists():
            return
        if self.pagina_atual != "computadores":
            return

        def trabalho():
            try:
                dados = status_pc.ler_todos()
            except Exception as e:      # noqa: BLE001
                dados = e
            self.fila.put(("chamar", lambda: self._mostrar_computadores(dados)))
        self._em_thread(trabalho)
        if getattr(self, "_comp_after", None):
            self.root.after_cancel(self._comp_after)
        self._comp_after = self.root.after(15000, self._atualizar_computadores)

    def _mostrar_computadores(self, dados):
        if not self.grade_comp.winfo_exists():
            return
        for w in self.grade_comp.winfo_children():
            w.destroy()
        self.lbl_comp_hora.configure(text=f"Atualizado às {dt.datetime.now():%H:%M:%S}")
        if isinstance(dados, Exception) or not dados:
            msg = (f"Não consegui ler a pasta do servidor ({dados})." if isinstance(dados, Exception)
                   else "Nenhum computador enviou a situação ainda (precisa estar no Orbi 0.18 ou mais novo "
                        "e com acesso ao Z:\\Orbi).")
            ctk.CTkLabel(self.grade_comp, text=msg, font=fonte(12), text_color=COR["suave"],
                         wraplength=600).grid(row=0, column=0, columnspan=2, pady=30)
            return
        for k, (pc, d, online) in enumerate(dados):
            c = self._cartao(self.grade_comp)
            c.grid(row=k // 2, column=k % 2, sticky="nsew", padx=(0 if k % 2 == 0 else 8, 0), pady=(0, 10))
            rodando = online and d.get("estado") == "rodando"
            cor_est = COR["azul"] if rodando else (COR["sucesso"] if online else COR["suave"])
            est = "Rodando" if rodando else ("Parado" if online else "Sem sinal")
            cab = ctk.CTkFrame(c, fg_color="transparent")
            cab.pack(fill="x", padx=16, pady=(12, 2))
            ctk.CTkLabel(cab, text=pc, font=fonte(15, "bold"), text_color=COR["texto"]).pack(side="left")
            ctk.CTkLabel(cab, text=f" {est} ", font=fonte(11, "bold"), text_color="#ffffff", fg_color=cor_est,
                         corner_radius=8).pack(side="right")
            sub = f"v{d.get('versao', '?')} · {d.get('usuario', '')}"
            if not online and d.get("atualizado"):
                sub += f" · último sinal {d['atualizado'][8:10]}/{d['atualizado'][5:7]} {d['atualizado'][11:16]}"
            ctk.CTkLabel(c, text=sub, font=fonte(11), text_color=COR["suave"], anchor="w").pack(fill="x", padx=16)
            if rodando:
                n, i = d.get("n") or 0, d.get("i") or 0
                txt = (f"{d.get('rotina', '')}{' · SIMULAÇÃO' if d.get('simular') else ''}"
                       + (f" · agenda \"{d['agendamento']}\"" if d.get("agendamento") else ""))
                ctk.CTkLabel(c, text=txt, font=fonte(12, "bold"), text_color=COR["texto"], anchor="w",
                             wraplength=420, justify="left").pack(fill="x", padx=16, pady=(8, 0))
                emp = f"Empresa {d.get('empresa', '')} {d.get('nome', '')}".strip()
                ctk.CTkLabel(c, text=f"{emp} — {i} de {n}" if n else emp, font=fonte(12), text_color=COR["texto"],
                             anchor="w", wraplength=420, justify="left").pack(fill="x", padx=16)
                barra = ctk.CTkProgressBar(c, height=8, progress_color=COR["azul"])
                barra.pack(fill="x", padx=16, pady=(6, 0))
                barra.set(max(0.0, min(1.0, (i - 1) / n)) if n else 0)
                etapa = re.sub(r"^\d\d:\d\d:\d\d\s+", "", d.get("etapa", "")).strip()
                ctk.CTkLabel(c, text=etapa[:160], font=fonte(11), text_color=COR["suave"], anchor="w",
                             wraplength=420, justify="left").pack(fill="x", padx=16, pady=(4, 0))
            self._botoes_pc(c, pc, d, rodando, padx=16, pady=(8, 0))
            ult = d.get("ultimos") or []
            if ult:
                ctk.CTkLabel(c, text="Últimas empresas", font=fonte(12, "bold"), text_color=COR["texto"],
                             anchor="w").pack(fill="x", padx=16, pady=(10, 2))
            for r in ult[:6]:
                l = ctk.CTkFrame(c, fg_color=COR["fundo"], corner_radius=8)
                l.pack(fill="x", padx=12, pady=2)
                st = r.get("status", "erro")
                ctk.CTkLabel(l, text=STATUS_ICONE.get(st, "?"), width=20, height=20, corner_radius=10,
                             fg_color=COR.get(st, COR["erro"]), text_color="#ffffff",
                             font=fonte(10, "bold")).pack(side="left", padx=6, pady=4)
                ctk.CTkLabel(l, text=f"{r.get('quando', '')[11:16]}  {r.get('empresa')}  {r.get('texto', '')[:90]}",
                             font=fonte(11), text_color=COR["texto"], anchor="w", wraplength=380,
                             justify="left").pack(side="left", fill="x", padx=(0, 6))
            ctk.CTkFrame(c, height=8, fg_color="transparent").pack()

    def _botoes_pc(self, master, pc, d, rodando, **pack):
        """Parar à distância e foto do último erro (cartões dos computadores). Sem botões, não cria nada."""
        peq = dict(height=30, corner_radius=8, font=fonte(12))
        erro = next((r for r in (d.get("ultimos") or []) if r.get("status") == "erro" and r.get("foto")), None)
        if not erro and not rodando:
            return
        master = ctk.CTkFrame(master, fg_color="transparent", height=30)
        master.pack(fill="x", **pack)
        if erro:
            ctk.CTkButton(master, text="Foto do erro", fg_color=COR["azul_fundo"],
                          text_color=COR["azul"], hover_color=COR["trilho"],
                          command=lambda: self.ver_foto_pc(pc, erro.get("foto")), **peq).pack(side="left", padx=(0, 6))
        if rodando:
            ctk.CTkButton(master, text="Parar", width=64, fg_color="transparent", border_width=1,
                          border_color=COR["erro"], text_color=COR["erro_texto"], hover_color=COR["erro_fundo"],
                          command=lambda: self.parar_remoto(pc, d), **peq).pack(side="left")

    def cartao_pc_compacto(self, master, pc, d, online):
        rodando = online and d.get("estado") == "rodando"
        erro_rec = next((r for r in (d.get("ultimos") or [])[:1] if r.get("status") == "erro"), None)
        c = ctk.CTkFrame(master, fg_color=COR["caixa"], corner_radius=10, border_width=1,
                         border_color=COR["erro"] if (rodando and erro_rec) else COR["borda"])
        c.pack(fill="x", pady=4, padx=4)
        cab = ctk.CTkFrame(c, fg_color="transparent")
        cab.pack(fill="x", padx=10, pady=(8, 0))
        corx = COR["azul"] if rodando else (COR["sucesso"] if online else COR["suave"])
        ctk.CTkLabel(cab, text="●", font=fonte(12), text_color=corx).pack(side="left")
        ctk.CTkLabel(cab, text=pc[:18], font=fonte(12, "bold"), text_color=COR["texto"]).pack(side="left", padx=4)
        est = "rodando" if rodando else ("livre" if online else "sem sinal")
        ctk.CTkLabel(cab, text=est, font=fonte(11), text_color=COR["suave"]).pack(side="right")
        if rodando:
            n, i = d.get("n") or 0, d.get("i") or 0
            ctk.CTkLabel(c, text=f"{d.get('rotina', '')[:30]} · {d.get('empresa', '')} · {i}/{n}", font=fonte(11),
                         text_color=COR["suave"], anchor="w", wraplength=220, justify="left").pack(fill="x", padx=10)
            barra = ctk.CTkProgressBar(c, height=6, progress_color=COR["azul"])
            barra.pack(fill="x", padx=10, pady=(4, 0))
            barra.set(max(0.0, min(1.0, (i - 1) / n)) if n else 0)
        self._botoes_pc(c, pc, d, rodando, padx=10, pady=(6, 0))
        ctk.CTkFrame(c, fg_color="transparent", height=8).pack()

    def parar_remoto(self, pc, d):
        if not messagebox.askyesno("Orbi", f"Parar a rodada de \"{d.get('rotina', '')}\" no computador {pc}?\n\n"
                                   "Ele termina com segurança o passo atual e para (como o botão Parar)."):
            return
        por = getattr(self.usuario, "email", "") if self.usuario else ""

        def trabalho():
            try:
                comandos.enviar_parar(pc, por)
                self.fila.put(("status", f"Pedido de parar enviado para {pc} (ele confere a cada 5 s)."))
            except Exception as e:      # noqa: BLE001
                self.fila.put(("aviso", f"Não consegui mandar o pedido de parar para {pc}:\n{e}"))
        self._em_thread(trabalho)

    def ver_foto_pc(self, pc, nome):
        caminho = comandos.foto_central(pc, nome)
        if not caminho:
            messagebox.showinfo("Orbi", "A foto ainda não chegou à pasta do servidor (ou foi apagada).")
            return
        self._abrir_foto(caminho)

    # ------------------------------ página Calibrar ------------------------------
    def _pagina_calibrar(self):
        pg = ctk.CTkFrame(self.conteudo, fg_color="transparent")
        corpo = ctk.CTkFrame(pg, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=26, pady=(22, 6))
        self._titulo(corpo, "Calibrar", "Use quando o Domínio mudar de tela ou de resolução.")
        c = self._cartao(corpo)
        c.pack(fill="both", expand=True)
        botoes = ctk.CTkFrame(c, fg_color="transparent")
        botoes.pack(fill="x", padx=18, pady=(16, 8))
        for texto, cmd in [("Testar leituras (5 s)", lambda: self._em_thread(self._calibrar)),
                           ("Posição do mouse (3 s)", lambda: self._em_thread(self._posicao)),
                           ("Abrir configuração", lambda: self._abrir(cfgmod.ARQUIVO, criar=True)),
                           ("Abrir pasta de logs", lambda: self._abrir(cfgmod.PASTA_LOGS)),
                           ("Recarregar configuração", self._recarregar)]:
            ctk.CTkButton(botoes, text=texto, height=36, corner_radius=10, font=fonte(12),
                          fg_color=COR["azul"], hover_color=COR["azul_hover"], command=cmd).pack(side="left", padx=(0, 8))
        self.txt_cal = ctk.CTkTextbox(c, corner_radius=10, font=("Consolas", 11), border_width=1,
                                      border_color=COR["borda"], state="disabled", fg_color=COR["caixa"], text_color=COR["texto"])
        self.txt_cal.pack(fill="both", expand=True, padx=18, pady=(4, 18))
        return pg

    # ------------------------------ tema ------------------------------
    def _trocar_tema(self):
        escuro = self.var_escuro.get()
        ctk.set_appearance_mode("dark" if escuro else "light")
        self.cfg["tema"] = "escuro" if escuro else "claro"
        cfgmod.salvar(self.cfg)
        self.root.after(30, self._tema_graficos)

    def _tema_graficos(self):
        fundo = cor("cartao", self.escuro)
        if self.pag_emp and self.pag_emp.pg.winfo_exists():
            self.pag_emp.tema()
        if self.pag_ag and self.pag_ag.pg.winfo_exists():
            self.pag_ag.atualizar()
        for g in (getattr(self, "anel", None), getattr(self, "barras", None), getattr(self, "lt", None),
                  getattr(self, "pag_mes", None) and self.pag_mes.grade):
            try:
                if g and g.c.winfo_exists():
                    g.tema(self.escuro, fundo)
            except tk.TclError:
                pass

    # ------------------------------ fila de mensagens ------------------------------
    def _drenar(self):
        self._ultimo_drenar = time.time()
        while True:
            try:
                alvo, msg = self.fila.get_nowait()
            except queue.Empty:
                break
            try:
                if alvo == "log_tela":
                    self._escrever("log", msg, arquivo=False)
                elif alvo == "login_ok":
                    self._login_ok(*msg)
                elif alvo == "login_erro":
                    self._login_erro(msg)
                elif alvo == "status":
                    if hasattr(self, "lbl_status") and self.lbl_status.winfo_exists():
                        self.lbl_status.configure(text=msg)
                elif alvo == "progresso":
                    self._progresso(*msg)
                elif alvo == "resultado":
                    self._contar_resultado(msg)
                elif alvo == "fim":
                    self._fim()
                elif alvo == "etapa":
                    self._etapa_evento(*msg)
                elif alvo == "empresa_fim":
                    self._empresa_fim(msg)
                elif alvo == "checagem":
                    self.exec_pulos = dict(msg)
                    for c, m in msg.items():
                        self.lt.pular_checagem(c, m)
                elif alvo == "desfazer":
                    self._desfazer_empresa(msg)
                elif alvo == "chamar":
                    msg()
                elif alvo == "parar_remoto":
                    self._parar_remoto(msg)
                elif alvo == "retomar":
                    self._mostrar_retomar()
                elif alvo == "empresas":
                    self._empresas_chegaram(*msg)
                elif alvo == "agenda":
                    self._agenda_chegou(*msg)
                elif alvo == "aviso":
                    messagebox.showwarning("Orbi", msg)
                elif alvo == "mostrar":
                    self.mostrar_janela()
                elif alvo == "sair":
                    self._sair_de_vez()
                elif alvo == "selecoes":
                    self._selecoes_chegaram(*msg)
                elif alvo == "selecao_salva":
                    if msg[0] and self.pag_emp:
                        self.pag_emp.salvou(*msg)
                    self.carregar_empresas()
                elif alvo == "selecao_erro":
                    if self.pag_emp:
                        self.pag_emp.erro_salvar(msg)
                elif alvo == "janela":
                    if self.oculto:
                        pass
                    elif msg == "minimizar":
                        self.root.iconify()
                    else:
                        self.root.deiconify()
                        self.root.lift()
                else:
                    self._escrever(alvo, msg)
            except Exception:
                self._erro_interface(*sys.exc_info())
        self.root.after(60, self._drenar)

    def _escrever(self, alvo, msg, arquivo=True):
        if alvo == "log" and self.rodando and getattr(self, "lbl_agora_etapa", None) is not None:
            try:
                limpo = re.sub(r"^\d\d:\d\d:\d\d\s+", "", msg).strip(" ->▸")
                if limpo and not limpo.startswith(("Empresa ", "===")):
                    self.lbl_agora_etapa.configure(text=limpo[:180])
            except tk.TclError:
                pass
        w = getattr(self, "txt_cal" if alvo == "cal" else "txt_log", None)
        try:
            if w is not None and w.winfo_exists():
                w.configure(state="normal")
                w.insert("end", msg + "\n")
                w.see("end")
                w.configure(state="disabled")
        except tk.TclError:
            pass
        if arquivo:
            self._gravar_log(msg)

    _trava_log = threading.Lock()

    def _gravar_log(self, msg):
        with self._trava_log:
            try:
                cfgmod.PASTA_LOGS.mkdir(parents=True, exist_ok=True)
                with open(cfgmod.PASTA_LOGS / f"orbi_{dt.date.today():%Y%m%d}.log", "a", encoding="utf-8") as arq:
                    arq.write(msg + "\n")
            except OSError:
                pass
        central.linha(f"orbi_{dt.date.today():%Y%m%d}.log", msg)

    def _abrir(self, caminho, criar=False):
        if criar:
            if not caminho.exists():
                cfgmod.salvar(self.cfg)
        else:
            caminho.mkdir(parents=True, exist_ok=True)
        os.startfile(str(caminho))

    def _recarregar(self):
        self.cfg = cfgmod.carregar()
        self.log("Configuração recarregada.", "cal")

    # ------------------------------ executar ------------------------------
    def iniciar(self):
        if self.rodando:
            return
        rot = self._rotina()
        if not rot or not self.usuario or rot.departamento not in self.usuario.departamentos():
            messagebox.showwarning("Orbi", "Escolha uma rotina liberada para o seu usuário.")
            return
        escolhidas = self._empresas_escolhidas()
        empresas = [c for c, _ in escolhidas]
        self.nomes_exec = dict(escolhidas)
        if rot.pede_empresas and not empresas:
            messagebox.showwarning("Orbi", "Informe ao menos um código de empresa (ou escolha uma seleção com empresas).")
            return
        competencia = None
        if rot.usa_competencia:
            ci, cf = self._ler_competencia(self.var_comp_ini.get()), self._ler_competencia(self.var_comp_fim.get())
            if not ci or not cf or ci > cf:
                messagebox.showwarning("Orbi", "Informe a competência inicial e final no formato MM/AAAA "
                                               "(a inicial não pode ser depois da final).")
                return
            competencia = (ci, cf)
        if getattr(rot, "usa_periodo", False):
            try:
                ini = dt.datetime.strptime(self.var_per_ini.get().strip(), "%d/%m/%Y").date()
                fim = dt.datetime.strptime(self.var_per_fim.get().strip(), "%d/%m/%Y").date()
            except ValueError:
                messagebox.showwarning("Orbi", "Período inválido. Use dd/mm/aaaa, por exemplo 01/10/2026 e 31/10/2026.")
                return
            if fim < ini:
                messagebox.showwarning("Orbi", "A data final do período é antes da inicial.")
                return
            rot.periodo = (ini, fim)
            self.cfg["periodo_ini"], self.cfg["periodo_fim"] = self.var_per_ini.get().strip(), self.var_per_fim.get().strip()
        if rot.usa_pasta_xml:
            pasta = self.var_pasta_xml.get().strip()
            if not Path(pasta).is_dir():
                messagebox.showwarning("Orbi", f"A pasta dos XML não existe:\n{pasta}")
                return
            rot.pasta_base = pasta
            self.cfg["pasta_xml"] = pasta
        if any(not e.isdigit() for e in empresas):
            messagebox.showwarning("Orbi", "Use só códigos numéricos de empresa.")
            return
        simular = self.var_simular.get()
        faltam = [r for r in rot.precisa_regioes if not self.cfg["regioes"].get(r)]
        if not simular and faltam:
            messagebox.showwarning("Orbi", "Antes de gerar de verdade é preciso calibrar: " + ", ".join(faltam) + ".")
            return
        origem = (f"seleção \"{self.var_sel.get()}\"" if self.var_fonte.get() == "Seleção salva" else "códigos digitados")
        comp_txt = (f"\nCompetência: {competencia[0][1]:02d}/{competencia[0][0]} a {competencia[1][1]:02d}/{competencia[1][0]}"
                    if competencia else "")
        if not simular:
            amostra = "\n".join(f"  {c} {self.nomes_exec.get(c, '')[:40]}" for c in empresas[:8])
            mais = f"\n  … e mais {len(empresas) - 8}" if len(empresas) > 8 else ""
            alerta = rot.aviso_antes(dt.datetime.now())
            if alerta:
                comp_txt += f"\n\n⚠ {alerta}"
            if not messagebox.askyesno(
                    "Orbi — GERAÇÃO REAL",
                    f"{rot.nome}\nEmpresas ({origem}): {len(empresas)}\n\n{amostra}{mais}{comp_txt}\n\nIniciar a GERAÇÃO REAL?",
                    icon="warning"):
                return
            if len(empresas) > 20 and not messagebox.askyesno(
                    "Orbi — confirme de novo",
                    f"São {len(empresas)} empresas em GERAÇÃO REAL.\n\nTem certeza de que são todas estas?",
                    icon="warning", default="no"):
                return
        rot.competencia = competencia

        self.cfg["ultima_rotina"] = rot.id
        if self.var_fonte.get() == "Códigos":
            self.cfg["ultimas_empresas"] = " ".join(empresas)
        self.cfg["fonte_empresas"] = self.var_fonte.get()
        self.cfg["ultima_selecao"] = self.var_sel.get()
        if competencia:
            self.cfg["comp_ini"], self.cfg["comp_fim"] = self.var_comp_ini.get().strip(), self.var_comp_fim.get().strip()
        self._guardar_ultima()
        cfgmod.salvar(self.cfg)
        self.agendamento_atual = None
        self._comecar(rot, empresas, simular)

    def _executar_seguro(self, rot, empresas, simular):
        try:
            self._executar(rot, empresas, simular)
        except Exception as e:
            import traceback
            self.log(f"!! Erro inesperado: {type(e).__name__}: {e}")
            self.log(traceback.format_exc())
            self.fila.put(("fim", ""))

    def _executar(self, rot, empresas, simular):
        t = Tela(self.cfg, self.log, self.parar)
        self._tela_atual = t
        resultados = []
        email = self.usuario.email
        ag = self.agendamento_atual
        # resumo por e-mail: quem criou o agendamento (na Agenda) ou quem iniciou a rotina
        para = ((ag or {}).get("criadoPorEmail") or email or "").lower()
        status_pc.atualizar(forcar=True, estado="rodando", rotina=rot.nome, simular=bool(simular), usuario=email,
                            agendamento=(ag or {}).get("nome", ""), i=0, n=len(empresas), empresa="", nome="",
                            inicio=dt.datetime.now().isoformat(timespec="seconds"), versao=VERSAO, etapa="começando")
        self.log(f"=== {rot.nome} | {len(empresas)} empresa(s) | {'SIMULAÇÃO' if simular else 'GERAÇÃO REAL'}"
                 f" | usuário: {email}")
        if rot.competencia:
            (a1, m1), (a2, m2) = rot.competencia
            self.log(f"Competência: {m1:02d}/{a1} a {m2:02d}/{a2}")
        pulos = {}
        if hasattr(rot, "checagem"):
            try:
                manter, pulos = rot.checagem(empresas)
            except Exception as e:
                manter, pulos = empresas, {}
                self.log(f"(checagem prévia falhou: {e}; sigo com todas)")
            self.log(f"Checagem prévia: {len(manter)} de {len(empresas)} empresa(s) têm algo a fazer; "
                     f"{len(pulos)} pulada(s) sem abrir o Domínio.")
            if pulos:
                self.fila.put(("checagem", dict(pulos)))
            empresas = manter
            self.total_exec = max(1, len(empresas))
        if rot.usa_dominio and empresas:
            self.log("Começando em 3 s — deixe o Escrita Fiscal aberto e não mexa no mouse.")
            self.fila.put(("janela", "minimizar"))

        def registrar(cod, status, texto, foto=None, ini=None):
            dur = time.time() - ini if ini else None
            self.fila.put(("resultado", (cod, status)))
            self.fila.put(("empresa_fim", {"cod": cod, "status": status, "texto": str(texto),
                                           "foto": str(foto) if foto else "", "dur": dur}))
            try:
                estatisticas.registrar(email, rot.nome, cod, status, texto, simular, para=para, dur=dur)
            except OSError:
                pass
            try:
                status_pc.resultado(cod, getattr(self, "nomes_exec", {}).get(cod, ""), status,
                                    ("[simulação] " if simular else "") + str(texto),
                                    foto=Path(foto).name if foto else "")
            except Exception:       # noqa: BLE001
                pass

        try:
            if rot.usa_dominio and empresas:
                t.dormir(3)
                t.conferir_resolucao()
            pula_sempre = getattr(rot, "pula_em_erro", False)

            def fazer(i, n, cod, rotulo=""):
                """Uma empresa. Devolve 'ok', 'erro' (vale tentar de novo), 'erro_dados' (não adianta) ou
                'parar' (problema que vale para todas)."""
                nome = getattr(self, "nomes_exec", {}).get(cod, "")
                if rotulo:
                    resultados[:] = [r for r in resultados if r.empresa != cod]
                    self.fila.put(("desfazer", cod))
                self.log(f"Empresa {cod}{' ' + nome if nome else ''}{rotulo} ({i}/{n})")
                self.fila.put(("progresso", (i, n, cod)))
                if rot.id != "sequencia":
                    self.fila.put(("etapa", (cod, rot.id, "rodando", "")))
                status_pc.atualizar(forcar=True, i=i, n=n, empresa=cod, nome=nome)
                t.avisos = []
                ini = time.time()
                try:
                    t.nome_esperado = nome
                    res = rot.executar_empresa(t, cod, simular)
                    st = "advertencia" if t.avisos else "sucesso"
                    texto = res + (f" (avisos: {'; '.join(t.avisos)})" if t.avisos else "")
                    resultados.append(Resultado(cod, texto))
                    self.log(f"  -> {res}")
                    registrar(cod, st, texto, ini=ini)
                    return "ok"
                except Cancelado:
                    raise
                except PararRodada as e:
                    # vale para todas as empresas (ex.: Receita bloqueando robôs): para a rodada inteira
                    img = t.foto(f"parada_{cod}")
                    resultados.append(Resultado(cod, f"PARADO: {e} (tela salva: {img.name})", False))
                    self.log(f"!! PAREI A RODADA: {e}")
                    registrar(cod, "erro", str(e), img, ini)
                    try:
                        rot.depois_do_erro(t)
                    except Exception:       # noqa: BLE001
                        pass
                    return "parar"
                except Exception as e:
                    if type(e).__name__ == "FailSafeException":
                        raise
                    if not pula_sempre and not isinstance(e, Parar):
                        raise
                    # erro numa empresa: anota, tira a foto, limpa a tela e segue para a próxima
                    img = t.foto(f"pulada_{cod}")
                    motivo = str(e) if isinstance(e, Parar) else f"{type(e).__name__}: {e}"
                    rot_txt = "PULADA" if isinstance(e, Pular) else "NÃO FEITA"
                    resultados.append(Resultado(cod, f"{rot_txt}: {motivo} (tela salva: {img.name})", False))
                    self.log(f"  !! {rot_txt} (sigo para a próxima): {motivo}")
                    registrar(cod, "erro", motivo, img, ini)
                    try:
                        rot.depois_do_erro(t)
                        if rot.usa_dominio:
                            from . import dominio
                            dominio.limpar_tela(t)     # aviso de OK esquecido não trava a próxima empresa
                    except Cancelado:
                        raise
                    except Exception as e2:      # noqa: BLE001 — limpeza é só tentativa
                        self.log(f"  (limpeza depois do erro falhou: {e2})")
                    b = motivo.lower()
                    if any(k in b for k in ERROS_DE_DADOS):
                        return "erro_dados"
                    return "erro"

            seguidas, recuperacoes, retentar, parou = 0, 0, [], False
            for i, cod in enumerate(empresas, 1):
                r = fazer(i, len(empresas), cod)
                if r == "parar":
                    parou = True
                    break
                if r in ("erro", "erro_dados"):
                    if r == "erro" and not pula_sempre:
                        retentar.append(cod)
                    seguidas += 1
                    if seguidas >= 3 and not pula_sempre:
                        if recuperacoes < 3 and self._recuperar_tela(t, rot):
                            recuperacoes += 1
                            seguidas = 0
                            self.log("  3 erros seguidos: limpei a tela do Domínio e sigo")
                            continue
                        self.log("!! 3 empresas seguidas com erro e não consegui deixar o Domínio pronto — parei "
                                 "(o Domínio pode ter fechado ou travado).")
                        parou = True
                        break
                else:
                    seguidas = 0
            # 2ª tentativa automática: a maioria dos erros é passageira (tela lenta, aviso esquecido)
            limite = max(5, len(empresas) * 3 // 10)
            if not parou and retentar and len(retentar) <= limite and not self.parar.is_set():
                self.log(f"=== 2ª tentativa automática em {len(retentar)} empresa(s) com erro: "
                         f"{' '.join(retentar)}")
                if rot.usa_dominio:
                    self._recuperar_tela(t, rot)
                for j, cod in enumerate(retentar, 1):
                    if fazer(j, len(retentar), cod, " · 2ª tentativa") == "parar":
                        break
            elif retentar and len(retentar) > limite:
                self.log(f"(sem 2ª tentativa: {len(retentar)} empresas com erro é muito — vale conferir o Domínio)")
        except Cancelado:
            self.log("Interrompido pelo botão Parar.")
        except Parar as e:
            self.log(f"!! PARADO: {e}")
        except Exception as e:
            if type(e).__name__ == "FailSafeException":
                self.log("Interrompido: mouse no canto da tela.")
            else:
                import traceback
                self.log(f"!! Erro inesperado: {type(e).__name__}: {e}")
                self.log(traceback.format_exc())
        try:
            rot.ao_terminar(resultados, dict(getattr(self, "nomes_exec", {}) or {}), simular, self.log)
        except Exception as e:      # noqa: BLE001
            self.log(f"(não consegui gravar o resumo final da rotina: {e})")
        feitas = {r.empresa for r in resultados}
        # memória para continuar: as que não foram feitas (a que parou entra de novo); Agenda não usa
        ok = {r.empresa for r in resultados if not r.texto.startswith("PARADO")}
        pendentes = [c for c in empresas if c not in ok]
        if self.agendamento_atual is None:
            if pendentes and len(pendentes) < len(empresas) + 1:
                per = getattr(rot, "periodo", None)
                retomar.salvar({
                    "rotina": rot.id, "nome_rotina": rot.nome, "pendentes": pendentes, "total": len(empresas),
                    "nomes": {c: getattr(self, "nomes_exec", {}).get(c, "") for c in pendentes},
                    "simular": simular, "competencia": rot.competencia,
                    "periodo": [per[0].isoformat(), per[1].isoformat()] if per else None,
                    "pasta_base": getattr(rot, "pasta_base", ""),
                    "motivo": next((r.texto for r in resultados if r.texto.startswith("PARADO")), "interrompida")[:200]})
            else:
                retomar.limpar()
            self.fila.put(("retomar", ""))
        linhas = [f"{r.empresa}: {r.texto}" for r in resultados]
        linhas += [f"{c}: pulada na checagem — {m}" for c, m in pulos.items()]
        linhas += [f"{c}: não processada" for c in empresas if c not in feitas]
        rel = cfgmod.PASTA_LOGS / f"relatorio_{dt.datetime.now():%Y%m%d_%H%M%S}.txt"
        self._ultimo_relatorio = rel
        try:
            rel.parent.mkdir(parents=True, exist_ok=True)
            rel.write_text(f"{rot.nome} — {'simulação' if simular else 'geração real'} — usuário: {email}\n"
                           + "\n".join(linhas), encoding="utf-8")
            central.copiar(rel)
        except OSError:
            pass
        self.log("===== RELATÓRIO =====")
        for l in linhas:
            self.log(l)
        status_pc.atualizar(forcar=True, estado="parado", empresa="", nome="", i=0, n=0,
                            fim=dt.datetime.now().isoformat(timespec="seconds"),
                            etapa=f"terminou: {rot.nome} ({len(resultados)} empresa(s))")
        self.fila.put(("fim", ""))

    # ------------------------------ continuar de onde parou ------------------------------
    def _descartar_retomar(self):
        retomar.limpar()
        self._mostrar_retomar()

    def _continuar_retomar(self):
        e = retomar.carregar()
        if not e or self.rodando:
            return
        rot = next((r for r in ROTINAS if r.id == e["rotina"]), None)
        if rot is None:
            messagebox.showwarning("Orbi", "Essa rotina não existe mais nesta versão do Orbi.")
            return
        if rot.usa_competencia:
            comp = e.get("competencia")
            if comp:
                rot.competencia = (tuple(comp[0]), tuple(comp[1]))
            else:
                a, b = self._competencia_padrao()
                rot.competencia = (self._ler_competencia(a), self._ler_competencia(b))
        if getattr(rot, "usa_periodo", False):
            p = e.get("periodo")
            rot.periodo = (dt.date.fromisoformat(p[0]), dt.date.fromisoformat(p[1])) if p else None
        if rot.usa_pasta_xml:
            rot.pasta_base = e.get("pasta_base") or self.cfg.get("pasta_xml") or self._pasta_xml_padrao()
        simular = bool(e.get("simular"))
        if not messagebox.askyesno("Orbi", f"Continuar \"{rot.nome}\" a partir da empresa {e['pendentes'][0]}?\n\n"
                                   f"{len(e['pendentes'])} empresa(s) — "
                                   + ("SIMULAÇÃO" if simular else "GERAÇÃO REAL") + "."):
            return
        self.nomes_exec = dict(e.get("nomes") or {})
        self.fr_retomar.pack_forget()
        self.log(f"Continuando \"{rot.nome}\" de onde parou ({len(e['pendentes'])} empresa(s)).")
        self._comecar(rot, list(e["pendentes"]), simular)

    # ------------------------------ calibração ------------------------------
    def _calibrar(self):
        import pyautogui
        log = lambda m: self.log(m, "cal")
        log("Testando leituras em 5 s...")
        t = Tela(self.cfg, log)
        self.fila.put(("janela", "minimizar"))
        time.sleep(5)
        try:
            log(f"Resolução: {list(pyautogui.size())} (esperada {self.cfg['resolucao']})")
            for nome, reg in self.cfg["regioes"].items():
                if not reg:
                    log(f"  {nome}: (não calibrada)")
                    continue
                pyautogui.screenshot(str(cfgmod.PASTA_LOGS / f"calib_{nome}.png"), region=tuple(reg))
                log(f"  {nome}: '{t.ler(nome)}'")
            log(f"  caixa 'sem parcelas': {t.escuros('caixa_sem_parcelas')} pixels escuros "
                f"(marcada se >= {self.cfg['limiar_caixa']})")
            log(f"  tela inteira salva: {t.foto('calib_tela').name}")
        except Exception as e:
            import traceback
            log(f"Erro: {type(e).__name__}: {e}\n{traceback.format_exc()}")
        self.fila.put(("janela", "restaurar"))

    def _posicao(self):
        import pyautogui
        self.log("Posicione o mouse... (3 s)", "cal")
        time.sleep(3)
        self.log(f"Mouse em {list(pyautogui.position())}", "cal")

    # ------------------------------ atualização ------------------------------
    def _checar_atualizacao(self):
        if getattr(self, "_checando_atualizacao", False):
            return
        self._checando_atualizacao = True
        self._ultima_checagem_atualizacao = time.time()
        try:
            self._checar_atualizacao_()
        finally:
            self._checando_atualizacao = False

    def _checar_atualizacao_(self):
        try:
            achou = atualizacao.verificar()
            atualizacao.ERRO = ""
        except Exception as e:
            msg = f"{type(e).__name__}: {e}"[:200]
            if msg != atualizacao.ERRO:            # registra uma vez por erro diferente
                self.log(f"Não consegui verificar se há versão nova: {msg}")
            atualizacao.ERRO = msg
            return
        if not achou:
            return
        versao, url = achou
        while self.rodando:
            time.sleep(5)
        if not atualizacao.eh_executavel():
            self.log(f"Há uma versão nova ({versao}).")
            return
        self.log(f"Atualizando para a versão {versao}...")
        try:
            atualizacao.aplicar(url, lambda m: self.fila.put(("status", f"Atualização: {m}")))
        except Exception as e:
            atualizacao.ERRO = f"ao aplicar {versao}: {type(e).__name__}: {e}"[:200]
            self.log(f"Não foi possível atualizar agora: {e}")

    def _vigia(self):
        """Roda numa thread à parte enquanto a rotina roda: anota no registro quando a janela do Orbi
        para de responder ou quando a rotina fica muito tempo sem dar notícia (com foto da tela)."""
        avisou_ui = avisou_rot = 0
        while self.rodando:
            time.sleep(30)
            agora = time.time()
            ui = agora - getattr(self, "_ultimo_drenar", agora)
            if ui > 180 and agora - avisou_ui > 600:
                avisou_ui = agora
                self._gravar_log(f"{dt.datetime.now():%H:%M:%S}  !! a janela do Orbi não responde há {int(ui // 60)} min "
                                 "(a rotina continua; se a janela não voltar, feche e abra o Orbi e use 'Continuar')")
            rotina = agora - getattr(self, "_ultimo_log", agora)
            if rotina > 25 * 60 and agora - avisou_rot > 25 * 60:
                avisou_rot = agora
                nome = ""
                try:
                    t = getattr(self, "_tela_atual", None)
                    nome = t.foto("sem_noticias").name if t else ""
                except Exception:       # noqa: BLE001
                    pass
                self._gravar_log(f"{dt.datetime.now():%H:%M:%S}  !! a rotina está há {int(rotina // 60)} min sem dar "
                                 f"notícia{' — foto da tela: ' + nome if nome else ''}")

    def _recuperar_tela(self, t, rot):
        """Deixa o Domínio pronto de novo (avisos de OK, janelas abertas). True se conseguiu."""
        if not rot.usa_dominio:
            return True
        from . import dominio
        try:
            dominio.limpar_tela(t)
            dominio.trazer_para_frente(t)
            dominio.fechar_janelas_abertas(t)
            return True
        except Cancelado:
            raise
        except Exception as e:      # noqa: BLE001
            self.log(f"  (não consegui limpar a tela do Domínio: {e})")
            return False

    def procurar_atualizacao(self):
        """Botão "Procurar atualização": procura agora; se houver versão nova, baixa, fecha e reabre já
        atualizado (sem esperar os 30 min)."""
        if self.rodando:
            messagebox.showinfo("Orbi", "Há uma rotina rodando. Procure a atualização quando ela terminar.")
            return
        if getattr(self, "_checando_atualizacao", False):
            return
        self._checando_atualizacao = True
        self.bt_atualizar.configure(state="disabled", text="Procurando…")

        def fim(texto=None, aviso=None):
            def f():
                try:
                    self.bt_atualizar.configure(state="normal", text="↻  Procurar atualização")
                except tk.TclError:
                    pass
                if texto:
                    self.lbl_status.configure(text=texto)
                if aviso:
                    messagebox.showinfo("Orbi", aviso)
            self.fila.put(("chamar", f))

        def trabalho():
            try:
                achou = atualizacao.verificar()
            except Exception as e:      # noqa: BLE001
                self._checando_atualizacao = False
                fim(aviso=f"Não consegui procurar a atualização agora:\n{type(e).__name__}: {e}")
                return
            self._ultima_checagem_atualizacao = time.time()
            if not achou:
                self._checando_atualizacao = False
                fim(texto=f"Você já está na versão mais nova ({VERSAO}).",
                    aviso=f"Você já está na versão mais nova (v{VERSAO}).")
                return
            versao, url = achou
            if not atualizacao.eh_executavel():
                self._checando_atualizacao = False
                fim(aviso=f"Há uma versão nova (v{versao}), mas a atualização automática só funciona no Orbi.exe.")
                return
            self.log(f"Atualizando para a versão {versao} (pelo botão Procurar atualização)...")
            self.fila.put(("status", f"Baixando a versão {versao}… o Orbi vai fechar e abrir de novo sozinho."))
            try:
                atualizacao.aplicar(url, lambda m: self.fila.put(("status", f"Atualização {versao}: {m}")))
            except Exception as e:      # noqa: BLE001
                self._checando_atualizacao = False
                atualizacao.ERRO = f"ao aplicar {versao}: {type(e).__name__}: {e}"[:200]
                fim(aviso=f"Não foi possível atualizar para a v{versao}:\n{e}")
        self._em_thread(trabalho)

    def _fechar(self):
        if self.cfg.get("bandeja", True) and self.tray and self.usuario:
            self.ocultar_na_bandeja()
            if not self.cfg.get("_avisou_bandeja"):
                self.cfg["_avisou_bandeja"] = True
                self.notificar("O Orbi continua rodando na bandeja (perto do relógio) para a Agenda.")
            return
        self._sair_de_vez()

    def _sair_de_vez(self):
        if self.rodando and not messagebox.askyesno("Orbi", "Uma rotina está em execução. Parar e fechar?"):
            return
        self.parar.set()
        try:
            self.borda.esconder()
        except Exception:
            pass
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        self.root.destroy()


_MUTEX = []


def _unica_copia():
    """Só uma cópia do Orbi por vez (duas cópias rodariam a Agenda duas vezes). Espera até 10 s porque,
    depois de uma atualização, a cópia antiga ainda pode estar fechando."""
    if not getattr(sys, "frozen", False):
        return True
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW.restype = ctypes.c_void_p
    for _ in range(40):
        h = k32.CreateMutexW(None, False, "Local\\OrbiConaudContabilidade")
        if k32.GetLastError() != 183:          # 183 = já existe
            _MUTEX.append(h)
            return True
        k32.CloseHandle(ctypes.c_void_p(h))
        time.sleep(0.25)
    return False


def main():
    if not _unica_copia():
        r = tk.Tk()
        r.withdraw()
        messagebox.showinfo("Orbi", "O Orbi já está aberto.\n\nProcure o ícone dele perto do relógio "
                                    "(setinha ^ da barra de tarefas) e clique nele para abrir a janela.")
        r.destroy()
        return
    root = ctk.CTk()
    app = App(root)
    app.iniciar_bandeja()
    if "--bandeja" in sys.argv and app.tray:
        app.ocultar_na_bandeja()
    root.mainloop()
