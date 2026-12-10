import re, secrets, datetime, decimal, uuid, json
from contextlib import contextmanager
import sqlalchemy as sa
from sqlalchemy.engine import URL
from sqlalchemy.pool import NullPool
from sqlalchemy.exc import DBAPIError
import sqlglot
from sqlglot import exp
from remoto import Pausa

def sentencias(sql,motor):
    items=[x for x in sqlglot.parse(sql,read=motor) if x and not isinstance(x,exp.Semicolon)]
    if not items: raise ValueError('DDL vacío.')
    out=[]
    for x in items:
        if not ((isinstance(x,exp.Create) and x.kind in ('TABLE','INDEX')) or
                (isinstance(x,exp.Alter) and x.args.get('kind')=='TABLE' and
                 all(isinstance(a,exp.AddConstraint) for a in x.args.get('actions',[])))):
            raise ValueError('Solo se admite CREATE TABLE, CREATE INDEX y ALTER TABLE ADD CONSTRAINT.')
        if any(t.db or t.catalog for t in x.find_all(exp.Table)) or x.find(exp.Select,exp.Command,exp.Drop,exp.Delete,exp.Update,exp.Insert):
            raise ValueError('El DDL debe limitarse al esquema de la ejecución.')
        if isinstance(x,exp.Create) and x.kind=='TABLE' and not isinstance(x.this,exp.Schema):
            raise ValueError('Se requiere la definición de columnas de cada tabla.')
        out.append(x.sql(dialect=motor,comments=False))
    return out

def motor_db(m,cred,base,usuario,clave):
    pg=m=='postgres'
    url=URL.create('postgresql+pg8000' if pg else 'mysql+pymysql',username=usuario,password=clave,
                   host='127.0.0.1',port=15432 if pg else 13306,database=base)
    return sa.create_engine(url,poolclass=NullPool,connect_args=({'timeout':30} if pg else {'connect_timeout':8}),hide_parameters=True)

@contextmanager
def aislado(m,cred,nombre,temporal):
    if not re.fullmatch('bd[a-f0-9]{12}',nombre): raise ValueError('Identificador interno inválido.')
    pg=m=='postgres'
    admin=motor_db(m,cred,'taller','bdii' if pg else 'root',cred['PG_PASS' if pg else 'ROOT_PASS'])
    user='u'+nombre
    pwd=secrets.token_hex(18)
    cuenta=user if pg else f"'{user}'@'%'"
    creado=rol=ok=False
    with admin.connect().execution_options(isolation_level='AUTOCOMMIT') as a:
        try:
            a.exec_driver_sql('CREATE DATABASE '+nombre)
            creado=True
            a.exec_driver_sql(f"CREATE ROLE {user} LOGIN PASSWORD '{pwd}'" if pg else f"CREATE USER '{user}'@'%%' IDENTIFIED BY '{pwd}'")
            rol=True
            if pg:
                a.exec_driver_sql(f'ALTER DATABASE {nombre} OWNER TO {user}')
            else:
                a.exec_driver_sql(f"GRANT ALL ON {nombre}.* TO '{user}'@'%%'")
                if not temporal: a.exec_driver_sql(f"GRANT SELECT ON {nombre}.* TO 'bdii'@'%%'")
            db=motor_db(m,cred,nombre,user,pwd)
            with db.connect() as c:
                if pg:
                    c.exec_driver_sql("SET statement_timeout = '15s'")
                    c.commit()
                yield c
            ok=True
        finally:
            if creado and (temporal or not ok):
                a.exec_driver_sql('DROP DATABASE '+nombre)
            if rol:
                if pg and ok and not temporal:
                    a.exec_driver_sql('ALTER ROLE '+user+' NOLOGIN')
                else:
                    a.exec_driver_sql('DROP USER '+cuenta.replace('%','%%'))

def probar(m,cred,ddl):
    with aislado(m,cred,'bd'+secrets.token_hex(6),True) as c:
        tx=c.begin()
        try:
            for s in ddl: c.exec_driver_sql(s,execution_options={'no_parameters':True})
        finally:
            tx.rollback()

def inspeccionar(c):
    condicion='current_schema()' if c.dialect.name=='postgresql' else 'DATABASE()'
    nombres=c.exec_driver_sql('SELECT table_name FROM information_schema.tables WHERE table_schema = '+condicion+" AND table_type='BASE TABLE' ORDER BY table_name").scalars().all()
    if not nombres: raise ValueError('No se crearon tablas.')
    meta=sa.MetaData()
    meta.reflect(bind=c,only=nombres)
    return meta

