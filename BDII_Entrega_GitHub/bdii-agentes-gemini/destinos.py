import json,re,hashlib
from decimal import Decimal
from pymongo import MongoClient,ReplaceOne
from neo4j import GraphDatabase
from entorno import docker
from remoto import Pausa

def texto(v):
    return json.dumps(v,default=str,ensure_ascii=False,sort_keys=True,separators=(',',':'))

def limpio(v):
    return json.loads(texto(v))

def clave(fila,cols):
    return texto([fila[k] for k in cols])

def seguro(nombre):
    if not isinstance(nombre,str) or not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,35}',nombre):
        raise Pausa('Nombre técnico inválido en el plan de IA: '+repr(nombre)[:60]+'. Reanuda para solicitar otro plan.')
    return nombre

def documentos(info,datos,plan):
    anidados=plan['embeber']
    if not isinstance(anidados,list): raise Pausa('Plan documental incorrecto.')
    docs={t:[dict(limpio(r),_id=clave(r,info[t]['PK'])) for r in filas] for t,filas in datos.items()}
    from graphlib import TopologicalSorter
    dependencias={t:set() for t in info}
    for t in anidados:
        if t not in info or len(info[t]['FK'])!=1: raise Pausa('Solo se pueden embeber hijos de un padre.')
        dependencias[info[t]['FK'][0]['padre']].add(t)
    for hijo in TopologicalSorter(dependencias).static_order():
        if hijo not in anidados: continue
        if hijo not in info or len(info[hijo]['FK'])!=1: raise Pausa('Solo se pueden embeber hijos de un padre.')
        fk=info[hijo]['FK'][0]
        for p in docs[fk['padre']]:
            p['hijos_'+hijo]=[dict(r) for r in docs[hijo] if clave(r,fk['columnas'])==clave(p,fk['destino'])]
    return docs

def mongo(run,cred,info,datos,ia,log,emit=None):
    plan=ia.pedir('MongoDB','Devuelve {"embeber":["nombre_tabla_hija"],"motivo":"..."}. Selecciona hijos dependientes con una sola FK para embeber como copia en su padre. Conservamos colecciones base y referencias por FK para los demás. Justifica por tabla.',info)
    docs=documentos(info,datos,plan)
    with MongoClient('127.0.0.1',27018,username='bdii',password=cred['MONGO_PASS'],authSource='admin',serverSelectionTimeoutMS=8000) as cli:
        for t,filas in docs.items():
            col=cli[run][t]
            col.bulk_write([ReplaceOne({'_id':r['_id']},r,upsert=True) for r in filas])
            total=col.count_documents({})
            if total!=len(filas): raise Pausa('Conteo documental distinto en '+t)
            if emit: emit('MongoDB',f'{run}.{t} · {total} documentos\n'+json.dumps(list(col.find().limit(3)),indent=2,ensure_ascii=False,default=str))
            log(f'{run}.{t} · {total} documentos · '+texto(col.find_one())[:450])
    return plan

def literal(x):
    return "'"+str(x).replace("'","''")+"'"

def cql(run,info,datos,plan):
    seguro(run)
    lineas=["CREATE KEYSPACE IF NOT EXISTS "+run+" WITH replication = {'class':'SimpleStrategy','replication_factor':1};"]
    nombres={}
    for i,(t,filas) in enumerate(datos.items()):
        p=plan['tablas'][t]
        part=p['particion']
        cluster=p['orden']
        if not part or not cluster or part not in filas[0] or cluster not in filas[0]: raise Pausa('Claves de consulta inválidas para '+t)
        nombre=run+'.t'+str(i)+'_'+re.sub('[^a-z0-9_]','_',t.lower())[:25]
        nombres[t]=nombre
        p.pop('consulta',None)
        p['consulta_ejecutada']=f"SELECT JSON * FROM {nombre} WHERE grupo = {literal(texto(filas[0][part]))} ORDER BY orden ASC LIMIT 3;"

        lineas.append(f'CREATE TABLE IF NOT EXISTS {nombre} (grupo text, orden text, fila_id text, datos text, PRIMARY KEY ((grupo),orden,fila_id));')
        for r in filas:
            doc=dict(r)
            for fk in info[t]['FK']:
                doc['padre_'+fk['padre']+'_'+'_'.join(fk['columnas'])]=next((a for a in datos[fk['padre']] if clave(a,fk['destino'])==clave(r,fk['columnas'])),None)
            values=[texto(r[part]),texto(r[cluster]),clave(r,info[t]['PK']),texto(doc)]
            lineas.append(f"INSERT INTO {nombre} (grupo,orden,fila_id,datos) VALUES ("+','.join(map(literal,values))+');')
        lineas.append('SELECT COUNT(*) AS total FROM '+nombre+';')
    return '\n'.join(lineas)+'\n',nombres

