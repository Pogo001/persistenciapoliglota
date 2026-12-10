"""Comprobación de solo lectura. La sincronización solo modifica el .env del proyecto."""
import os,re,tempfile
from pathlib import Path
from dotenv import dotenv_values
from entorno import BASE,docker,KEYS
from relacional import motor_db
from remoto import Pausa

CAMPOS={'PG_PASS':('postgres','POSTGRES_PASSWORD'),'MY_PASS':('mysql','MYSQL_PASSWORD'),
        'ROOT_PASS':('mysql','MYSQL_ROOT_PASSWORD'),'MONGO_PASS':('mongo','MONGO_INITDB_ROOT_PASSWORD'),
        'NEO_PASS':('neo4j','NEO4J_AUTH')}
NOMBRES=dict(zip(KEYS,['PostgreSQL bdii','MySQL bdii','MySQL root','MongoDB','Neo4j']))

def codigo_error(ex):
    orig=getattr(ex,'orig',ex)
    arg=orig.args[0] if getattr(orig,'args',None) else ''
    return str((arg.get('C') if isinstance(arg,dict) else getattr(orig,'sqlstate',None)) or (arg if isinstance(arg,int) else ''))

def fallo_acceso(ex):
    return codigo_error(ex) in ('28P01','28000','1045','1044','1698') or 'password authentication failed' in str(ex).lower()

def mensaje(ex):
    if fallo_acceso(ex):
        return 'Acceso rechazado ('+(codigo_error(ex) or 'autenticación')+'). Abre Conexión → Sincronizar accesos. No se envió este error a Gemini.'
    return 'No se pudo abrir la conexión. Comprueba el servicio y el puerto en Docker Desktop.'

def comprobar(k,v):
    if not v: raise Pausa('Falta la credencial.')
    if k in ('PG_PASS','MY_PASS','ROOT_PASS'):
        pg=k=='PG_PASS'
        db=motor_db('postgres' if pg else 'mysql',{},'taller','root' if k=='ROOT_PASS' else 'bdii',v)
        try:
            with db.connect() as c:
                if c.exec_driver_sql('SELECT 1').scalar()!=1: raise Pausa('No se recibió respuesta.')
        finally: db.dispose()
    elif k=='MONGO_PASS':
        from pymongo import MongoClient
        with MongoClient('127.0.0.1',27018,username='bdii',password=v,authSource='admin',serverSelectionTimeoutMS=5000,connectTimeoutMS=5000,socketTimeoutMS=5000) as c:
            c.admin.command('ping')
    elif k=='NEO_PASS':
        from neo4j import GraphDatabase
        with GraphDatabase.driver('bolt://127.0.0.1:17687',auth=('neo4j',v),connection_timeout=5,connection_acquisition_timeout=8,max_transaction_retry_time=0) as d:
            d.verify_connectivity()
    else: raise ValueError('Campo desconocido')

def previa(m,cred,log):
    k='PG_PASS' if m=='postgres' else 'ROOT_PASS'
    log('Verificando inicio de sesión · '+NOMBRES[k])
    try: comprobar(k,cred.get(k))
    except Exception as ex: raise Pausa(NOMBRES[k]+' · '+mensaje(ex)) from None
    log('Acceso verificado · '+NOMBRES[k])

def del_contenedor(k):
    servicio,var=CAMPOS[k]
    valor=docker(['exec','-T',servicio,'printenv',var],timeout=10).strip()
    if k=='NEO_PASS': valor=valor.removeprefix('neo4j/')
    return valor

def guardar(path,cambios,original):
    if not cambios: return
    texto=original.decode('utf-8-sig')
    for k,v in cambios.items():
        if k not in CAMPOS or not re.fullmatch(r'[A-Za-z0-9._~-]{8,256}',v):
            raise Pausa('Formato inesperado. Se conservó la configuración anterior.')
        patron=r'(?m)^[ \t]*(?:export[ \t]+)?'+k+r'[ \t]*=[^\r\n]*'
        if re.search(patron,texto): texto=re.sub(patron,k+'='+v,texto)
        else: texto+='\n'+k+'='+v+'\n'
    fd,nombre=tempfile.mkstemp(dir=path.parent,prefix='.env.',suffix='.tmp')
    try:
        with os.fdopen(fd,'wb') as f: f.write(texto.encode('utf-8'))
        if (path.read_bytes() if path.exists() else b'')!=original:
            raise Pausa('El archivo cambió durante la prueba. Vuelve a comprobar los accesos.')
        os.replace(nombre,path)
    finally:
        Path(nombre).unlink(missing_ok=True)

def sincronizar(log,carpeta=None):
    path=BASE/'.env'
    original=path.read_bytes() if path.exists() else b''
    actual=dotenv_values(path,interpolate=False,encoding='utf-8-sig')
    antiguo={}
    if carpeta:
        fuente=Path(carpeta)/'.env'
        if not fuente.is_file(): raise Pausa('La carpeta seleccionada no contiene .env. Elige la que usaste en la ejecución exitosa.')
        antiguo=dotenv_values(fuente,interpolate=False,encoding='utf-8-sig')
    cambios={}; pendientes=[]
    for k in KEYS:
        log('Probando · '+NOMBRES[k])
        try:
            comprobar(k,actual.get(k))
            log(NOMBRES[k]+' · acceso actual correcto')
            continue
        except Exception: pass
        try:
            candidato=antiguo.get(k) if carpeta else del_contenedor(k)
            if not candidato or candidato==actual.get(k): raise Pausa('Sin alternativa.')
            comprobar(k,candidato)
            cambios[k]=candidato
            log(NOMBRES[k]+' · alternativa verificada')
        except Exception:
            pendientes.append(NOMBRES[k])
            log(NOMBRES[k]+' · pendiente. No se modificó este acceso.')
    guardar(path,cambios,original)
    log(f'Accesos actualizados en .env: {len(cambios)}. Las bases no se modificaron.')
    if pendientes: raise Pausa('Pendientes: '+', '.join(pendientes)+'. Comprueba Docker y usa «Buscar .env anterior» con la carpeta que funcionó.')
