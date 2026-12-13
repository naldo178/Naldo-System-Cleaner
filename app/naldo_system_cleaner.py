#!/usr/bin/env python3
"""Naldo System Cleaner: user-owned cache cleanup, no elevated privileges."""
import os, stat, time, shutil, subprocess, threading, queue, tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path


def naldo_menu_mouse(event):
    import tkinter as tk

    campo = event.widget
    menu = tk.Menu(campo, tearoff=0)

    menu.add_command(
        label="Recortar",
        command=lambda: campo.event_generate("<<Cut>>")
    )
    menu.add_command(
        label="Copiar",
        command=lambda: campo.event_generate("<<Copy>>")
    )
    menu.add_command(
        label="Colar",
        command=lambda: campo.event_generate("<<Paste>>")
    )
    menu.add_separator()
    menu.add_command(
        label="Apagar",
        command=lambda: campo.event_generate("<<Clear>>")
    )

    def selecionar():
        if isinstance(campo, tk.Text):
            campo.tag_add("sel", "1.0", "end-1c")
        else:
            campo.selection_range(0, "end")

    menu.add_command(
        label="Selecionar tudo",
        command=selecionar
    )

    campo.focus_set()

    try:
        menu.tk_popup(event.x_root, event.y_root)
    finally:
        menu.grab_release()

    return "break"


import tkinter as _naldo_tk

_naldo_init_original = _naldo_tk.Tk.__init__

def _naldo_init_mouse(self, *args, **kwargs):
    _naldo_init_original(self, *args, **kwargs)

    for classe in ("Entry", "TEntry", "Text", "TCombobox"):
        self.bind_class(
            classe, "<Button-3>",
            naldo_menu_mouse, add="+"
        )

_naldo_tk.Tk.__init__ = _naldo_init_mouse



HOME = Path.home()
BG='#10232d'; PANEL='#18343e'; FG='#edf6f7'; MUTED='#aec6cd'; GREEN='#28d5b0'
PIX='ebbd9a11-7173-408f-901e-5b467f0c8412'
NAMES=['Cache de aplicativos','Arquivos temporários','Cache dos navegadores','Lixeira']

def human(n):
    for u in ('B','KB','MB','GB','TB'):
        if n < 1000 or u=='TB': return f'{n:.1f} {u}'
        n/=1000

def roots():
    cache=HOME/'.cache'
    browser_names=('mozilla','google-chrome','chromium','microsoft-edge','BraveSoftware','vivaldi','opera')
    browser=[cache/n for n in browser_names]
    # Only recognized browser cache folders; never browser configuration/profile data.
    app=[cache/n for n in ('thumbnails','mesa_shader_cache','mesa_shader_cache_db','fontconfig','pip','pypoetry','gstreamer-1.0','qtshadercache','npm')]
    temp=[HOME/'.local/share/naldo-system-cleaner/tmp', cache/'tmp']
    return [app,temp,browser,[HOME/'.local/share/Trash/files']]

def open_dir(path):
    """Open each path component without following symlinks."""
    path=Path(path)
    fd=os.open('/',os.O_RDONLY|os.O_DIRECTORY)
    try:
        for part in path.parts[1:]:
            new=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            os.close(fd); fd=new
        return fd
    except BaseException:
        os.close(fd); raise

def walk_files(base, cutoff):
    try: fd=open_dir(base)
    except OSError: return
    try:
        dev=os.fstat(fd).st_dev
        for rel,dirs,files,dfd in os.fwalk('.',topdown=True,follow_symlinks=False,dir_fd=fd):
            keep=[]
            for d in dirs:
                try:
                    st=os.stat(d,dir_fd=dfd,follow_symlinks=False)
                    if stat.S_ISDIR(st.st_mode) and st.st_dev==dev and st.st_uid==os.getuid(): keep.append(d)
                except OSError: pass
            dirs[:]=keep
            for f in files:
                try:
                    st=os.stat(f,dir_fd=dfd,follow_symlinks=False)
                    if stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and st.st_dev==dev and st.st_nlink==1 and st.st_mtime<=cutoff:
                        yield (base/rel/f,st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns)
                except OSError: pass
    except OSError: pass
    finally: os.close(fd)

def remove_entry(entry):
    p,dev,ino,size,mtime=entry
    fd=open_dir(p.parent)
    try:
        st=os.stat(p.name,dir_fd=fd,follow_symlinks=False)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_nlink!=1 or (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns)!=(dev,ino,size,mtime): return False
        os.unlink(p.name,dir_fd=fd); return True
    finally: os.close(fd)


def scan(age):
    resultado = [[] for _ in NAMES]
    vistos = set()

    for i, pastas in enumerate(roots()):
        for pasta in pastas:
            for e in walk_files(pasta, float("inf")):
                if i == 3 and e[0].parent != pasta:
                    continue

                chave = (e[1], e[2])

                if chave not in vistos:
                    vistos.add(chave)
                    resultado[i].append(e)

    return resultado


