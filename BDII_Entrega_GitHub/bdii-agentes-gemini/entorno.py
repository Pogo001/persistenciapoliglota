"""Arranque reproducible desde Windows. No elimina contenedores ni volúmenes."""
from pathlib import Path
import os, secrets, subprocess, sys

BASE = Path(__file__).resolve().parent
KEYS = ['PG_PASS','MY_PASS','ROOT_PASS','MONGO_PASS','NEO_PASS']

def configurar(path):
    if not path.exists():
        with path.open('x',encoding='utf8') as f:
            for key in KEYS:
                f.write(f'{key}={secrets.token_hex(16)}\n')
    data = dict(line.split('=',1) for line in path.read_text(encoding='utf-8-sig').splitlines() if '=' in line)
    if any(not data.get(k,'').strip() for k in KEYS):
        raise ValueError('El archivo .env existente está incompleto. Revisa .env.example sin reemplazar contraseñas ya utilizadas.')

from dotenv import dotenv_values

def docker(args,entrada=None,timeout=600):
    try:
        r=subprocess.run(['docker','compose',*args],cwd=BASE,input=entrada,
            encoding='utf8',errors='replace',capture_output=True,timeout=timeout,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except FileNotFoundError:
        raise RuntimeError('Abre Docker Desktop y verifica su instalación.') from None
    except subprocess.TimeoutExpired:
        raise RuntimeError(f'Docker no respondió en {timeout} s durante {args[0]}. Revisa Docker Desktop y el proyecto bdii-agentes.') from None
    if r.returncode or ('cqlsh' in args and any(x in r.stderr for x in ['Error','Exception','InvalidRequest','Unauthorized','Failed'])):
        raise RuntimeError((r.stderr+' '+r.stdout)[-1000:])
    return r.stdout

import json,time
GRUPOS=(('postgres','mysql','mongo'),('cassandra',),('neo4j',))
MOTORES=sum(GRUPOS,())

def estados():
    raw=docker(['ps','--all','--format','json'],timeout=20).strip()
    try:
        filas=json.loads(raw) if raw.startswith('[') else [json.loads(s) for s in raw.splitlines() if s.strip()]
        return {f['Service']:(str(f.get('State') or '').lower(),str(f.get('Health') or '').lower()) for f in filas if f.get('Service') in MOTORES}
    except (ValueError,TypeError,AttributeError,KeyError) as e:
        raise RuntimeError('Docker devolvió un estado ilegible. Revisa bdii-agentes en Docker Desktop.') from e

def estado(res,n):
    s,h=res.get(n,('ausente',''))
    if s=='running' and h=='healthy': return 'listo'
    return (s+' '+h).strip()

def resumen(res,grupo=MOTORES):
    return ' | '.join(n+' · '+estado(res,n) for n in grupo)

def arrancar(log):
    configurar(BASE/'.env')
    log('Consultando los cinco motores de bdii-agentes…')
    res=estados()
    log(resumen(res))
    if all(estado(res,n)=='listo' for n in MOTORES):
        log('Docker 5/5 · Se reutilizan los contenedores activos.')
        return dotenv_values(BASE/'.env')
    for grupo in GRUPOS:
        faltan=[n for n in grupo if n not in res]
        parados=[n for n in grupo if res.get(n,('',))[0] in ('created','exited')]
        if parados:
            log('Arrancando contenedores detenidos · '+', '.join(parados))
            docker(['start',*parados],timeout=75)
        if faltan:
            log('Creando solo los servicios ausentes · '+', '.join(faltan)+'. Docker puede descargar imágenes.')
            docker(['up','-d','--no-deps','--no-recreate',*faltan],timeout=900)
        if parados or faltan: res=estados()
        inicio=time.monotonic()
        while not all(estado(res,n)=='listo' for n in grupo):
            pendientes=[n for n in grupo if estado(res,n)!='listo']
            info=resumen(res,pendientes)
            segundos=int(time.monotonic()-inicio)
            if segundos>=180 or any(res.get(n,('', ''))[0] in ('paused','dead','exited','removing') or res.get(n,('', ''))[1]=='unhealthy' for n in pendientes):
                raise RuntimeError('Docker pendiente · '+info+'. Revisa esos servicios en Docker Desktop → bdii-agentes → Logs. No borres los volúmenes.')
            log(f'Docker · {segundos} s · {info}')
            time.sleep(5)
            res=estados()
    if not all(estado(res,n)=='listo' for n in MOTORES):
        raise RuntimeError('Un servicio cambió de estado · '+resumen(res))
    log('Docker 5/5 · Servicios listos.')
    return dotenv_values(BASE/'.env')
