"""Consulta de solo lectura para usar incluso mientras el programa está ocupado."""
import tkinter as tk
from tkinter import ttk
import subprocess,threading,queue,json,datetime
q=queue.Queue()
root=tk.Tk()
root.title('BD II · Diagnóstico sin reiniciar Docker')
root.geometry('670x380')
ttk.Label(root,text='Docker Desktop   /   bdii-agentes',font=('Segoe UI',15,'bold')).pack(anchor='w',padx=16,pady=15)
tabla=ttk.Treeview(root,columns=('motor','estado','salud'),show='headings',height=5)
for k,t in zip(tabla['columns'],['Motor','Estado','Salud']):
    tabla.heading(k,text=t)
    tabla.column(k,width=175,anchor='center')
tabla.pack(fill='x',padx=16)
mensaje=tk.StringVar()
ttk.Label(root,textvariable=mensaje,wraplength=620).pack(padx=16,pady=12,anchor='w')
def ejecutar():
    try:
        r=subprocess.run(['docker','ps','-a','--filter','label=com.docker.compose.project=bdii-agentes','--format','{{.Label "com.docker.compose.service"}}|{{.State}}|{{.Status}}'],timeout=18,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),capture_output=True,encoding='utf8',errors='replace')
        if r.returncode: raise RuntimeError('Docker Desktop no responde correctamente. Comprueba su estado en la ventana de Docker.')
        datos={}
        for linea in r.stdout.splitlines():
            nombre,estado,salud=linea.split('|',2)
            datos[nombre]=(estado,'healthy' if '(healthy)' in salud else salud)
        q.put(datos)
    except subprocess.TimeoutExpired:q.put('Docker no respondió en 18 segundos. Revisa si Docker Desktop indica que el motor está activo.')
    except Exception as e:q.put(str(e))
def leer():
    if q.empty(): root.after(120,leer);return
    b.config(state='normal')
    r=q.get()
    if isinstance(r,str):mensaje.set(r);return
    pendientes=[]
    for n in ('postgres','mysql','mongo','cassandra','neo4j'):
        estado,salud=r.get(n,('ausente','—'))
        if (estado,salud)!=('running','healthy'): pendientes.append(n)
        tabla.insert('','end',values=(n,estado,salud))
    mensaje.set(datetime.datetime.now().strftime('%H:%M:%S')+'  ·  '+('Revisar en Docker Desktop · '+', '.join(pendientes) if pendientes else '5/5 listos. Si la ventana anterior sigue esperando, la demora puede estar en Docker Compose.'))
def iniciar():
    b.config(state='disabled')
    tabla.delete(*tabla.get_children())
    mensaje.set('Consultando contenedores sin modificarlos…')
    threading.Thread(target=ejecutar,daemon=True).start()
    root.after(120,leer)
b=ttk.Button(root,text='Actualizar diagnóstico',command=iniciar)
b.pack()
iniciar()
root.mainloop()
