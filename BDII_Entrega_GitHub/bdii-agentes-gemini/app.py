from accesos import sincronizar,previa,fallo_acceso,mensaje
from detector import detectar_dialecto
from cambios import vista_previa,sin_color
from tkinter import filedialog,messagebox,ttk
from tkinter.scrolledtext import ScrolledText
import tkinter as tk
import threading,queue,datetime,webbrowser,re
from pathlib import Path
from entorno import BASE,arrancar,dotenv_values
from remoto import Agentes,BASE_GOOGLE,MODELOS
import os,time
from flujo import Flujo

class Ventana:
    def __init__(self,root):
        self.root=root
        root.title('Persistencia políglota   /   Bases de Datos II')
        root.geometry('1100x720')
        root.minsize(920,580)
        self.q=queue.Queue()
        self.trabajo=None
        self.ocupado=False
        self.informe_inicial=""
        self.sql_fuente=""
        self.botones=[]
        self.textos={}
        self.campos=[]
        header=tk.Frame(root,bg='#123345',padx=20,pady=14)
        header.pack(fill='x')
        tk.Label(header,text='BD II    /    Agentes de datos',bg='#123345',fg='white',font=('Segoe UI',17,'bold')).pack(side='left')
        self.estado=tk.StringVar(value='Configura el servicio de IA antes de ejecutar')
        tk.Label(header,textvariable=self.estado,bg='#123345',fg='#9be7cc',font=('Segoe UI',10)).pack(side='right')
        barra=ttk.Frame(root,padding=12)
        barra.pack(fill='x')
        def boton(p,t,fn):
            b=ttk.Button(p,text=t,command=fn)
            b.pack(side='left',padx=4)
            self.botones.append(b)
            return b
        boton(barra,'Abrir SQL',self.abrir)
        ttk.Label(barra,text='Filas por tabla').pack(side='left',padx=5)
        self.n=ttk.Spinbox(barra,from_=1,to=50,width=4)
        self.n.set(5)
        self.n.pack(side='left')
        boton(barra,'Iniciar Docker',lambda:self.iniciar('docker'))
        boton(barra,'Ejecutar todo',lambda:self.iniciar('nuevo'))
        boton(barra,'Reanudar',lambda:self.iniciar('seguir'))
        boton(barra,'Guardar auditoría',self.guardar)
        boton(barra,'Ver grafo',lambda:webbrowser.open('http://localhost:17474'))
        self.progreso=ttk.Progressbar(root,mode='indeterminate')
        self.progreso.pack(fill='x',padx=16)
        self.tabs=ttk.Notebook(root)
        self.tabs.pack(fill='both',expand=True,padx=14,pady=8)
        conf=ttk.Frame(self.tabs,padding=18)
        self.tabs.add(conf,text=' Conexión ')
        ttk.Label(conf,text='Google Gemini  ·  Conexión directa',font=('Segoe UI',14,'bold')).pack(anchor='w')
        ttk.Label(conf,text='El SQL y los datos sintéticos se envían a Google. Usa solo ejercicios académicos.\nAnte 503 se probará otro modelo Gemini con nivel gratuito. La cuota depende de tu proyecto.',wraplength=840).pack(anchor='w',pady=8)
        ttk.Label(conf,text='Modelo preferido').pack(anchor='w')
        self.selector=ttk.Combobox(conf,values=MODELOS,state='readonly',width=45)
        self.selector.current(0)
        self.selector.pack(anchor='w',pady=4)
        ttk.Label(conf,text='Clave de Gemini · solo para esta sesión, o usa GEMINI_API_KEY').pack(anchor='w')
        self.clave=ttk.Entry(conf,width=80,show='*')
        self.clave.pack(anchor='w',pady=5)
        self.campos=[self.clave]
        fila=ttk.Frame(conf)
        fila.pack(anchor='w',pady=5)
        boton(fila,'Probar IA',lambda:self.iniciar('prueba'))
        boton(fila,'Sincronizar accesos',lambda:self.iniciar('sincronizar'))
        boton(fila,'Buscar .env anterior',lambda:self.iniciar('anterior'))
        ayuda={
            'Cambios':'Lee el diagnóstico al abrir el archivo. Al ejecutar, verás cada propuesta de Gemini y el SQL que validó el motor.',
            'SQL original':'Texto del archivo de entrada. La aplicación no modifica el archivo en disco.',
            'SQL revisado':'Propuesta durante la corrección. Consulta Cambios para comprobar si ya fue aceptada por el motor.',
            'Relacional':'Tablas de la base SQL con sus conteos y hasta tres filas de muestra por tabla.',
            'MongoDB':'Documentos leídos de MongoDB. Busca hijos_ para ver las copias embebidas y los identificadores para seguir referencias.',
            'Cassandra':'Filas agrupadas para una consulta. grupo es la partición, orden y fila_id ordenan, datos contiene la copia desnormalizada.',
            'Neo4j':'Nodos y relaciones leídos de Neo4j. Ver grafo abre el navegador. El identificador de ejecución distingue cada ensayo.',
            'Auditoría':'Evidencia de detección, catálogo y planes de modelado. Las consultas y muestras están en cada destino.'}
        for k in ['SQL original','Cambios','SQL revisado','Auditoría','Relacional','MongoDB','Cassandra','Neo4j']:
            panel=ttk.Frame(self.tabs)
            self.tabs.add(panel,text=' '+k+' ')
            ttk.Label(panel,text=ayuda[k],wraplength=840,padding=(8,5),foreground='#15546a').pack(anchor='w')
            self.textos[k]=ScrolledText(panel,font=('Consolas',10),wrap='word',height=12)
            self.textos[k].pack(fill='both',expand=True)
            self.textos[k].tag_configure('antes',background='#ffebeb',foreground='#832020')
            self.textos[k].tag_configure('despues',background='#dcf6e9',foreground='#0f5136')
            self.textos[k].tag_configure('titulo',font=('Consolas',11,'bold'),foreground='#125676')
            self.textos[k].config(state='disabled')
        self.textos['Registro']=ScrolledText(root,height=9,bg='#102d3c',fg='#d4eee9',font=('Consolas',10),wrap='word',state='disabled')
        self.textos['Registro'].pack(fill='x',padx=14,pady=(0,12))
        self.poner('Registro','Listo. Prueba la IA y abre un archivo .sql. Reanudar conserva el trabajo mientras la ventana siga abierta.')
        root.after(100,self.leer)
        root.protocol('WM_DELETE_WINDOW',self.cerrar)
    def cerrar(self):
        if self.ocupado: messagebox.showinfo('Proceso activo','Espera a que termine la operación antes de cerrar.'); return
        self.root.destroy()
    def poner(self,k,v):
        w=self.textos[k]
        w.config(state='normal')
        if k in ('SQL revisado','SQL original'): w.delete('1.0','end')
        if k=='Registro': v=datetime.datetime.now().strftime('%H:%M:%S  ')+v
        if k=='Cambios':
            for linea in v.splitlines():
                tag='antes' if linea.startswith('− Antes') else 'despues' if linea.startswith('+ Después') else 'titulo' if linea.startswith(('ARCHIVO ORIGINAL','DIAGNÓSTICO','GEMINI  /','VALIDACIÓN','SQLGLOT  /')) else ''
                w.insert('end',linea+'\n',tag)
        else: w.insert('end',v+'\n')
        w.see('end' if k=='Registro' else '1.0')
        w.config(state='disabled')
    def abrir(self):
        p=filedialog.askopenfilename(filetypes=[('Script SQL','*.sql')],initialdir=BASE/'ejemplos_sql')
        if not p:return
        try: s=Path(p).read_text(encoding='utf-8-sig')
        except Exception as e: messagebox.showerror('Lectura',str(e)); return
        if self.trabajo and self.trabajo.fase!=6 and not messagebox.askyesno('Cambiar script','¿Descartar la sesión pausada?'): return
        self.trabajo=None
        for nombre in ['Auditoría','Registro','Relacional','MongoDB','Cassandra','Neo4j']:
            w=self.textos[nombre]; w.config(state='normal'); w.delete('1.0','end'); w.config(state='disabled')
        self.sql_fuente=s
        self.poner('SQL original',s)
        self.poner('SQL revisado','')
        self.tabs.select(2)
        self.bloquear(True)
        def analizar():
            try: informe=vista_previa(s,Path(p).name)
            except Exception as e: informe='No se pudo completar el análisis previo. '+sin_color(e)[:500]
            self.emitir('previa',informe)
        threading.Thread(target=analizar,daemon=True).start()
        self.estado.set(Path(p).name[:42])
    def restaurar_previa(self):
        w=self.textos['Cambios']
        w.config(state='normal')
        w.delete('1.0','end')
        self.poner('Cambios',self.informe_inicial)
    def guardar(self):
        p=filedialog.asksaveasfilename(defaultextension='.md',initialfile='Evidencia_BDII.md')
        if p:
            try: Path(p).write_text('# Evidencia de ejecución · Bases de Datos II\n\n'+str(datetime.datetime.now())+' · '+('6/6 confirmado' if self.trabajo and self.trabajo.fase==6 else 'Ejecución parcial')+'\n\n'+'\n\n'.join('## '+k+'\n\n~~~\n'+v.get('1.0','end')+'~~~' for k,v in self.textos.items()),encoding='utf8')
            except OSError as ex: messagebox.showerror('Guardar',str(ex))
    def emitir(self,k,v): self.q.put((k,v))
    def bloquear(self,si):
        self.ocupado=si
        self.inicio=time.monotonic()
        self.ultimo=self.inicio
        for b in self.botones+self.campos+[self.n]: b.config(state='disabled' if si else 'normal')
        self.selector.config(state='disabled' if si else 'readonly')
        if si: self.progreso.start(15)
        else: self.progreso.stop()
    def iniciar(self,modo):
        clave=self.clave.get().strip() or os.getenv('GEMINI_API_KEY') or dotenv_values(BASE/'.env').get('GEMINI_API_KEY') or ''
        datos=[BASE_GOOGLE,self.selector.get(),clave]
        carpeta=None
        if modo in ('sincronizar','anterior'):
            if modo=='anterior':
                carpeta=filedialog.askdirectory(title='Selecciona la carpeta del proyecto que funcionó, donde está .env')
                if not carpeta: return
            fuente='la carpeta elegida' if carpeta else 'los contenedores de bdii-agentes'
            if not messagebox.askyesno('Verificar accesos','Se probarán las credenciales actuales. Si alguna falla, se consultará '+fuente+'. Solo las alternativas verificadas se guardarán en el .env actual. No se modifican las bases ni la clave de Gemini. ¿Continuar?'): return
        if modo=='nuevo':
            sql=self.sql_fuente
            if not sql.strip() or not self.n.get().isdigit() or not 1<=int(self.n.get())<=50:
                messagebox.showwarning('Entrada','Abre un SQL y selecciona entre 1 y 50 filas.'); return
            if self.trabajo and self.trabajo.fase!=6 and not messagebox.askyesno('Nueva ejecución','¿Reiniciar con otro identificador? Para conservar el avance usa Reanudar.'):return
            self.trabajo=Flujo(sql,int(self.n.get()),self.emitir)
            self.restaurar_previa()
            self.tabs.select(2)
            self.poner('SQL revisado','')
            for nombre in ['Auditoría','Registro','Relacional','MongoDB','Cassandra','Neo4j']:
                w=self.textos[nombre]; w.config(state='normal'); w.delete('1.0','end'); w.config(state='disabled')
        if modo=='seguir' and (not self.trabajo or self.trabajo.fase==6):
            messagebox.showinfo('Reanudar','No hay una ejecución pausada.'); return
        self.bloquear(True)
        self.estado.set('Procesando…')
        def worker():
            log=lambda x:self.emitir('Registro',x)
            try:
                if modo in ('sincronizar','anterior'):
                    sincronizar(log,carpeta)
                    fin='Accesos verificados · bases de datos'
                elif modo=='docker': arrancar(log); fin='Cinco servicios disponibles'
                else:
                    ia=Agentes(*datos,log)
                    if modo=='prueba':
                        r=ia.pedir('Conexión','Devuelve {"ok":true,"motivo":"Conexión verificada"}.',{})
                        if r.get('ok') is not True: raise ValueError('Respuesta de prueba inesperada')
                        fin='Prueba correcta · '+ia.modelo
                    else:
                        cred=arrancar(log)
                        if self.trabajo.fase<3:
                            motor,evidencia=detectar_dialecto(self.trabajo.original)
                            if self.trabajo.motor or not evidencia['empate']:
                                previa(self.trabajo.motor or motor,cred,log)
                        self.trabajo.ejecutar(ia,cred)
                        fin='6/6 · Flujo verificado'
                    self.emitir('modelo',ia.modelo)
                self.emitir('fin',fin)
            except Exception as ex:
                msg=mensaje(ex) if fallo_acceso(ex) else (str(ex) or type(ex).__name__)
                for secreto in [datos[2],*dotenv_values(BASE/'.env').values()]:
                    if secreto: msg=msg.replace(secreto,'[oculto]')
                self.emitir('error',msg[:1200])
        threading.Thread(target=worker,daemon=True).start()
    def leer(self):
        while not self.q.empty():
            k,v=self.q.get()
            if k=='previa':
                self.informe_inicial=v
                self.restaurar_previa()
                self.bloquear(False)
                self.estado.set('Archivo leído · revisa Cambios')
                continue
            if k=='Registro': self.ultimo=time.monotonic()
            if k=='modelo': self.selector.set(v); continue
            if k in ('fin','error'):
                self.bloquear(False)
                self.estado.set(v if k=='fin' else 'Operación pausada · revisa el registro')
                self.poner('Registro',v)
                if k=='fin' and v.startswith('6/6'):self.tabs.select(2)
            else:self.poner(k,v)
        if self.ocupado:
            ahora=time.monotonic()
            self.estado.set(f'En curso · {int(ahora-self.inicio)} s · Último evento hace {int(ahora-self.ultimo)} s')
        self.root.after(120,self.leer)

if __name__=='__main__':
    root=tk.Tk()
    Ventana(root)
    root.mainloop()