def cassandra(run,cred,info,datos,ia,log,emit=None):
    plan=ia.pedir('Cassandra','Para cada tabla describe en español la consulta de negocio sin escribir CQL ni JOIN ni ALLOW FILTERING. Devuelve {"tablas":{"tabla":{"particion":"columna","orden":"columna","objetivo":"..."}},"motivo":"..."}. Elige columnas reales escalares. Prefiere una FK para partición y PK para orden. Los datos incluirán copias de padres y una clave de desempate.',info)
    consulta,nombres=cql(run,info,datos,plan)
    salida=docker(['exec','-T','cassandra','cqlsh','--no-color'],consulta,timeout=240)
    conteos=re.findall(r'(?mi)^\s*total\s*\n-+\s*\n\s*(\d+)',salida)
    if list(map(int,conteos))!=[len(v) for v in datos.values()]: raise Pausa('Cassandra no confirmó todos los conteos. '+salida[-350:])
    consultas=[plan['tablas'][t]['consulta_ejecutada'] for t in nombres]
    lectura='\n'.join(consultas)+'\n'
    muestra=docker(['exec','-T','cassandra','cqlsh','--no-color'],lectura,timeout=180)
    bloques=re.split(r'(?m)^\s*\(\d+ rows?\)\s*$',muestra)
    if len(bloques)<len(consultas)+1 or any('fila_id' not in bloque for bloque in bloques[:len(consultas)]):
        raise Pausa('Faltan muestras de Cassandra. '+muestra[-300:])
    if emit: emit('Cassandra',texto(nombres)+'\n'+salida+'\n'+lectura+'\n'+muestra)
    for t,nombre in nombres.items(): log(f'{nombre} · {len(datos[t])} filas · '+texto(plan['tablas'][t]))
    return plan

def normal(v):
    if isinstance(v,(list,tuple)) and v: v=v[0]
    if isinstance(v,dict): v=next((v[k] for k in ('tipo','relacion','verbo','nombre') if k in v),None)
    if not isinstance(v,str): return v
    import unicodedata
    v=unicodedata.normalize('NFKD',v).encode('ascii','ignore').decode()
    v=re.sub('[^A-Za-z0-9]+','_',v).strip('_')
    if v[:1].isdigit(): v='R_'+v
    return v[:36]

