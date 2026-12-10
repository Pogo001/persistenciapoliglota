"""Análisis previo de solo lectura y trazabilidad de los cambios del DDL."""
import re
from difflib import SequenceMatcher
from sqlglot import Dialect
from detector import detectar_dialecto,validar_sql

def sin_color(s):
    return re.sub(r'\x1b\[[0-9;]*m','',str(s))

def diagnostico(err):
    s=sin_color(err).strip()
    pos=re.search(r'Line (\d+), Col: (\d+)',s)
    lugar=f'Línea {pos[1]}, columna {pos[2]} · ' if pos else ''
    if 'Expecting )' in s:
        return lugar+'Falta un paréntesis de cierre «)».'
    return lugar+s[:800]

def vista_previa(sql,nombre):
    motor,e=detectar_dialecto(sql)
    titulo='PostgreSQL' if motor=='postgres' else 'MySQL'
    if e['empate']: titulo='Sin determinar · empate de evidencias'
    lineas=['ARCHIVO ORIGINAL  /  '+nombre,
            f'{len(sql.splitlines())} líneas · Motor probable: {titulo}',
            f"PostgreSQL {e['puntos_postgres']} puntos · MySQL {e['puntos_mysql']} puntos"]
    pistas=[str(k) for m in ('postgres','mysql') for k in e['patrones_'+m]]
    lineas.append('Pistas: '+(', '.join(pistas) or 'ninguna concluyente'))
    tokens=Dialect.get_or_raise(motor).tokenize(sql)
    tablas=[]; referencias=[]; actual=None; inserts=0
    for i,t in enumerate(tokens):
        clase=t.token_type.name
        if clase=='SEMICOLON': actual=None
        if clase=='INSERT': inserts+=1
        if clase=='TABLE' and i and any(a.token_type.name=='CREATE' for a in tokens[max(0,i-3):i]):
            j=i+1
            if [a.text.upper() for a in tokens[j:j+3]]==['IF','NOT','EXISTS']: j+=3
            if j<len(tokens):
                actual=tokens[j].text
                tablas.append(actual)
        if clase=='REFERENCES' and actual and i+1<len(tokens):
            referencias.append(actual+' referencia a '+tokens[i+1].text)
    lineas+=['',f'Tablas detectadas ({len(tablas)}): '+(', '.join(tablas) or 'ninguna'),
            'Referencias declaradas: '+(' · '.join(referencias) or 'ninguna detectada'),
            f'Sentencias INSERT detectadas: {inserts}']
    if not inserts: lineas.append('El poblado sintético se realiza después de validar el esquema.')
    fallos=[]
    for m in (['postgres','mysql'] if e['empate'] else [motor]):
        ok,err=validar_sql(sql,m)
        if not ok: fallos.append(m+' · '+diagnostico(err))
    lineas+=['','DIAGNÓSTICO ANTES DE EJECUTAR',*fallos] if fallos else ['','DIAGNÓSTICO ANTES DE EJECUTAR','SQLGlot acepta la sintaxis. Falta comprobarla en el motor.']
    lineas+=['Lectura preliminar. El archivo se conserva intacto. Las PK y FK se confirman al ejecutar.']
    return '\n'.join(lineas)

def diferencias(antes,despues):
    a=antes.splitlines(); b=despues.splitlines()
    salida=[]
    for op,i,j,k,l in SequenceMatcher(None,a,b,autojunk=True).get_opcodes():
        if op=='equal': continue
        if j-i==l-k==1 and max(len(a[i]),len(b[k]))<2500:
            for tipo,x,y,u,v in SequenceMatcher(None,a[i],b[k],autojunk=False).get_opcodes():
                if tipo=='insert': salida.append(f'  Línea {i+1} · Añadido en columna {x+1}: «{b[k][u:v]}»')
                if tipo=='delete': salida.append(f'  Línea {i+1} · Eliminado desde columna {x+1}: «{a[i][x:y]}»')
        salida.extend(f'− Antes L{z+1}  {a[z]}' for z in range(i,j))
        salida.extend(f'+ Después L{z+1}  {b[z]}' for z in range(k,l))
    return '\n'.join(salida) or 'Sin diferencias de contenido por línea.'

def propuesta(numero,modelo,antes,despues,motivo):
    return f'\nGEMINI  /  PROPUESTA {numero}  ·  {modelo}\n{motivo}\n'+diferencias(antes,despues)

def verificado(sql,final,n,motor):
    lineas=['','VALIDACIÓN CONFIRMADA  /  '+motor]
    lineas.append('El motor aceptó el DDL en una base temporal. '+('Se aplicó la última propuesta de Gemini.' if n else 'No fue necesario solicitar una corrección a Gemini.'))
    if sql.strip()!=final.strip():
        lineas+=['','SQLGLOT  /  NORMALIZACIÓN PARA EL MOTOR','Comparación entre la última entrada y el SQL ejecutado.']
        if re.search(r'\b(?:SMALL|BIG)?SERIAL\b',sql,re.I) and 'AS IDENTITY' in final.upper():
            lineas.append('SQLGlot expresó el autoincremento de SERIAL con una columna de identidad. Este cambio es independiente del error de sintaxis.')
        lineas.append(diferencias(sql,final))
    return '\n'.join(lineas)
