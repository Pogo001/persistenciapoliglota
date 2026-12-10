from accesos import fallo_acceso,mensaje,codigo_error,previa
from cambios import propuesta,verificado,diagnostico,sin_color
import secrets,json
from detector import detectar_dialecto
from relacional import sentencias,probar,aislado,inspeccionar,esquema,poblar,DBAPIError
from destinos import mongo,cassandra,grafo,texto
from remoto import Pausa
from sqlglot.errors import SqlglotError

class Flujo:
    def __init__(self,sql,n,emit):
        self.sql=self.original=sql
        self.n=n
        self.emit=emit
        self.run='bd'+secrets.token_hex(6)
        self.fase=0
        self.info=self.datos=None
        self.motor=None
        self.ddl=None
        self.planes={}
        self.intento_sql=0
        self.correcciones=0
    def log(self,msg): self.emit('Registro',msg)
    def ejecutar(self,ia,cred):
        self.log('Ejecución '+self.run)
        if self.fase==0:
            detectado,evidencia=detectar_dialecto(self.original)
            self.emit('Auditoría',texto(evidencia))
            if not self.motor:
                res=ia.pedir('Detección SQL','Decide entre mysql y postgres según el DDL y la evidencia. Devuelve {"motor":"mysql" o "postgres","motivo":"..."}.',{'sql':self.original,'evidencia':evidencia})
                self.motor=res.get('motor') if evidencia['empate'] else detectado
                if self.motor not in ('mysql','postgres'):
                    self.motor=None
                    raise Pausa('El agente no identificó el dialecto.')
                self.emit('Auditoría','Motor elegido · '+self.motor+' · '+texto(res))
            if evidencia['empate']: previa(self.motor,cred,self.log)
            for j in range(4):
                try:
                    self.ddl=sentencias(self.sql,self.motor)
                    self.log("Validando DDL en base temporal · "+self.motor)
                    probar(self.motor,cred,self.ddl)
                    break
                except (SqlglotError,ValueError,DBAPIError) as ex:
                    if fallo_acceso(ex): raise Pausa(mensaje(ex)) from None
                    if isinstance(ex,DBAPIError) and codigo_error(ex).startswith(('08','28','53','57','58','42501','3D000')):
                        raise Pausa('Error de infraestructura o permisos · '+codigo_error(ex)+'. Revisa la conexión. No se solicitaron cambios de SQL.') from None
                    if isinstance(ex,DBAPIError) and (ex.connection_invalidated or ex.orig.__class__.__name__ in ['OperationalError','InterfaceError'] and not getattr(ex.orig,'sqlstate',None) and not (ex.orig.args and ex.orig.args[0] in [1054,1064,1072,1101,1166,1215,1822,1824,3780])): raise
                    err=sin_color(getattr(ex,'orig',ex))[:900]
                    self.emit('Cambios','\nVALIDACIÓN RECHAZADA  /  '+diagnostico(err))
                    self.log('Validación rechazada · '+err)
                    if j==3: raise Pausa('Tres correcciones rechazadas. Revisa el diagnóstico.')
                    obj=ia.pedir('Corrección SQL','Devuelve {"sql":"script completo","motivo":"..."}. Corrige el error sin cambiar entidades, tipos válidos ni relaciones. Solo CREATE TABLE, CREATE INDEX y ALTER TABLE ADD CONSTRAINT sin prefijos de base. No agregues INSERT ni otros comandos.',{'motor':self.motor,'sql':self.sql,'error':err})
                    if not isinstance(obj.get('sql'),str) or not obj['sql'].strip(): raise Pausa('La IA no entregó SQL.')
                    self.correcciones+=1
                    self.emit('Cambios',propuesta(self.correcciones,getattr(ia,'modelo','Gemini'),self.sql,obj['sql'],obj['motivo']))
                    self.sql=obj['sql']
                    self.emit('SQL revisado',self.sql)
                    self.emit('Auditoría','Corrección propuesta por IA · '+str(obj['motivo']))
            self.emit('SQL revisado',';\n\n'.join(self.ddl)+';')
            self.emit('Cambios',verificado(self.sql,';\n\n'.join(self.ddl)+';',self.correcciones,self.motor))
            self.fase=1
            self.log('1/6 · SQL verificado en base temporal. Prueba revertida y base eliminada.')
        if self.fase==1:
            self.intento_sql+=1
            self.emit('Auditoría',f'Inspección y poblado · intento {self.intento_sql} · {self.run}')
            self.log("Creando e inspeccionando tablas · "+self.motor)
            with aislado(self.motor,cred,self.run,False) as c:
                with c.begin():
                    for s in self.ddl: c.exec_driver_sql(s,execution_options={'no_parameters':True})
                    meta=inspeccionar(c)
                    self.info=esquema(meta)
                    self.emit('Auditoría',json.dumps(self.info,ensure_ascii=False,indent=2,default=str))
                    res=ia.pedir('Inspección relacional','Analiza las PK, FK y dependencias del catálogo. Devuelve {"orden":["tabla",...],"motivo":"..."}, con todas las tablas padre antes que sus hijos.',self.info)
                    orden=res['orden']
                    if len(orden)!=len(self.info) or set(orden)!=set(self.info) or any(orden.index(f['padre'])>=orden.index(t) for t in self.info for f in self.info[t]['FK']): raise Pausa('Orden propuesto inválido o relaciones cíclicas.')
                    self.emit('Auditoría','Orden revisado · '+texto(res))
                    self.log('2/6 · Catálogo verificado · '+' → '.join(orden))
                    self.datos=poblar(c,meta,self.info,self.n,ia,self.log,orden)
            self.fase=3
            self.emit('Auditoría','Filas confirmadas en '+self.motor+' · '+texto({t:len(v) for t,v in self.datos.items()}))
            self.emit('Relacional',self.run+' · '+self.motor+'\n'+json.dumps({t:{'total':len(v),'muestra':v[:3]} for t,v in self.datos.items()},ensure_ascii=False,indent=2,default=str))
            self.log('3/6 · Transacción de poblado confirmada · '+self.run)
        for i,fn in enumerate([mongo,cassandra,grafo],3):
            if self.fase==i:
                plan=fn(self.run,cred,self.info,self.datos,ia,self.log,self.emit)
                if isinstance(plan,dict) and plan.get('motivo'):
                    self.emit(['MongoDB','Cassandra','Neo4j'][i-3],'\nDECISIÓN DE GEMINI\n'+str(plan['motivo']))
                self.emit('Auditoría',fn.__name__+' · '+texto(plan))
                self.fase=i+1
                self.log(f'{i+1}/6 · {fn.__name__} verificado')