def limpiar_plan(plan,info=None,puentes=()):
    if not isinstance(plan,dict): raise Pausa('Plan de grafo incorrecto. Reanuda para solicitar otro.')
    import unicodedata
    plan['etiquetas']={t:normal(v) for t,v in (plan.get('etiquetas') or {}).items()}
    plan['relaciones']={t:[normal(x) for x in (v if isinstance(v,list) else [v])] for t,v in (plan.get('relaciones') or {}).items()}
    crudos=plan.get('puentes') or {}
    plan['origen_puentes']={t:v.get('origen') for t,v in crudos.items() if isinstance(v,dict) and isinstance(v.get('origen'),str)}
    frases,verbos={},{}
    for t,v in crudos.items():
        if isinstance(v,(list,tuple)) and v: v=v[0]
        texto_ia=(v.get('frase') or v.get('tipo') or v.get('relacion') or '') if isinstance(v,dict) else v
        verbo=normal(v.get('tipo') or v.get('relacion') or v.get('verbo')) if isinstance(v,dict) else None
        if isinstance(texto_ia,str) and info and t in puentes:
            fa,fb=info[t]['FK']
            etq=[str(plan['etiquetas'].get(fk['padre'],'')).lower() for fk in (fa,fb)]
            plano=unicodedata.normalize('NFKD',texto_ia).encode('ascii','ignore').decode()
            fichas=plano.split()
            pos=[next((k for k,x in enumerate(fichas) if x.lower()==e),-1) if e else -1 for e in etq]
            if pos[0]>=0 and pos[1]>=0 and pos[0]!=pos[1]:
                frases[t]=plano
                resto=[x for k,x in enumerate(fichas) if k not in pos]
                if resto: verbo=normal('_'.join(resto))
        if verbo is None: verbo=normal(texto_ia if isinstance(texto_ia,str) else v)
        verbos[t]=verbo
    plan['frase_puentes']=frases
    plan['puentes']=verbos
    return plan

def prop(v):
    if isinstance(v,Decimal): return float(v)
    v=limpio(v)
    return v if isinstance(v,(str,bool,int,float)) else texto(v)

def puentes_de(info):
    """Tabla puente: exactamente dos FK, PK formada solo por columnas de esas FK y ninguna tabla la referencia."""
    referidas={fk['padre'] for t in info for fk in info[t]['FK']}
    return [t for t,m in info.items()
            if len(m['FK'])==2 and m['PK'] and t not in referidas
            and set(m['PK'])<={c for fk in m['FK'] for c in fk['columnas']}]