class App:

    def __init__(self, root):
        self.root = root
        self.entries = [[] for _ in NAMES]
        self.age = 0
        self.ready = False
        self.busy = False
        self.q = queue.Queue()

        root.title("Naldo System Cleaner • 2.0 Beta")
        root.configure(bg=BG)
        root.resizable(False, False)

        self.main = tk.Frame(root, bg=BG, padx=14, pady=8)
        self.main.pack(fill="both", expand=True)

        self.sel = [
            tk.BooleanVar(value=i != 3)
            for i in range(4)
        ]

        self.sizes = [
            tk.StringVar(value="—") for _ in NAMES
        ]

        self.total = tk.StringVar(value="—")
        self.disk = tk.StringVar(value="—")
        self.found = tk.StringVar(value="—")

        self.status = tk.StringVar(
            value="Clique em Analisar sistema para começar."
        )

        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Disk.Horizontal.TProgressbar",
            background=GREEN,
            troughcolor=PANEL,
            bordercolor=PANEL
        )

        topo = tk.Frame(self.main, bg=BG)
        topo.pack(fill="x")
        self.banner_img = tk.PhotoImage(master=root, file=str(Path(__file__).resolve().parent / "naldo_cleaner_banner.png"))
        tk.Label(topo, image=self.banner_img, bg=BG, bd=0, highlightthickness=0).pack(side="left")
        self.line()

        resumo = tk.Frame(self.main,bg=BG)
        resumo.pack(fill="x",pady=3)

        for i,(titulo,var) in enumerate([
            ("Espaço disponível",self.disk),
            ("Arquivos removíveis",self.found)
        ]):
            card = tk.Frame(
                resumo,bg=PANEL,padx=12,pady=6
            )
            card.grid(
                row=0,column=i,sticky="nsew",padx=3
            )
            resumo.columnconfigure(i,weight=1)

            tk.Label(
                card,text=titulo,bg=PANEL,fg=MUTED
            ).pack(anchor="w")

            tk.Label(
                card,textvariable=var,bg=PANEL,
                fg=GREEN if i else FG,
                font=("Sans",22,"bold")
            ).pack(anchor="w")

        self.bar = ttk.Progressbar(
            resumo,maximum=100,
            style="Disk.Horizontal.TProgressbar"
        )

        corpo = tk.Frame(self.main,bg=BG)
        corpo.pack(fill="both",expand=True,pady=5)

        corpo.columnconfigure(0,weight=1,uniform="col")
        corpo.columnconfigure(1,weight=1,uniform="col")

        esquerda = tk.Frame(corpo,bg=BG,padx=5)
        esquerda.grid(row=0,column=0,sticky="nsew")

        direita = tk.Frame(
            corpo,bg=PANEL,padx=12,pady=8
        )
        direita.grid(row=0,column=1,sticky="nsew",padx=5)

        self.label(
            esquerda,"LIMPEZA DO SISTEMA",
            GREEN,("Sans",11,"bold")
        ).pack(anchor="w",pady=5)

        for i,nome in enumerate(NAMES):
            linha = tk.Frame(esquerda,bg=BG)
            linha.pack(fill="x",pady=3)

            tk.Checkbutton(
                linha,text=nome,
                variable=self.sel[i],
                command=self.update_total,
                bg=BG,fg=FG,selectcolor=PANEL,
                activebackground=BG,
                activeforeground=FG
            ).pack(side="left")

            tk.Label(
                linha,textvariable=self.sizes[i],
                bg=BG,fg=GREEN
            ).pack(side="right")

        linha = tk.Frame(esquerda,bg=BG)
        linha.pack(fill="x",pady=5)

        self.label(linha,"Total selecionado").pack(side="left")

        tk.Label(
            linha,textvariable=self.total,bg=BG,
            fg=GREEN,font=("Sans",11,"bold")
        ).pack(side="right")

        self.analyze = self.button(
            esquerda,"ANALISAR SISTEMA",
            self.start_scan,"#1a4650"
        )
        self.analyze.pack(fill="x",pady=3,ipady=4)

        self.clean = self.button(
            esquerda,"LIMPAR SELECIONADOS",
            self.start_clean,"#18795e"
        )
        self.clean.pack(fill="x",pady=3,ipady=4)
        self.clean.config(state="disabled")

        tk.Label(
            direita,text="MONITOR DO SISTEMA",
            bg=PANEL,fg=GREEN,
            font=("Sans",11,"bold")
        ).pack(anchor="w",pady=(0,6))

        cpu = tk.StringVar(value="—")
        temp = tk.StringVar(value="—")
        ram = tk.StringVar(value="—")
        swap = tk.StringVar(value="—")
        cache = tk.StringVar(value="—")

        def indicador(nome,var):
            linha = tk.Frame(direita,bg=PANEL)
            linha.pack(fill="x",pady=3)

            tk.Label(
                linha,text=nome,bg=PANEL,fg=MUTED
            ).pack(side="left")

            tk.Label(
                linha,textvariable=var,
                bg=PANEL,fg=GREEN,
                font=("Sans",10,"bold")
            ).pack(side="right")

        indicador("Processador",cpu)

        cpu_bar = ttk.Progressbar(
            direita,maximum=100,
            style="Disk.Horizontal.TProgressbar"
        )
        cpu_bar.pack(fill="x",pady=3)

        indicador("Temperatura",temp)
        indicador("Memória RAM",ram)

        ram_bar = ttk.Progressbar(
            direita,maximum=100,
            style="Disk.Horizontal.TProgressbar"
        )
        ram_bar.pack(fill="x",pady=3)

        indicador("Memória Swap",swap)
        indicador("Memória cache",cache)

        anterior = None

        def atualizar():
            nonlocal anterior

            try:
                d = list(map(int,
                    Path("/proc/stat").read_text()
                    .splitlines()[0].split()[1:9]))

                total = sum(d)
                idle = d[3]+d[4]

                if anterior and total > anterior[0]:
                    pct = 100*(1-(idle-anterior[1])/
                        (total-anterior[0]))

                    pct = max(0,min(100,pct))
                    cpu.set(f"{pct:.1f}%")
                    cpu_bar["value"] = pct

                anterior = (total,idle)

                m = {
                    l.split(":")[0]:int(l.split()[1])*1024
                    for l in Path("/proc/meminfo")
                    .read_text().splitlines()
                    if len(l.split()) >= 3
                    and l.split()[2] == "kB"
                }

                usado = m["MemTotal"]-m["MemAvailable"]
                pct = 100*usado/m["MemTotal"]

                ram.set(f"{pct:.1f}%")
                ram_bar["value"] = pct

                swap.set(human(
                    m.get("SwapTotal",0)-m.get("SwapFree",0)
                ))

                cache.set(human(m.get("Cached",0)))

                temperaturas = []

                for sensor in Path("/sys/class/hwmon").glob("hwmon*"):
                    try:
                        nome = (sensor/"name").read_text().strip()

                        if nome not in (
                            "coretemp","k10temp",
                            "zenpower","cpu_thermal"
                        ):
                            continue

                        for arquivo in sensor.glob("temp*_input"):
                            t = int(arquivo.read_text())/1000
                            if 0 < t < 125:
                                temperaturas.append(t)

                    except (OSError,ValueError):
                        continue

                temp.set(
                    f"{max(temperaturas):.1f} °C"
                    if temperaturas else "Indisponível"
                )

                self.disk_update()

            except Exception:
                cpu.set("Indisponível")

            root.after(1000,atualizar)

        def processos():
            w = self.window("Processos em execução")
            w.geometry("650x440")

            rodape = tk.Frame(w, bg=BG)
            rodape.pack(side="bottom", fill="x", pady=8)

            horario = tk.StringVar(value="Consultando...")

            tabela = tk.Frame(w, bg=BG)
            tabela.pack(fill="both", expand=True, padx=10, pady=8)

            tree = ttk.Treeview(
                tabela,
                columns=("pid","nome","uso","ram"),
                show="headings"
            )

            for c, titulo, largura in [
                ("pid","PID",75),
                ("nome","Programa",230),
                ("uso","Uso RAM",100),
                ("ram","Memória MB",120)
            ]:
                tree.heading(c, text=titulo)
                tree.column(c, width=largura)

            scroll = ttk.Scrollbar(
                tabela, command=tree.yview
            )
            scroll.pack(side="right", fill="y")
            tree.configure(yscrollcommand=scroll.set)
            tree.pack(fill="both", expand=True)

            def listar():
                try:
                    dados = subprocess.check_output(
                        ["ps","-eo","pid,comm,%mem,rss",
                         "--sort=-rss"],
                        text=True, timeout=5
                    )

                    linhas = []
                    for linha in dados.splitlines()[1:41]:
                        partes = linha.split()
                        if len(partes) < 4:
                            continue

                        linhas.append((
                            partes[0],
                            " ".join(partes[1:-2]),
                            partes[-2]+"%",
                            f"{int(partes[-1])/1024:.1f}"
                        ))

                    tree.delete(*tree.get_children())
                    for valores in linhas:
                        tree.insert("", "end", values=valores)

                    horario.set(
                        time.strftime("Atualizado: %H:%M:%S")
                    )

                except Exception as e:
                    horario.set("Erro: "+str(e))

            def automatico():
                listar()
                w.after(2000, automatico)

            self.button(
                rodape,"Atualizar agora",listar
            ).pack(side="left",padx=8)

            tk.Label(
                rodape,textvariable=horario,
                bg=BG,fg=GREEN
            ).pack(side="left",padx=8)

            self.button(
                rodape,"Fechar",w.destroy
            ).pack(side="right",padx=8)

            automatico()

        def otimizar():
            messagebox.showinfo(
                "Otimização de memória",
                "Confira os processos que mais consomem memória. "
                "Feche os aplicativos que não estiver usando. "
                "O Linux administra automaticamente seu cache.",
                parent=root
            )
            processos()

        self.button(
            direita,"OTIMIZAR MEMÓRIA",
            otimizar,"#18795e"
        ).pack(fill="x",pady=8,ipady=3)

        self.line()

        ferramentas = tk.Frame(self.main,bg=BG)
        ferramentas.pack(fill="x")

        for i,(nome,cmd) in enumerate([
            ("Arquivos grandes",self.large),
            ("Desinstalar programas",self.packages),
            ("Processos em execução",processos),
            ("Configurações",self.settings)
        ]):
            self.button(
                ferramentas,nome,cmd
            ).grid(
                row=i//2,column=i%2,
                sticky="ew",padx=3,pady=3,ipady=4
            )
            ferramentas.columnconfigure(i%2,weight=1)

        tk.Label(
            self.main,textvariable=self.status,
            bg=BG,fg=MUTED,font=("Sans",9),
            wraplength=760
        ).pack(pady=3)

        self.line()

        self.label(
            self.main,
            "Desenvolvido por Naldo Silva © 2026",
            MUTED,("Sans",9)
        ).pack()

        root.update_idletasks()

        largura = 800
        altura = max(550,root.winfo_reqheight())

        x = max(0,(root.winfo_screenwidth()-largura)//2)
        y = max(0,(root.winfo_screenheight()-altura-45)//2)

        root.geometry(f"{largura}x{altura}+{x}+{y}")
        root.resizable(False,False)

        atualizar()
        root.after(100,self.events)


        self.coracao_pix = tk.Button(
            self.root,
            text="♥",
            command=self.donate,
            fg="#ff4545",
            bg=BG,
            activebackground=BG,
            activeforeground="#ff4545",
            font=("Sans", 24, "bold"),
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            cursor="hand2"
        )

        self.coracao_pix.place(
            relx=1.0, x=-14, y=12,
            anchor="ne", width=48, height=48
        )

        self.coracao_pix.lift()



    def monitor_integrado(self):
        painel = tk.Frame(self.root, bg=BG, padx=18, pady=12)
        painel.pack(side="right", fill="both", expand=True)

        self.label(
            painel, "MONITOR DO SISTEMA",
            GREEN, ("Sans", 17, "bold")
        ).pack(pady=(5, 12))

        cpu = tk.StringVar(value="Analisando...")
        temp = tk.StringVar(value="—")
        ram = tk.StringVar(value="—")
        swap = tk.StringVar(value="—")
        cache = tk.StringVar(value="—")
        disco = tk.StringVar(value="—")

        def indicador(titulo, var):
            self.label(painel, titulo, MUTED).pack(pady=(6, 0))
            tk.Label(
                painel, textvariable=var,
                bg=BG, fg=GREEN,
                font=("Sans", 14, "bold")
            ).pack()

        indicador("Uso do processador", cpu)

        cpu_bar = ttk.Progressbar(
            painel, maximum=100,
            style="Disk.Horizontal.TProgressbar"
        )
        cpu_bar.pack(fill="x", pady=6)

        indicador("Temperatura do processador", temp)
        indicador("Memória RAM", ram)

        ram_bar = ttk.Progressbar(
            painel, maximum=100,
            style="Disk.Horizontal.TProgressbar"
        )
        ram_bar.pack(fill="x", pady=6)

        indicador("Memória Swap", swap)
        indicador("Memória cache", cache)
        indicador("Armazenamento disponível", disco)

        anterior = None

        def atualizar():
            nonlocal anterior

            try:
                dados = list(map(int,
                    Path("/proc/stat").read_text()
                    .splitlines()[0].split()[1:9]))

                total = sum(dados)
                idle = dados[3] + dados[4]

                if anterior and total > anterior[0]:
                    pct = 100 * (1 -
                        (idle-anterior[1]) /
                        (total-anterior[0]))

                    pct = max(0, min(100, pct))
                    cpu.set(f"{pct:.1f}%")
                    cpu_bar["value"] = pct

                anterior = (total, idle)

                m = {
                    l.split(":")[0]: int(l.split()[1])*1024
                    for l in Path("/proc/meminfo")
                    .read_text().splitlines()
                    if len(l.split()) >= 3
                    and l.split()[2] == "kB"
                }

                usado = m["MemTotal"] - m["MemAvailable"]
                pct = 100 * usado / m["MemTotal"]

                ram.set(
                    f'{human(usado)} / '
                    f'{human(m["MemTotal"])} ({pct:.1f}%)'
                )

                ram_bar["value"] = pct

                swap.set(human(
                    m.get("SwapTotal", 0)
                    - m.get("SwapFree", 0)
                ))

                cache.set(human(m.get("Cached", 0)))
                disco.set(human(shutil.disk_usage(HOME).free))

                temperaturas = []

                for sensor in Path("/sys/class/hwmon").glob("hwmon*"):
                    try:
                        nome = (sensor/"name").read_text().strip()
                        if nome not in (
                            "coretemp", "k10temp",
                            "zenpower", "cpu_thermal"
                        ):
                            continue

                        for arquivo in sensor.glob("temp*_input"):
                            valor = int(arquivo.read_text())/1000
                            if 0 < valor < 125:
                                temperaturas.append(valor)

                    except (OSError, ValueError):
                        continue

                temp.set(
                    f"{max(temperaturas):.1f} °C"
                    if temperaturas else "Sensor indisponível"
                )

            except Exception as e:
                cpu.set("Leitura indisponível")

            self.root.after(1000, atualizar)

        def processos():
            janela = self.window("Consumo de memória")
            janela.geometry("650x450")

            rodape = tk.Frame(janela, bg=BG)
            rodape.pack(side="bottom", fill="x", pady=8)

            texto = tk.Text(
                janela, bg=PANEL, fg=FG,
                font=("Monospace", 10), wrap="none"
            )
            texto.pack(fill="both", expand=True, padx=8, pady=8)

            horario = tk.StringVar()

            def listar():
                if not janela.winfo_exists():
                    return

                texto.config(state="normal")
                texto.delete("1.0", "end")

                try:
                    dados = subprocess.check_output(
                        ["ps", "-eo", "pid,comm,%mem,rss",
                         "--sort=-rss"],
                        text=True, timeout=5
                    )
                    texto.insert("end", chr(10).join(
                        dados.splitlines()[:31]
                    ))
                except Exception as e:
                    texto.insert("end", str(e))

                texto.config(state="disabled")
                horario.set(time.strftime("Atualizado: %H:%M:%S"))

            self.button(rodape, "Atualizar", listar).pack(
                side="left", padx=8
            )

            self.button(rodape, "Fechar", janela.destroy).pack(
                side="right", padx=8
            )

            tk.Label(
                rodape, textvariable=horario,
                bg=BG, fg=GREEN
            ).pack(side="left", padx=8)

            listar()

        def otimizar():
            messagebox.showinfo(
                "Otimização de memória",
                "Confira os programas que mais utilizam RAM. "
                "Feche aqueles que não estiver usando. "
                "O Linux libera automaticamente o cache "
                "quando necessário.",
                parent=self.root
            )
            processos()

        botoes = tk.Frame(painel, bg=BG)
        botoes.pack(side="bottom", fill="x", pady=8)

        self.button(
            botoes, "OTIMIZAR MEMÓRIA RAM",
            otimizar, "#18795e"
        ).pack(fill="x", pady=4, ipady=6)

        self.button(
            botoes, "PROGRAMAS CONSUMINDO MEMÓRIA",
            processos
        ).pack(fill="x", pady=4, ipady=6)

        atualizar()


    def label(self,p,text,color=FG,font=('Sans',10)): return tk.Label(p,text=text,bg=BG,fg=color,font=font)
    def line(self): tk.Frame(self.main,bg='#36515a',height=1).pack(fill='x',pady=4)
    def button(self,p,text,cmd,bg=PANEL): return tk.Button(p,text=text,command=cmd,bg=bg,fg=FG,activebackground='#28515b',activeforeground=FG,disabledforeground='#80969c',relief='flat',cursor='hand2',font=('Sans',10,'bold'))
    def disk_update(self):
        d=shutil.disk_usage(HOME); self.disk.set(human(d.free)); self.bar['value']=100*d.free/d.total
    def update_total(self):
        self.total.set(human(sum(e[3] for i,a in enumerate(self.entries) if self.sel[i].get() for e in a)) if self.ready else '—')
        self.clean.config(state='normal' if self.ready and not self.busy and any(self.sel[i].get() and a for i,a in enumerate(self.entries)) else 'disabled')
    def start_scan(self):
        if self.busy:return
        self.busy=True; self.ready=False; self.analyze.config(state='disabled'); self.update_total(); self.status.set('Analisando arquivos permitidos…')
        age=self.age
        def work():
            try:self.q.put(('scan',scan(age)))
            except Exception as e:self.q.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def start_clean(self):
        if self.busy or not self.ready:return
        chosen=[(i,e) for i,a in enumerate(self.entries) if self.sel[i].get() for e in a]
        if not chosen:return
        if not messagebox.askyesno('Confirmar limpeza',f'Remover definitivamente {len(chosen)} arquivos ({human(sum(e[3] for _,e in chosen))})?\n\nFeche os navegadores e aplicativos antes de limpar seus caches. Arquivos avulsos da lixeira, se selecionada, serão removidos sem recuperação. Pastas da lixeira são preservadas.\n\nSomente arquivos analisados serão removidos.',parent=self.root):return
        self.busy=True; self.analyze.config(state='disabled'); self.update_total(); self.status.set('Limpando arquivos selecionados…')
        def work():
            count=freed=skipped=0
            for i,e in chosen:
                try:
                    if remove_entry(e):
                        count+=1;freed+=e[3]
                        if i==3:
                            # Remove matching trash metadata, never recurse into trashed folders.
                            meta=HOME/'.local/share/Trash/info'/(e[0].name+'.trashinfo')
                            try:
                                fd=open_dir(meta.parent)
                                try:
                                    st=os.stat(meta.name,dir_fd=fd,follow_symlinks=False)
                                    if stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid():os.unlink(meta.name,dir_fd=fd)
                                finally:os.close(fd)
                            except OSError:pass
                    else:skipped+=1
                except OSError:skipped+=1
            self.q.put(('clean',(count,freed,skipped)))
        threading.Thread(target=work,daemon=True).start()
    def events(self):
        try:
            while True:
                kind,data=self.q.get_nowait(); self.busy=False;self.analyze.config(state='normal')
                if kind=='scan':
                    self.entries=data;self.ready=True
                    for var,a in zip(self.sizes,data):var.set(human(sum(e[3] for e in a)))
                    self.found.set(human(sum(e[3] for a in data for e in a)));self.status.set(f'Análise concluída • {sum(map(len,data))} arquivos encontrados.');self.update_total()
                elif kind=='clean':
                    n,b,s=data; self.entries=[[] for _ in NAMES];self.ready=False;self.update_total();self.disk_update();self.found.set('—')
                    for v in self.sizes:v.set('—')
                    self.status.set(f'{n} arquivos removidos • {human(b)} em tamanho lógico • {s} ignorados. Analise novamente.')
                else:self.status.set('Erro: '+data);self.update_total()
        except queue.Empty:pass
        self.root.after(150,self.events)
    def window(self,title):
        w=tk.Toplevel(self.root);w.title(title);w.configure(bg=BG);w.transient(self.root);return w
    def donate(self):
        w=self.window('Apoie este projeto');w.geometry('420x350');w.resizable(False,False)
        self.label(w,'Apoie este projeto',GREEN,('Sans',22,'bold')).pack(pady=20)
        self.label(w,'Gostou do Naldo System Cleaner?\nApoie o desenvolvimento com\numa doação de qualquer valor.',FG,('Sans',12)).pack(pady=8)
        self.label(w,'Doação via Pix').pack(pady=6);self.label(w,'Josinaldo da Silva',FG,('Sans',12,'bold')).pack()
        result=tk.StringVar(value='')
        def copy(value):w.clipboard_clear();w.clipboard_append(value);result.set('Copiado com sucesso!')
        self.button(w,'Copiar chave Pix',lambda:copy(PIX)).pack(fill='x',padx=30,pady=8,ipady=6)
        def tlv(tag,value):return tag+f'{len(value.encode()):02d}'+value
        payload='000201'+tlv('26',tlv('00','br.gov.bcb.pix')+tlv('01',PIX))+'5204000053039865802BR'+tlv('59','JOSINALDO DA SILVA')+tlv('60','FRANCO DA ROCHA')+'62070503***6304'
        import binascii
        payload+=f'{binascii.crc_hqx(payload.encode(),0xffff):04X}'
        self.button(w,'Pix Copia e Cola',lambda:copy(payload)).pack(fill='x',padx=30,ipady=6)
        tk.Label(w,textvariable=result,bg=BG,fg=GREEN).pack(pady=8);self.button(w,'Fechar',w.destroy).pack()

        def _naldo_adicionar_suporte(janela):
            import tkinter as tk
            import webbrowser
            import urllib.parse
            import platform
            from tkinter import messagebox

            email = "josinaldosilva178@gmail.com"
            aplicativo = 'Naldo System Cleaner'
            versao = '2.0 Beta'

            if getattr(janela, "_naldo_suporte", False):
                return

            janela.update_idletasks()

            if any(c.winfo_manager() == "grid"
                   for c in janela.winfo_children()):
                raise RuntimeError("Layout grid precisa de ajuste individual")

            janela._naldo_suporte = True

            fundo = janela.cget("bg")
            verde = "#39d3ae"
            branco = "#edf6f7"

            painel = tk.Frame(janela, bg=fundo)

            fechar = next(
                (c for c in janela.winfo_children()
                 if isinstance(c, tk.Button)
                 and c.cget("text").strip().lower() == "fechar"
                 and c.winfo_manager() == "pack"),
                None
            )

            opcoes = dict(fill="x", padx=25, pady=8)

            if fechar is not None:
                opcoes["before"] = fechar

            painel.pack(**opcoes)

            tk.Frame(
                painel, bg="#394b58", height=1
            ).pack(fill="x", pady=6)

            tk.Label(
                painel,
                text="Suporte e melhorias",
                font=("Sans", 15, "bold"),
                fg=verde, bg=fundo
            ).pack(pady=5)

            tk.Label(
                painel,
                text="Encontrou algum erro ou tem uma sugestão?\n"
                     "Ajude a melhorar nossos aplicativos.",
                font=("Sans", 10),
                fg=branco, bg=fundo,
                wraplength=340,
                justify="center"
            ).pack(pady=4)

            tk.Label(
                painel,
                text=email,
                font=("Sans", 10, "bold"),
                fg="#8dd9ff", bg=fundo
            ).pack(pady=5)

            def copiar():
                janela.clipboard_clear()
                janela.clipboard_append(email)
                janela.update_idletasks()
                aviso.config(text="E-mail copiado!")

            def enviar():
                assunto = f"Suporte - {aplicativo} {versao}"

                corpo = (
                    "Olá, Naldo!\n\n"
                    f"Aplicativo: {aplicativo}\n"
                    f"Versão: {versao}\n"
                    f"Sistema: {platform.system()}\n\n"
                    "Descrição do erro encontrado:\n\n"
                    "Sugestão de melhoria:\n\n"
                    "Obrigado!"
                )

                link = "mailto:" + email + "?" + urllib.parse.urlencode(
                    {"subject": assunto, "body": corpo},
                    quote_via=urllib.parse.quote
                )

                if not webbrowser.open(link):
                    messagebox.showinfo(
                        "Suporte",
                        "Entre em contato pelo e-mail:\n" + email,
                        parent=janela
                    )

            tk.Button(
                painel,
                text="Copiar e-mail",
                command=copiar,
                font=("Sans", 10, "bold"),
                bg="#dadbd5", fg="#161616",
                cursor="hand2"
            ).pack(fill="x", pady=3, ipady=5)

            tk.Button(
                painel,
                text="Relatar erros ou sugerir melhorias",
                command=enviar,
                font=("Sans", 10, "bold"),
                bg="#dadbd5", fg="#161616",
                cursor="hand2"
            ).pack(fill="x", pady=3, ipady=5)

            aviso = tk.Label(
                painel,
                text="Sua opinião é importante!",
                fg=verde, bg=fundo,
                font=("Sans", 9)
            )

            aviso.pack(pady=5)

            janela.update_idletasks()

            largura = max(janela.winfo_width(), janela.winfo_reqwidth())
            altura = max(janela.winfo_height(), janela.winfo_reqheight())

            janela.geometry(f"{largura}x{altura}")

        _naldo_adicionar_suporte(w)
    def settings(self):
        w=self.window('Configurações');self.label(w,'Idade mínima dos arquivos de cache').pack(padx=20,pady=12)
        age=tk.StringVar(value=str(self.age));ttk.Combobox(w,textvariable=age,values=('0','1','7','14','30'),state='readonly',width=8).pack()
        self.label(w,'A lixeira não utiliza esse filtro.\nPastas da lixeira são preservadas.\nNenhum arquivo de sistema será limpo.').pack(padx=20,pady=12)
        def save():
            self.age=int(age.get());self.ready=False;self.update_total();self.status.set('Configuração alterada. Analise novamente.');w.destroy()
        self.button(w,'Aplicar',save).pack(pady=10)

    def large(self):
        w = self.window("Arquivos grandes")
        w.geometry("800x490")
        w.resizable(False, False)

        self.label(
            w, "ARQUIVOS GRANDES",
            GREEN, ("Sans", 15, "bold")
        ).pack(pady=8)

        arquivos = []
        resultado = queue.Queue()
        total = tk.StringVar(value="Analisando...")
        ocupado = False

        rodape = tk.Frame(w, bg=BG)
        rodape.pack(side="bottom", fill="x", padx=10, pady=8)

        tk.Label(
            rodape, textvariable=total,
            bg=BG, fg=GREEN
        ).pack(fill="x", pady=5)

        botoes = tk.Frame(rodape, bg=BG)
        botoes.pack(fill="x")

        tabela = tk.Frame(w, bg=BG)
        tabela.pack(fill="both", expand=True, padx=10)

        tree = ttk.Treeview(
            tabela,
            columns=("tamanho", "arquivo"),
            show="tree headings",
            selectmode="extended"
        )

        tree.heading("#0", text="Marcar")
        tree.column("#0", width=65, minwidth=65,
                    stretch=False, anchor="center")

        tree.heading("tamanho", text="Tamanho")
        tree.heading("arquivo", text="Arquivo")
        tree.column("tamanho", width=100, stretch=False)
        tree.column("arquivo", width=650)

        scroll = ttk.Scrollbar(tabela, command=tree.yview)
        scroll.pack(side="right", fill="y")
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(fill="both", expand=True)

        def selecionados():
            return [
                arquivos[int(i)] for i in tree.selection()
            ]

        def atualizar_total(event=None):
            itens = selecionados()
            total.set(
                f"{len(itens)} selecionados | "
                f"Espaço: {human(sum(e[3] for e in itens))}"
            )
            apagar_btn.config(
                state="normal" if itens and not ocupado
                else "disabled"
            )

        def analisar():
            nonlocal ocupado
            if ocupado:
                return

            ocupado = True
            apagar_btn.config(state="disabled")
            atualizar_btn.config(state="disabled")
            total.set("Analisando arquivos grandes...")

            tree.delete(*tree.get_children())
            arquivos.clear()

            def work():
                itens = []
                try:
                    for nome in ("Downloads",):
                        for e in walk_files(
                            HOME/nome, float("inf")
                        ):
                            if e[3] >= 0:
                                itens.append(e)

                    resultado.put((
                        sorted(
                            itens,
                            key=lambda e:e[3],
                            reverse=True
                        ), None
                    ))
                except Exception as e:
                    resultado.put(([], str(e)))

            def conferir():
                nonlocal ocupado
                try:
                    itens, erro = resultado.get_nowait()
                except queue.Empty:
                    w.after(200, conferir)
                    return

                arquivos.extend(itens)

                for i, e in enumerate(arquivos):
                    tree.insert(
                        "", "end", iid=str(i),
                        text="☐", values=(human(e[3]), str(e[0]))
                    )

                ocupado = False
                atualizar_btn.config(state="normal")
                total.set(
                    erro or f"{len(arquivos)} arquivos encontrados"
                )

            threading.Thread(
                target=work, daemon=True
            ).start()
            w.after(200, conferir)

        def apagar():
            if ocupado:
                return

            itens = selecionados()
            if not itens:
                return

            tamanho = human(sum(e[3] for e in itens))

            nomes = chr(10).join(
                str(e[0]) for e in itens[:8]
            )

            if len(itens) > 8:
                nomes += chr(10) + "E outros arquivos..."

            aviso = (
                f"Apagar definitivamente {len(itens)} "
                f"arquivo(s) ({tamanho})?"
                + chr(10)*2 + nomes
                + chr(10)*2
                + "Esta ação não poderá ser desfeita."
            )

            if not messagebox.askyesno(
                "Confirmar exclusão", aviso,
                parent=w, default="no"
            ):
                return

            removidos = 0
            ignorados = 0

            for e in itens:
                try:
                    if (
                        e[0].resolve().is_relative_to(
                            (HOME / "Downloads").resolve()
                        )
                        and remove_entry(e)
                    ):
                        removidos += 1
                    else:
                        ignorados += 1
                except OSError:
                    ignorados += 1

            self.disk_update()

            messagebox.showinfo(
                "Resultado",
                f"{removidos} arquivos apagados. "
                f"{ignorados} ignorados.",
                parent=w
            )

            analisar()

        def abrir_pasta():
            itens = selecionados()

            if itens:
                pasta = Path(itens[0][0]).parent
            else:
                pasta = HOME / "Downloads"

            if not pasta.is_dir():
                messagebox.showwarning(
                    "Abrir pasta",
                    "Pasta nao encontrada.",
                    parent=w
                )
                return

            try:
                if shutil.which("dolphin"):
                    subprocess.Popen(["dolphin", str(pasta)])
                else:
                    subprocess.Popen(["xdg-open", str(pasta)])
            except OSError as e:
                messagebox.showerror(
                    "Erro ao abrir pasta",
                    str(e), parent=w
                )

        atualizar_btn = self.button(
            botoes, "Atualizar", analisar
        )
        atualizar_btn.pack(side="left", padx=3)

        self.button(
            botoes, "Abrir pasta", abrir_pasta
        ).pack(side="left", padx=3)

        self.button(
            botoes, "Fechar", w.destroy
        ).pack(side="right", padx=3)

        apagar_btn = self.button(
            botoes, "APAGAR SELECIONADOS",
            apagar, "#b5333e"
        )
        apagar_btn.pack(side="right", padx=3)
        apagar_btn.config(state="disabled")

        tree.bind(
            "<<TreeviewSelect>>", atualizar_total
        )


        def sincronizar(event=None):
            marcados = set(tree.selection())

            for item in tree.get_children():
                tree.item(
                    item,
                    text="☑" if item in marcados else "☐"
                )

            atualizar_total()

        def alternar_selecao(event):
            item = tree.identify_row(event.y)

            if not item:
                return

            if ocupado:
                return "break"

            if item in tree.selection():
                tree.selection_remove(item)
            else:
                tree.selection_add(item)

            sincronizar()
            return "break"

        def marcar_todos():
            if not ocupado:
                tree.selection_set(*tree.get_children())
                sincronizar()

        def desmarcar_todos():
            tree.selection_remove(*tree.selection())
            sincronizar()

        seletores = tk.Frame(w, bg=BG)
        seletores.pack(
            before=tabela, fill="x",
            padx=10, pady=4
        )

        self.button(
            seletores, "Selecionar todos",
            marcar_todos
        ).pack(side="left", padx=3)

        self.button(
            seletores, "Desmarcar todos",
            desmarcar_todos
        ).pack(side="left", padx=3)

        tree.bind("<Button-1>", alternar_selecao)
        tree.bind("<<TreeviewSelect>>", sincronizar)

        analisar()

    def packages(self):
        import configparser, shlex, re
        from functools import lru_cache
        w=self.window('Desinstalar programas'); w.geometry(f'{min(830,w.winfo_screenwidth()-40)}x{min(510,w.winfo_screenheight()-100)}'); w.resizable(False,False)
        self.label(w,'Aplicativos instalados — selecione para desinstalar',GREEN,('Sans',12,'bold')).pack(pady=8)
        filters=tk.Frame(w,bg=BG); filters.pack(fill='x',padx=12)
        search=tk.StringVar(); kind_filter=tk.StringVar(value='Todos'); advanced=tk.BooleanVar(value=False)
        self.label(filters,'Pesquisar:').pack(side='left'); ttk.Entry(filters,textvariable=search).pack(side='left',fill='x',expand=True,padx=6)
        ttk.Combobox(filters,textvariable=kind_filter,values=('Todos','RPM','Flatpak','Snap','Local'),state='readonly',width=10).pack(side='right')
        tk.Checkbutton(w,text='Mostrar atalhos técnicos e ocultos (somente consulta)',variable=advanced,bg=BG,fg=FG,selectcolor=PANEL,activebackground=BG,activeforeground=FG).pack(anchor='w',padx=12)
        table=tk.Frame(w,bg=BG); # A tabela ocupa somente o espaço restante; o rodapé é reservado primeiro.
        ttk.Style().configure('Apps.Treeview',rowheight=46)
        tree=ttk.Treeview(table,columns=('desc','kind','size'),show='tree headings',selectmode='browse',style='Apps.Treeview')
        tree.heading('#0',text='Aplicativo'); tree.column('#0',width=220,minwidth=135)
        for c,t,sz in [('desc','Descrição',320),('kind','Origem',105),('size','Tamanho',90)]:
            tree.heading(c,text=t); tree.column(c,width=sz,minwidth=65,stretch=c=='desc')
        scroll=ttk.Scrollbar(table,command=tree.yview); tree.configure(yscrollcommand=scroll.set); scroll.pack(side='right',fill='y')
        horizontal=ttk.Scrollbar(table,orient='horizontal',command=tree.xview); horizontal.pack(side='bottom',fill='x'); tree.configure(xscrollcommand=horizontal.set); tree.pack(fill='both',expand=True)
        rows=[]; displayed={}; images={}; q=queue.Queue(); status=tk.StringVar(value='Consultando aplicativos instalados…'); busy=False
        status_label=tk.Label(w,textvariable=status,bg=BG,fg=MUTED,wraplength=750,font=('Sans',9))
        def query(cmd):
            try:return subprocess.check_output(cmd,text=True,timeout=15,stderr=subprocess.DEVNULL,env={**os.environ,'LC_ALL':'C'}).splitlines()
            except (OSError,subprocess.SubprocessError):return []
        def desktop(path):
            try:
                c=configparser.ConfigParser(interpolation=None,strict=False); c.optionxform=str; c.read(path,encoding='utf-8'); d=c['Desktop Entry']
                if d.get('Type')!='Application' or d.get('Hidden','false').lower()=='true':return None
                def loc(key):return d.get(key+'[pt_BR]',d.get(key+'[pt]',d.get(key,'')))
                name=loc('Name'); desc=loc('Comment') or loc('GenericName') or 'Aplicativo gráfico'
                if not name:return None
                current=set(os.environ.get('XDG_CURRENT_DESKTOP','').split(':'))-{''}
                only=set(d.get('OnlyShowIn','').split(';'))-{''}; notin=set(d.get('NotShowIn','').split(';'))-{''}
                hidden=d.get('NoDisplay','false').lower()=='true' or bool(current and only and not current&only) or bool(current&notin)
                return name,desc,d.get('Icon',''),d.get('Exec',''),hidden
            except (OSError,ValueError,KeyError,configparser.Error):return None
        def work():
            found=[]; seen=set()
            def add(path,kind,pkg,size):
                d=desktop(path)
                if not d:return
                name,desc,icon,exe,hidden=d; key=(name.casefold(),kind,pkg)
                if key in seen:return
                seen.add(key);found.append((name,desc,kind,size,pkg,icon,exe,hidden,str(path)))
            try:
                if shutil.which('rpm') and shutil.which('dnf'):
                    for path in Path('/usr/share/applications').glob('*.desktop'):
                        if not desktop(path):continue
                        out=query(['rpm','-qf','--qf','%{NAME}\t%{SIZE}\n',str(path)])
                        for line in out[:1]:
                            a=line.split('\t')
                            if len(a)==2 and a[1].isdigit():add(path,'RPM',a[0],human(int(a[1])))
                if shutil.which('flatpak'):
                    for scope,base in [('user',HOME/'.local/share/flatpak'),('system',Path('/var/lib/flatpak'))]:
                        for line in query(['flatpak','list','--app','--'+scope,'--columns=application,size']):
                            a=line.split('\t'); pkg=a[0] if a else ''
                            if not re.fullmatch(r'[A-Za-z0-9_.-]+',pkg) or '.' not in pkg:continue
                            for path in (base/'exports/share/applications').glob(pkg+'*.desktop'):
                                if path.stem==pkg or path.stem.startswith(pkg+'.'):add(path,'Flatpak '+scope,pkg,a[1] if len(a)>1 else '—')
                if shutil.which('snap'):
                    installed = {}

                    for line in query(['snap', 'list'])[1:]:
                        cols = line.split()
                        if len(cols) >= 6:
                            installed[cols[0]] = cols

                    for path in Path('/var/lib/snapd/desktop/applications').glob('*.desktop'):
                        pkg = path.name.split('_', 1)[0]
                        if pkg in installed:
                            add(path, 'Snap', pkg, '—')

                    existentes = {
                        r[4] for r in found if r[2] == 'Snap'
                    }

                    for pkg, cols in installed.items():
                        if pkg in existentes:
                            continue

                        notas = cols[-1].split(',')

                        protegido = (
                            pkg in {
                                'core', 'core18', 'core20',
                                'core22', 'core24', 'core26',
                                'snapd', 'bare', 'lxd',
                                'snapcraft', 'naldo-system-cleaner'
                            }
                            or 'base' in notas
                            or 'core' in notas
                            or 'snapd' in notas
                        )

                        descricao = (
                            'Componente protegido do sistema'
                            if protegido else
                            'Aplicativo Snap sem interface grafica'
                        )

                        found.append((
                            pkg, descricao, 'Snap', '—',
                            pkg, '', 'snap run ' + pkg,
                            protegido, ''
                        ))
                for path in (HOME/'.local/share/applications').glob('*.desktop'):
                    add(path,'Local',path.stem,'—')
                q.put((sorted(found,key=lambda r:(r[0].casefold(),r[2])),None))
            except Exception as e:q.put(([],str(e)))
        @lru_cache(maxsize=512)
        def icon_path(name):
            if not name:return None
            p=Path(name)
            if p.is_absolute():return p if p.is_file() else None
            if '/' in name:return None
            names=[name] if p.suffix in ('.png','.svg','.xpm') else [name+'.png',name+'.svg',name+'.xpm']
            bases=[HOME/'.local/share/icons',HOME/'.local/share/flatpak/exports/share/icons',Path('/var/lib/flatpak/exports/share/icons'),Path('/var/lib/snapd/desktop/icons'),Path('/usr/share/icons'),Path('/usr/share/pixmaps')]
            for base in bases:
                for n in names:
                    for pattern in (n,'*/48x48/apps/'+n,'*/32x32/apps/'+n,'*/64x64/apps/'+n,'*/scalable/apps/'+n,'*/apps/48/'+n,'*/apps/32/'+n):
                        hit=next(base.glob(pattern),None)
                        if hit and hit.is_file():return hit
            return None
        fallback=tk.PhotoImage(master=w,width=30,height=30); fallback.put('#28d5b0',to=(3,3,27,27)); fallback.put('#18343e',to=(6,7,24,24)); fallback.put('#28d5b0',to=(8,10,22,12))
        def image_for(name):
            if name in images:return images[name]
            p=icon_path(name); img=fallback
            if p:
                try:
                    from PIL import Image, ImageTk
                    if p.suffix.lower()!='.svg':
                        with Image.open(p) as im:
                            im.thumbnail((32,32));img=ImageTk.PhotoImage(im.convert('RGBA'),master=w)
                    else:
                        if shutil.which('rsvg-convert'):
                            import io
                            data=subprocess.check_output(['rsvg-convert','-w','32','-h','32',str(p)],timeout=2,stderr=subprocess.DEVNULL)
                            with Image.open(io.BytesIO(data)) as im:img=ImageTk.PhotoImage(im.convert('RGBA'),master=w)
                except Exception:
                    try:
                        raw=tk.PhotoImage(master=w,file=str(p));f=max(1,(max(raw.width(),raw.height())+31)//32);img=raw.subsample(f)
                    except tk.TclError:pass
            images[name]=img;return img
        def render(*_):
            tree.delete(*tree.get_children()); displayed.clear(); term=search.get().casefold(); filt=kind_filter.get()
            for i,r in enumerate(rows):
                name,desc,kind,size,pkg,icon,exe,hidden,path=r
                if hidden and not advanced.get():continue
                if filt!='Todos' and not kind.startswith(filt):continue
                if term not in ' '.join((name,desc,pkg,kind)).casefold():continue
                key=str(i);displayed[key]=r;tree.insert('','end',iid=key,text=name,image=image_for(icon),values=(desc,kind,size))
            status.set(f'{len(displayed)} aplicativos / atalhos exibidos. Componentes essenciais protegidos.')
        def check():
            nonlocal busy
            if not w.winfo_exists():return
            try:result,error=q.get_nowait()
            except queue.Empty:w.after(200,check);return
            busy=False;refresh_button.config(state='normal');rows[:]=result;render()
            if error:status.set('Erro na consulta: '+error)
        def refresh():
            nonlocal busy
            if busy:return
            busy=True;refresh_button.config(state='disabled');status.set('Consultando aplicativos…');threading.Thread(target=work,daemon=True).start();w.after(200,check)
        def selected():
            sel=tree.selection();return displayed.get(sel[0]) if sel else None
        def details():
            r=selected()
            if not r:return
            name,desc,kind,size,pkg,icon,exe,hidden,path=r
            messagebox.showinfo('Detalhes do aplicativo',f'Aplicativo: {name}\n\nDescrição: {desc}\n\nOrigem: {kind}\nPacote: {pkg}\nTamanho: {size}\nComando: {exe}\nAtalho: {path}\nTipo: '+('Atalho técnico/oculto' if hidden else 'Aplicativo gráfico'),parent=w)
        def uninstall():
            import re
            r=selected()
            if not r:return
            name,desc,kind,size,pkg,icon,exe,hidden,path=r
            if kind == 'Local' or (hidden and kind != 'RPM'):
                messagebox.showwarning(
                    'Somente consulta',
                    'Este atalho não tem remoção automática disponível.',
                    parent=w
                )
                return

            if kind == 'RPM':
                import re

                if not pkg or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+~-]*', pkg):
                    messagebox.showwarning(
                        'Pacote invalido',
                        'Não foi possível identificar o pacote RPM.',
                        parent=w
                    )
                    return

                consulta = subprocess.run(
                    ['/usr/bin/rpm', '-q', '--qf',
                     '%{NAME}\\n', '--', pkg],
                    capture_output=True,
                    text=True
                )

                if consulta.returncode != 0 or pkg not in consulta.stdout.splitlines():
                    messagebox.showwarning(
                        'Pacote não localizado',
                        'O pacote RPM não foi confirmado no sistema.',
                        parent=w
                    )
                    return

                dono = subprocess.run(
                    ['/usr/bin/rpm', '-qf', '--qf',
                     '%{NAME}\\n', '--', str(path)],
                    capture_output=True,
                    text=True
                )

                if dono.returncode != 0 or pkg not in dono.stdout.splitlines():
                    messagebox.showwarning(
                        'Pacote não confirmado',
                        'Não foi possível confirmar o proprietário deste atalho.',
                        parent=w
                    )
                    return
            if kind == 'Snap':
                protegidos_snap = {
                    'core', 'core18', 'core20',
                    'core22', 'core24', 'core26',
                    'snapd', 'bare', 'lxd',
                    'snapcraft', 'naldo-system-cleaner'
                }

                if pkg in protegidos_snap or hidden:
                    messagebox.showwarning(
                        'Protegido',
                        'Este componente Snap esta protegido.',
                        parent=w
                    )
                    return

                if not re.fullmatch(
                    r'[a-z0-9][a-z0-9-]*', pkg
                ):
                    messagebox.showwarning(
                        'Pacote invalido',
                        'Nome do pacote Snap invalido.',
                        parent=w
                    )
                    return

                dados = query(['snap', 'list', pkg])

                registros = [
                    linha.split() for linha in dados[1:]
                    if linha.split()
                    and linha.split()[0] == pkg
                ]

                if not registros:
                    messagebox.showwarning(
                        'Pacote nao localizado',
                        'Este Snap nao foi confirmado.',
                        parent=w
                    )
                    return

                notas = registros[0][-1].split(',')

                if any(n in notas for n in
                       ('base', 'core', 'snapd')):
                    messagebox.showwarning(
                        'Protegido',
                        'Componente essencial do Snap.',
                        parent=w
                    )
                    return

            protected=('plasma','kwin','kde','gnome-shell','gnome-session','systemd','kernel','dnf','rpm','flatpak','snapd','sudo','glibc','python3','polkit','sddm','gdm','xorg','wayland','fedora','NetworkManager','dolphin','konsole','systemsettings','discover','akonadi','anaconda')
            if kind=='RPM' and any(pkg.lower()==x.lower() or pkg.lower().startswith(x.lower()+'-') for x in protected):messagebox.showwarning('Protegido','Este pacote pode integrar o sistema ou a área de trabalho.',parent=w);return
            if not messagebox.askyesno('Desinstalar',f'Desinstalar {name}?\nPacote: {pkg} ({kind})\n\nOutros aplicativos podem compartilhar este pacote. Confira a transação e cancele se houver remoções indesejadas.',parent=w):return
            if kind=='RPM':cmd=['sudo','dnf','remove','--no-autoremove','--',pkg]
            elif kind.startswith('Flatpak '):cmd=['flatpak','uninstall','--'+kind.split()[1],'--app',pkg]
            elif kind=='Snap':cmd=['sudo','snap','remove',pkg]
            else:return
            script=shlex.join(cmd)+"; r=$?; printf '\\nCódigo de saída: %s\\n' \"$r\"; read -r -p 'Pressione Enter para fechar...'"
            for term,opts in [('konsole',['-e']),('gnome-terminal',['--']),('xfce4-terminal',['-x']),('xterm',['-e'])]:
                if shutil.which(term):
                    try:subprocess.Popen([term,*opts,'bash','-c',script]);status.set('Confira a operação no terminal. Depois clique em Atualizar lista.');return
                    except OSError:pass
            messagebox.showinfo('Terminal necessário','Execute em um terminal:\n'+shlex.join(cmd),parent=w)
        buttons=tk.Frame(w,bg=BG);buttons.pack(side='bottom',fill='x',padx=12,pady=(4,8))
        refresh_button=self.button(buttons,'Atualizar lista',refresh);refresh_button.pack(side='left',padx=4)
        self.button(buttons,'Ver detalhes',details).pack(side='left',padx=4)
        self.button(buttons,'Fechar',w.destroy).pack(side='right',padx=4)
        self.button(buttons,'Desinstalar selecionado',uninstall,'#b5333e').pack(side='right',padx=4,ipady=4)
        status_label.pack(side='bottom',fill='x',padx=12,pady=2)
        table.pack(side='top',fill='both',expand=True,padx=12,pady=4)
        search.trace_add('write',render);kind_filter.trace_add('write',render);advanced.trace_add('write',render);tree.bind('<Double-1>',lambda e:details());refresh()

    def monitor(self):
        w = self.window("Monitor do sistema")
        w.geometry("490x590")
        w.resizable(False, False)

        self.label(
            w, "MONITOR DO SISTEMA",
            GREEN, ("Sans", 17, "bold")
        ).pack(pady=10)

        cpu = tk.StringVar(value="Analisando...")
        temp = tk.StringVar(value="Consultando...")
        ram = tk.StringVar()
        swap = tk.StringVar()
        disco = tk.StringVar()
        cache = tk.StringVar()

        def indicador(titulo, variavel):
            self.label(w, titulo, MUTED).pack(pady=(5,0))
            tk.Label(
                w, textvariable=variavel,
                bg=BG, fg=GREEN,
                font=("Sans",13,"bold")
            ).pack()

        indicador("Uso do processador", cpu)
        cpu_bar = ttk.Progressbar(
            w, maximum=100,
            style="Disk.Horizontal.TProgressbar"
        )
        cpu_bar.pack(fill="x", padx=25, pady=5)

        indicador("Temperatura do processador", temp)
        indicador("Memória RAM", ram)

        ram_bar = ttk.Progressbar(
            w, maximum=100,
            style="Disk.Horizontal.TProgressbar"
        )
        ram_bar.pack(fill="x", padx=25, pady=5)

        indicador("Memória Swap", swap)
        indicador("Memória cache", cache)
        indicador("Armazenamento disponível", disco)

        anterior = None

        def memoria():
            return {
                l.split(":")[0]: int(l.split()[1])*1024
                for l in Path("/proc/meminfo").read_text().splitlines()
                if len(l.split()) >= 3 and l.split()[2] == "kB"
            }

        def temperatura():
            valores = []

            for pasta in Path("/sys/class/hwmon").glob("hwmon*"):
                try:
                    nome = (pasta/"name").read_text().strip()
                    if nome not in ("coretemp","k10temp","zenpower","cpu_thermal"):
                        continue
                    for arquivo in pasta.glob("temp*_input"):
                        valor = int(arquivo.read_text())/1000
                        if 0 < valor < 125:
                            valores.append(valor)
                except (OSError, ValueError):
                    continue

            return f"{max(valores):.1f} °C" if valores else "Sensor indisponível"

        def atualizar():
            nonlocal anterior
            if not w.winfo_exists():
                return

            try:
                dados = list(map(int, Path("/proc/stat")
                    .read_text().splitlines()[0].split()[1:9]))

                total = sum(dados)
                idle = dados[3]+dados[4]

                if anterior and total > anterior[0]:
                    pct = 100*(1-(idle-anterior[1])/(total-anterior[0]))
                    cpu.set(f"{pct:.1f}%")
                    cpu_bar["value"] = pct

                anterior = (total,idle)

                m = memoria()
                mt = m["MemTotal"]
                livre = m["MemAvailable"]
                usado = mt-livre
                pct = 100*usado/mt

                ram.set(f"{human(usado)} / {human(mt)} ({pct:.1f}%)")
                ram_bar["value"] = pct

                swap.set(human(m.get("SwapTotal",0)-m.get("SwapFree",0)))
                cache.set(human(m.get("Cached",0)))
                disco.set(human(shutil.disk_usage(HOME).free))
                temp.set(temperatura())

            except Exception as e:
                cpu.set(str(e))

            w.after(1000, atualizar)

        def processos():
            janela = self.window("Consumo de memória")
            janela.geometry("650x430")

            texto = tk.Text(
                janela, bg=PANEL, fg=FG,
                font=("Monospace",10)
            )

            rodape = tk.Frame(janela,bg=BG)
            rodape.pack(side="bottom",fill="x")

            def listar():
                texto.config(state="normal")
                texto.delete("1.0","end")
                try:
                    dados = subprocess.check_output(
                        ["ps","-eo","pid,comm,%mem,rss",
                         "--sort=-rss"],text=True,timeout=5
                    )
                    texto.insert("end","\n".join(dados.splitlines()[:31]))
                except Exception as e:
                    texto.insert("end",str(e))
                texto.config(state="disabled")

            self.button(rodape,"Atualizar",listar).pack(side="left",padx=8,pady=8)
            self.button(rodape,"Fechar",janela.destroy).pack(side="right",padx=8,pady=8)
            texto.pack(fill="both",expand=True,padx=8,pady=8)

            atualizado = tk.StringVar(value="")

            tk.Label(
                rodape,
                textvariable=atualizado,
                bg=BG,
                fg=GREEN
            ).pack(side="left", padx=10)

            def atualizar_processos():
                if janela.winfo_exists():
                    listar()
                    atualizado.set(
                        time.strftime("Atualizado: %H:%M:%S")
                    )
                    janela.after(2000, atualizar_processos)

            atualizar_processos()

        def otimizar():
            m = memoria()
            messagebox.showinfo(
                "Otimização de memória",
                "Memória disponível: "+human(m["MemAvailable"])+
                "\\n\\nO Linux libera automaticamente a memória cache quando necessário."
                "\\n\\nConfira os programas que mais consomem RAM e feche aqueles que não estiver utilizando."
                "\\n\\nNenhum programa será encerrado automaticamente.",
                parent=w
            )
            processos()

        botoes = tk.Frame(w,bg=BG)
        botoes.pack(side="bottom",fill="x",padx=15,pady=10)

        self.button(
            botoes,"OTIMIZAR MEMÓRIA RAM",
            otimizar,"#18795e"
        ).pack(fill="x",pady=3,ipady=6)

        self.button(
            botoes,"PROGRAMAS CONSUMINDO MEMÓRIA",
            processos
        ).pack(fill="x",pady=3,ipady=6)

        atualizar()


if __name__=='__main__':
    root=tk.Tk();App(root);root.mainloop()