def esquema(meta):
    info={}
    for t in meta.tables.values():
        fk=[]
        for f in t.foreign_key_constraints:
            fk.append({'columnas':[e.parent.name for e in f.elements],'padre':f.referred_table.name,
                       'destino':[e.column.name for e in f.elements]})
        info[t.name]={'columnas':{k.name:[str(k.type),k.nullable,str(k.server_default.arg) if hasattr(k.server_default,'arg') else None] for k in t.columns},
          'PK':[k.name for k in t.primary_key],'FK':fk,
          'unicos':[list(u.columns.keys()) for u in t.constraints if isinstance(u,sa.UniqueConstraint)],
          'checks':[str(u.sqltext) for u in t.constraints if isinstance(u,sa.CheckConstraint)]}
    return info

def convertir(k,v):
    if v is None: return None
    try: tipo=k.type.python_type
    except (NotImplementedError,AttributeError): return v
    if tipo in (datetime.date,datetime.time,datetime.datetime): return tipo.fromisoformat(str(v))
    if tipo is uuid.UUID: return uuid.UUID(str(v))
    if tipo is decimal.Decimal: return decimal.Decimal(str(v))
    if tipo is bool and isinstance(v,str): return v.lower() in ('true','1','si','sí')
    if tipo in (str,int,float): return tipo(v)
    return v

def puente_nm(t, ficha, n):
    """Dos FK independientes que juntas forman la PK y admiten repetición individual."""
    fks=ficha['FK']
    if n<3 or len(fks)!=2 or fks[0]['padre']==fks[1]['padre']: return False
    a,b=(set(f['columnas']) for f in fks)
    if a & b or a|b != set(ficha['PK']): return False
    unicos=[set(u) for u in ficha.get('unicos',[])]
    unicos.extend(set(i.columns.keys()) for i in t.indexes if i.unique)
    return not any(u<=a or u<=b for u in unicos)

def indice_padre(i, posicion, puente):
    # Tres pares distintos (0,0), (0,1), (1,0) muestran ambos sentidos.
    if puente and i<3: return ((0,0),(0,1),(1,0))[i][posicion]
    return i-1 if puente else i

def poblar(c,meta,info,n,ia,log,orden=None):
    from graphlib import TopologicalSorter
    orden=orden or TopologicalSorter({t:{f['padre'] for f in v['FK']} for t,v in info.items()}).static_order()
    datos={}
    for nombre in orden:
        t=meta.tables[nombre]
        if not info[nombre]['PK']: raise Pausa('Se requiere una PK en '+nombre)
        puente=puente_nm(t,info[nombre],n)
        filas=[]
        while len(filas)<n:
            lote=min(10,n-len(filas))
            error=''
            for intento in range(3):
                req={'tabla':nombre,'esquema':info[nombre],'cantidad':lote,'inicio':len(filas)+1,
                     'previos':filas,'error':error}
                obj=ia.pedir('Poblado de '+nombre,'Devuelve {"filas":[{...}],"motivo":"..."}. Genera exactamente cantidad de filas sintéticas nuevas. Omite FK, columnas generadas y autoincrementales. Cumple tipos, CHECK y unicidad. Fechas ISO. Nunca devuelvas SQL.',req)
                try:
                    batch=obj['filas']
                    if not isinstance(batch,list) or len(batch)!=lote: raise ValueError('Cantidad incorrecta')
                    nuevos=[]
                    with c.begin_nested():
                        for j,row in enumerate(batch):
                            if not isinstance(row,dict) or not set(row)<=set(t.c.keys()): raise ValueError('Columnas inesperadas.')
                            valores={k.name:convertir(k,row[k.name]) for k in t.c if k.name in row and k.computed is None and k.identity is None and k is not t.autoincrement_column}
                            for pos,fk in enumerate(info[nombre]['FK']):
                                padre=datos[fk['padre']][indice_padre(len(filas)+j,pos,puente)]
                                for origen,destino in zip(fk['columnas'],fk['destino']): valores[origen]=padre[destino]
                            pk=c.execute(t.insert().values(**valores)).inserted_primary_key
                            filtro=sa.and_(*(k==v for k,v in zip(t.primary_key,pk)))
                            nuevos.append(dict(c.execute(sa.select(t).where(filtro)).mappings().one()))
                    filas.extend(nuevos)
                    break
                except (KeyError,TypeError,ValueError,sa.exc.StatementError,decimal.InvalidOperation) as ex:
                    if isinstance(ex,sa.exc.OperationalError) and ex.connection_invalidated: raise
                    error=str(getattr(ex,'orig',ex))[:650]
                    log('Lote rechazado · '+error)
            else: raise Pausa('La IA no resolvió el lote de '+nombre+' · '+error)
        total=c.scalar(sa.select(sa.func.count()).select_from(t))
        if total!=n: raise Pausa('Conteo SQL inesperado en '+nombre)
        if puente:
            log(nombre+' · Muestra N:M · '+str([{k:f[k] for k in info[nombre]['PK']} for f in filas[:3]]))
        datos[nombre]=filas
        log(f'{nombre} · {total} filas verificadas')
    return datos