def grafo(run,cred,info,datos,ia,log,emit=None):
    puentes=puentes_de(info)
    plan=ia.pedir('Neo4j','Devuelve {"etiquetas":{"tabla":"Entidad"},"relaciones":{"tabla_hija":["TIPO_FK1","TIPO_FK2"]},"puentes":{"tabla_puente":"EtiquetaSujeto VERBO EtiquetaObjeto"},"motivo":"..."}. Etiquetas únicas para todas las tablas que NO son puente, tipos en el orden de las FK del hijo. La flecha va siempre del PADRE al HIJO. Elige verbos activos que se lean desde el padre hacia el hijo. Comprueba cada frase de izquierda a derecha. Ejemplos Cliente REALIZA Pedido, Pedido CONTIENE Detalle, Programa AGRUPA Estudiante. Evita invertir sujeto y objeto. Las tablas de "puentes_detectados" NO son nodos: cada una se convierte en una relación dirigida entre sus dos padres, del padre que es el sujeto del verbo hacia el otro, y sus demás columnas pasan a ser propiedades de esa relación. Para cada una devuelve en "puentes" una sola frase con la etiqueta exacta del nodo sujeto, el verbo activo y la etiqueta exacta del nodo objeto, por ejemplo Estudiante MATRICULADO_EN Curso. Esa frase decide el sentido de la flecha, así que debe leerse correcta de izquierda a derecha. No le des etiqueta ni entrada en "relaciones". En "motivo" explica en una o dos frases qué nodos y relaciones creas y por qué. Solo letras ASCII, dígitos y guion bajo, inicia con letra, máximo 36 caracteres.',{'catalogo':info,'puentes_detectados':puentes})
    limpiar_plan(plan,info,puentes)
    for intento in range(2):
        lecturas=[(fk['padre'],plan['relaciones'][t][i],t)
                  for t in datos if t not in puentes for i,fk in enumerate(info[t]['FK'])]
        inversas=[x for x in lecturas if x[1].upper() in ('TIENE_'+plan['etiquetas'][x[0]].upper(), 'PERTENECE_A') and x[0]!=x[2]]
        if not inversas: break
        if intento: raise Pausa('Gemini mantuvo relaciones ambiguas en el grafo. Usa Reanudar.')
        plan=ia.pedir('Revisión de Neo4j','Devuelve el plan completo con etiquetas, relaciones, puentes y motivo. Corrige las frases inversas conservando el orden de FK. El sujeto es el padre y el objeto es el hijo. Usa verbos activos de dominio y evita PERTENECE_A y TIENE_<nombre del padre>. Conserva todas las entidades originales y las relaciones de las tablas puente. Solo identificadores ASCII.',{'plan':plan,'frases_inversas':inversas,'catalogo':info,'puentes_detectados':puentes})
        limpiar_plan(plan,info,puentes)
    def sentido(t):
        fa,fb=info[t]['FK']
        import unicodedata
        f=unicodedata.normalize('NFKD',str(plan.get('frase_puentes',{}).get(t) or '')).encode('ascii','ignore').decode().lower()
        pos=lambda fk:f.find(str(plan['etiquetas'].get(fk['padre'],'')).lower()) if plan['etiquetas'].get(fk['padre']) else -1
        pa,pb=pos(fa),pos(fb)
        if pa>=0 and pb>=0 and pa!=pb: return (fa,fb) if pa<pb else (fb,fa)
        o=str(plan.get('origen_puentes',{}).get(t) or '').strip().lower()
        nombres=lambda fk:{fk['padre'].lower(),str(plan['etiquetas'].get(fk['padre'],'')).lower()}
        if o in nombres(fb) and o not in nombres(fa): return (fb,fa)
        if o in nombres(fa) and o not in nombres(fb): return (fa,fb)
        return None
    def orden(t): return sentido(t) or tuple(info[t]['FK'])
    labels={t:seguro(plan['etiquetas'][t]) for t in datos if t not in puentes}
    if len(set(labels.values()))!=len(labels): raise Pausa('Etiquetas de nodos repetidas.')
    tipos_puente=plan.get('puentes') or {}
    for t in puentes:
        if t not in tipos_puente: raise Pausa('Gemini no nombró la relación de la tabla puente '+t+'. Usa Reanudar.')
        seguro(tipos_puente[t])
    for t in puentes:
        fa,fb=info[t]['FK']
        if sentido(t) is None and labels[fa['padre']]!=labels[fb['padre']]:
            r=ia.pedir('Sentido de la tabla puente '+t,'Devuelve {"sujeto":"<una de las dos etiquetas>"}. La relación de la tabla puente se llamará '+tipos_puente[t]+'. Elige cuál de las dos entidades es el sujeto para que la frase "Sujeto '+tipos_puente[t]+' Objeto" se lea correcta de izquierda a derecha. Responde solo con una de las etiquetas dadas.',{'verbo':tipos_puente[t],'etiquetas':[labels[fa['padre']],labels[fb['padre']]],'tabla_puente':t})
            if isinstance(r,dict) and isinstance(r.get('sujeto'),str): plan['origen_puentes'][t]=r['sujeto']
    plan['sentido']='Padre → hijo'
    plan['lectura']=[labels[fk['padre']]+' → '+seguro(plan['relaciones'][t][i])+' → '+labels[t]
                     for t in datos if t not in puentes for i,fk in enumerate(info[t]['FK'])]
    for t in puentes:
        a,b=orden(t)
        atributos=[c for c in info[t]['columnas'] if c not in {x for fk in info[t]['FK'] for x in fk['columnas']}]
        plan['lectura'].append(labels[a['padre']]+' → '+tipos_puente[t]+(' {'+', '.join(atributos)+'}' if atributos else '')+' → '+labels[b['padre']]+'   (tabla puente '+t+')')
    for t in puentes: log('Tabla puente '+t+' · '+plan['lectura'][-len(puentes):][puentes.index(t)])
    def escribir(tx):
        edges=0
        for t,filas in datos.items():
            if t in puentes: continue
            rows=[{'id':clave(r,info[t]['PK']),'d':{k:prop(v) for k,v in r.items() if v is not None}} for r in filas]
            tx.run('UNWIND $rows AS r MERGE (n:RegistroBDII:'+labels[t]+' {_run:$run,_tabla:$t,_pk:r.id}) SET n += r.d',rows=rows,run=run,t=t).consume()
        for t,filas in datos.items():
            if t in puentes: continue
            for i,fk in enumerate(info[t]['FK']):
                rel=seguro(plan['relaciones'][t][i])
                destino=fk['padre']
                index={clave(p,fk['destino']):clave(p,info[destino]['PK']) for p in datos[destino]}
                pares=[{'a':clave(f,info[t]['PK']),'b':index[clave(f,fk['columnas'])]} for f in filas if all(f[k] is not None for k in fk['columnas'])]
                edges+=len(pares)
                tx.run('UNWIND $pares AS p MATCH (a:RegistroBDII {_run:$run,_tabla:$t,_pk:p.a}), (b:RegistroBDII {_run:$run,_tabla:$padre,_pk:p.b}) MERGE (b)-[r:'+rel+' {_fk:$fk}]->(a) SET r.origen=$padre',pares=pares,run=run,t=t,padre=destino,fk=','.join(fk['columnas'])).consume()
        for t in puentes:
            fa,fb=orden(t)
            ocultas={c for fk in info[t]['FK'] for c in fk['columnas']}
            idx=[{clave(p,fk['destino']):clave(p,info[fk['padre']]['PK']) for p in datos[fk['padre']]} for fk in (fa,fb)]
            pares=[{'a':idx[0][clave(f,fa['columnas'])],'b':idx[1][clave(f,fb['columnas'])],'pk':clave(f,info[t]['PK']),
                    'd':{k:prop(v) for k,v in f.items() if k not in ocultas and v is not None}} for f in datos[t]]
            edges+=len(pares)
            tx.run('UNWIND $pares AS p MATCH (a:RegistroBDII {_run:$run,_tabla:$ta,_pk:p.a}), (b:RegistroBDII {_run:$run,_tabla:$tb,_pk:p.b}) MERGE (a)-[r:'+seguro(tipos_puente[t])+' {_run:$run,_tabla:$t,_pk:p.pk}]->(b) SET r += p.d',pares=pares,run=run,ta=fa['padre'],tb=fb['padre'],t=t).consume()
        row=tx.run('MATCH (n:RegistroBDII {_run:$run}) OPTIONAL MATCH (n)-[r]->() RETURN count(DISTINCT n) AS nodos,count(r) AS enlaces',run=run).single()
        if row['nodos']!=sum(len(f) for t,f in datos.items() if t not in puentes) or row['enlaces']!=edges: raise Pausa('Conteo de grafo incorrecto.')
        return dict(row)
    with GraphDatabase.driver('bolt://127.0.0.1:17687',auth=('neo4j',cred['NEO_PASS']),connection_timeout=8,max_transaction_retry_time=10) as d:
        with d.session() as s:
            total=s.execute_write(escribir)
            log('Grafo verificado · '+texto(total))
            if emit:
                muestra=s.run('MATCH (n:RegistroBDII {_run:$run}) OPTIONAL MATCH (n)-[r]->(m) RETURN n._tabla AS origen, n._pk AS id, type(r) AS relacion, properties(r) AS p, m._tabla AS destino, m._pk AS id_destino LIMIT 50',run=run).data()
                def con_props(a):
                    p={k:v for k,v in (a['p'] or {}).items() if not k.startswith('_') and k!='origen'}
                    return (a['relacion'] or '')+(' '+texto(p) if p else '')
                emit('Neo4j',texto(total)+'\n'+'\n'.join(f"{a['origen']} {a['id']}   —  {con_props(a)}  →   {a['destino'] or ''} {a['id_destino'] or ''}" for a in muestra))
    log("Neo4j Browser · MATCH (n:RegistroBDII {_run:'"+run+"'}) OPTIONAL MATCH (n)-[r]->(m) RETURN n,r,m")
    return plan