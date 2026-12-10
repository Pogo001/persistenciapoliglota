from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
import sys, subprocess, threading, queue, hashlib, os
base=Path(__file__).resolve().parent
os.chdir(base)
root=tk.Tk()
root.title('BD II  ·  Preparación')
root.geometry('520x180')
ttk.Label(root,text='Preparar la aplicación',font=('Segoe UI',16,'bold')).pack(pady=12)
estado=tk.StringVar(value='Se instalarán las dependencias en una carpeta privada del proyecto.')
ttk.Label(root,textvariable=estado,wraplength=470).pack()
q=queue.Queue()
def preparar():
    try:
        flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
        def ejecutar(*cmd):
            r=subprocess.run(cmd,capture_output=True,encoding='utf-8',errors='replace',creationflags=flags,timeout=600)
            if r.returncode: raise RuntimeError((r.stderr or r.stdout)[-1000:])
        if not all((base/f).is_file() for f in ['requirements.txt','app.py','docker-compose.yml']):
            raise RuntimeError('Faltan archivos. Cierra la ventana, usa Extraer todo en el ZIP y abre Inicio.pyw desde la carpeta extraída.')
        v=base/'.venv' 
        py=v/'Scripts/python.exe'
        firma=hashlib.sha256((base/'requirements.txt').read_bytes()).hexdigest()
        marca=v/'instalado.txt'
        if not py.exists():
            ejecutar(str(Path(sys.executable).with_name('python.exe')),'-m','venv',str(v))
        if not marca.exists() or marca.read_text()!=firma:
            ejecutar(str(py),'-m','pip','install','--disable-pip-version-check','-r','requirements.txt')
        ejecutar(str(py),'-c','import app, tkinter, pymysql, pg8000.dbapi')
        marca.write_text(firma)
        subprocess.Popen([str(v/'Scripts/pythonw.exe'),str(base/'app.py')],cwd=base,creationflags=flags)
        q.put(None)
    except Exception as e: q.put(str(e))
def comprobar():
    if q.empty(): root.after(120,comprobar); return
    e=q.get()
    if e is None: root.destroy(); return
    messagebox.showerror('Preparación incompleta',e)
    estado.set('Revisa el mensaje de preparación. Puedes volver a intentar.')
    boton.config(state='normal')
def iniciar():
    boton.config(state='disabled')
    estado.set('Preparando Python y comprobando bibliotecas… Puede tardar varios minutos.')
    threading.Thread(target=preparar,daemon=True).start()
    root.after(120,comprobar)
boton=ttk.Button(root,text='Preparar y abrir',command=iniciar)
boton.pack(pady=18)
root.mainloop()
