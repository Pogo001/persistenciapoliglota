from unittest import TestCase
from unittest.mock import patch,Mock
from pathlib import Path
import sqlalchemy as sa
from remoto import Agentes,Pausa,BASE_GOOGLE,MODELOS
from flujo import Flujo
from relacional import esquema,poblar,sentencias
from destinos import documentos,cql
from detector import detectar_dialecto
import json

def respuesta(codigo,obj=None):
    r=Mock(status_code=codigo)
    r.json.return_value={'candidates':[{'content':{'parts':[{'text':json.dumps(obj)}]}}]}
    return r

class Pruebas(TestCase):
    def setUp(self):
        self.ia=Agentes(BASE_GOOGLE,MODELOS[0],'clave-de-prueba',lambda x:None)
    @patch('remoto.time.sleep')
    @patch('remoto.requests.post')
    def test_502_recupera(self,post,delay):
        post.side_effect=[respuesta(502),respuesta(502),respuesta(200,{'motivo':'ok','ok':True})]
        self.assertTrue(self.ia.pedir('test','',{})['ok'])
        self.assertEqual(delay.call_count,2)
    @patch('remoto.time.sleep')
    @patch('remoto.requests.post')
    def test_502_pausa(self,post,delay):
        post.return_value=respuesta(502)
        with self.assertRaisesRegex(Pausa,'502'): self.ia.pedir('test','',{})
        self.assertEqual(post.call_count,4)
    @patch('remoto.requests.post')
    def test_no_repite_401(self,post):
        post.return_value=respuesta(401)
        with self.assertRaisesRegex(Pausa,'401'): self.ia.pedir('test','',{})
        self.assertEqual(post.call_count,1)
    def test_sin_api(self):
        with self.assertRaises(Pausa): Agentes('','','',print)
    def test_dialectos(self):
        for m in ('mysql','postgres'):
            sql=Path('ejemplos_sql/control_'+m+'.sql').read_text()
            self.assertEqual(detectar_dialecto(sql)[0],m)
            self.assertEqual(len(sentencias(sql,m)),3)
    def test_ruido(self):
        self.assertEqual(detectar_dialecto("-- AUTO_INCREMENT UNSIGNED\nCREATE TABLE t(id SERIAL, n TEXT DEFAULT 'ENGINE=InnoDB');")[0],'postgres')
    def test_proteccion(self):
        for s in ['DROP DATABASE taller','DELETE FROM t','CREATE TABLE ajena.t (id INT)','SELECT 1']:
            with self.assertRaises(ValueError): sentencias(s,'mysql')
    def test_poblado_y_modelos(self):
        with sa.create_engine('sqlite://').begin() as c:
            c.exec_driver_sql('PRAGMA foreign_keys=ON')
            c.exec_driver_sql('CREATE TABLE cliente(id INTEGER PRIMARY KEY, nombre TEXT NOT NULL UNIQUE)')
            c.exec_driver_sql('CREATE TABLE pedido(id INTEGER PRIMARY KEY, cliente_id INTEGER NOT NULL REFERENCES cliente(id), cantidad INTEGER CHECK(cantidad>0))')
            meta=sa.MetaData()
            meta.reflect(bind=c)
            info=esquema(meta)
            ia=Mock()
            ia.pedir.side_effect=[{'filas':[{'nombre':'A'},{'nombre':'B'}]},{'filas':[{'cantidad':2},{'cantidad':-1}]},{'filas':[{'cantidad':3},{'cantidad':1}]}]
            datos=poblar(c,meta,info,2,ia,lambda s:None)
            self.assertEqual([r['cliente_id'] for r in datos['pedido']],[1,2])
            self.assertEqual(ia.pedir.call_count,3)
            docs=documentos(info,datos,{'embeber':['pedido']})
            self.assertEqual(docs['cliente'][0]['hijos_pedido'][0]['cantidad'],3)
            consulta,_=cql('bd123456',info,datos,{'tablas':{'cliente':{'particion':'nombre','orden':'id'},'pedido':{'particion':'cliente_id','orden':'id'}}})
            self.assertEqual(consulta.count('INSERT INTO'),4)
            self.assertIn('padre_cliente',consulta)
    def test_pausa_no_salta_etapa(self):
        f=Flujo('ejemplo',5,lambda *x:None)
        f.fase=3
        with patch('flujo.mongo') as m,patch('flujo.cassandra') as ca,patch('flujo.grafo') as g:
            for fn in [m,ca,g]:
                fn.__name__='prueba'
                fn.return_value={}
            ca.side_effect=[Pausa('502'),{}]
            with self.assertRaises(Pausa): f.ejecutar(self.ia,{})
            self.assertEqual(f.fase,4)
            f.ejecutar(self.ia,{})
            self.assertEqual(f.fase,6)
            m.assert_called_once()
            g.assert_called_once()
    def test_sin_correccion_falsa(self):
        ia=Mock()
        ia.pedir.side_effect=[{'motor':'postgres'},Pausa('502')]
        sql=Path('ejemplos_sql/postgres.sql').read_text()
        f=Flujo(sql,2,lambda *a:None)
        with self.assertRaises(Pausa): f.ejecutar(ia,{})
        self.assertEqual(f.fase,0)
        self.assertEqual(f.sql,sql)

class Conectores(TestCase):
    def test_postgres_sin_libpq(self):
        import inspect, pg8000.dbapi
        from relacional import motor_db
        db=motor_db('postgres',{},'taller','prueba','prueba')
        self.assertEqual(db.dialect.driver,'pg8000')
        with patch.object(db.dialect.dbapi,'connect',side_effect=RuntimeError('sin red')) as abrir:
            with self.assertRaisesRegex(RuntimeError,'sin red'): db.connect()
            self.assertIn('timeout',abrir.call_args.kwargs)
            self.assertNotIn('connect_timeout',abrir.call_args.kwargs)
            self.assertEqual(abrir.call_args.kwargs['port'],15432)
        db.dispose()
    def test_mysql(self):
        from relacional import motor_db
        db=motor_db('mysql',{},'taller','prueba','prueba')
        self.assertEqual(db.dialect.driver,'pymysql')
        self.assertEqual(db.url.port,13306)
        db.dispose()

class Gemini(TestCase):
    def setUp(self):
        self.logs=[]
        self.ia=Agentes(BASE_GOOGLE,MODELOS[0],'clave-de-prueba',self.logs.append)
    @patch('remoto.time.sleep')
    @patch('remoto.requests.post')
    def test_cambio_503(self,post,delay):
        r=respuesta(503)
        r.json.return_value={'error':{'status':'UNAVAILABLE','message':'temporal clave-de-prueba'}}
        post.side_effect=[r,respuesta(200,{'motivo':'listo','ok':True})]
        self.assertTrue(self.ia.pedir('Conexión','prueba',{})['ok'])
        self.assertEqual(self.ia.modelo,MODELOS[1])
        self.assertIn(MODELOS[1]+':generateContent',post.call_args.args[0])
        self.assertNotIn('clave-de-prueba',str(self.logs))
        self.assertIn('UNAVAILABLE',str(self.logs))
        self.assertIn('x-goog-api-key',post.call_args.kwargs['headers'])
    @patch('remoto.time.sleep')
    @patch('remoto.requests.post')
    def test_error_prueba(self,post,delay):
        post.return_value=respuesta(503)
        with self.assertRaisesRegex(Pausa,'Probar IA'): self.ia.pedir('Conexión','prueba',{})
        self.assertEqual(post.call_count,4)
    @patch('remoto.requests.post')
    def test_cuota(self,post):
        post.return_value=respuesta(429)
        with self.assertRaisesRegex(Pausa,'cuota'): self.ia.pedir('Conexión','prueba',{})
        post.assert_called_once()

class InicioDocker(TestCase):
    def setUp(self):
        import entorno
        self.ent=entorno
        self.filas=[dict(Service=n,State='running',Health='healthy') for n in entorno.MOTORES]
        self.buenos=json.dumps(self.filas)
        self.log=[]
    def ejecutar(self,respuestas):
        with patch('entorno.configurar'),patch('entorno.dotenv_values',return_value={}),patch('entorno.time.sleep'),patch('entorno.docker',side_effect=respuestas) as d:
            self.ent.arrancar(self.log.append)
            return [c.args[0] for c in d.call_args_list]
    def test_ya_listos(self):
        self.assertEqual(self.ejecutar([self.buenos]),[['ps','--all','--format','json']])
    def test_ndjson(self):
        self.assertEqual(len(self.ejecutar(['\n'.join(map(json.dumps,self.filas))])),1)
    def test_parado(self):
        self.filas[1].update(State='exited',Health='')
        self.assertEqual(self.ejecutar([json.dumps(self.filas),'',self.buenos])[1],['start','mysql'])
    def test_ausente(self):
        self.assertEqual(self.ejecutar([json.dumps(self.filas[1:]),'',self.buenos])[1],['up','-d','--no-deps','--no-recreate','postgres'])
    def test_espera(self):
        self.filas[2]['Health']='starting'
        self.assertEqual(len(self.ejecutar([json.dumps(self.filas),self.buenos])),2)
        self.assertIn('mongo · running starting',str(self.log))
    def test_unhealthy(self):
        self.filas[1]['Health']='unhealthy'
        with self.assertRaisesRegex(RuntimeError,'mysql · running unhealthy'):
            self.ejecutar([json.dumps(self.filas)])

class AuditoriaNoSQL(TestCase):
    def setUp(self):
        self.info={'clientes':{'PK':['id'],'FK':[]},'pedidos':{'PK':['id'],'FK':[{'columnas':['cliente_id'],'padre':'clientes','destino':['id']}]},'detalles':{'PK':['id'],'FK':[{'columnas':['pedido_id'],'padre':'pedidos','destino':['id']}]}}
        self.datos={'clientes':[{'id':1}],'pedidos':[{'id':8,'cliente_id':1}],'detalles':[{'id':9,'pedido_id':8}]}
    def test_tres_niveles(self):
        for orden in (['pedidos','detalles'],['detalles','pedidos']):
            d=documentos(self.info,self.datos,{'embeber':orden})
            self.assertEqual(d['clientes'][0]['hijos_pedidos'][0]['hijos_detalles'][0]['id'],9)
    @patch('destinos.docker')
    def test_consulta_real(self,cmd):
        from destinos import cassandra
        ia=Mock()
        ia.pedir.return_value={'tablas':{t:{'particion':k,'orden':'id','consulta':'ALLOW FILTERING'} for t,k in zip(self.info,['id','cliente_id','pedido_id'])}}
        cmd.side_effect=['total\n-------\n 1\n'*3,' [json]\n------\n {"fila_id":"[1]"}\n(1 rows)\n'*3]
        plan=cassandra('bd123',{},self.info,self.datos,ia,lambda x:None)
        q=plan['tablas']['detalles']['consulta_ejecutada']
        self.assertIn("bd123.t2_detalles WHERE grupo = '8'",q)
        self.assertNotIn('ALLOW FILTERING',str(plan))
        self.assertIn(q,cmd.call_args.args[1])
    @patch('destinos.GraphDatabase.driver')
    def test_sentido(self,driver):
        from destinos import grafo
        ia=Mock()
        ia.pedir.return_value={'etiquetas':{'clientes':'Cliente','pedidos':'Pedido','detalles':'Detalle'},'relaciones':{'pedidos':['REALIZA'],'detalles':['CONTIENE']}}
        tx=Mock()
        tx.run.return_value.single.return_value={'nodos':3,'enlaces':2}
        sesion=driver.return_value.__enter__.return_value.session.return_value.__enter__.return_value
        sesion.execute_write.side_effect=lambda fn:fn(tx)
        p=grafo('bd123',{'NEO_PASS':'test'},self.info,self.datos,ia,lambda x:None)
        self.assertEqual(p['lectura'],['Cliente → REALIZA → Pedido','Pedido → CONTIENE → Detalle'])
        self.assertIn('MERGE (b)-[r:REALIZA {_fk:$fk}]->(a)',str(tx.run.call_args_list))

class CambiosSQL(TestCase):
    def test_previa_original(self):
        from cambios import vista_previa
        s=Path('ejemplos_sql/postgres.sql').read_text()
        informe=vista_previa(s,'postgres.sql')
        for t in ['Línea 3, columna 151','pedidos referencia a clientes','detalles referencia a pedidos','INSERT detectadas: 0','Tablas detectadas (3)']:
            self.assertIn(t,informe)
    def test_previa_sin_falsos_positivos(self):
        from cambios import vista_previa
        s="-- CREATE TABLE ficticia\nCREATE TABLE real_a (id INT AUTO_INCREMENT PRIMARY KEY, nota VARCHAR(80) DEFAULT 'REFERENCES falso');"
        informe=vista_previa(s,'mysql.sql')
        self.assertIn('Tablas detectadas (1): real_a',informe)
        self.assertNotIn('ficticia',informe)
        self.assertNotIn('referencia a falso',informe)
    def test_diferencia(self):
        from cambios import propuesta
        r=propuesta(1,'Gemini','REFERENCES pedidos(id);','REFERENCES pedidos(id));','Cierre faltante')
        self.assertIn('«)»',r)
        self.assertIn('− Antes L1',r)
        self.assertIn('+ Después L1',r)
    def test_normalizacion_separada(self):
        from cambios import verificado
        original=Path('ejemplos_sql/control_postgres.sql').read_text()
        r=verificado(original,';'.join(sentencias(original,'postgres')),0,'postgres')
        self.assertIn('No fue necesario',r)
        self.assertIn('SQLGLOT',r)
    @patch('flujo.probar')
    @patch('flujo.aislado')
    def test_cambio_y_validacion(self,db,temporal):
        eventos=[]
        s=Path('ejemplos_sql/postgres.sql').read_text()
        ia=Mock()
        ia.modelo='gemini-prueba'
        ia.pedir.side_effect=[{'motor':'postgres','motivo':'SERIAL'},{'sql':s.rstrip()[:-1]+');','motivo':'Faltaba un cierre'}]
        db.side_effect=Pausa('fin prueba')
        f=Flujo(s,5,lambda k,v:eventos.append((k,v)))
        with self.assertRaisesRegex(Pausa,'fin prueba'): f.ejecutar(ia,{})
        cambios=[v for k,v in eventos if k=='Cambios']
        self.assertEqual(len(cambios),3)
        self.assertIn('RECHAZADA',cambios[0])
        self.assertIn('Faltaba un cierre',cambios[1])
        self.assertIn('VALIDACIÓN CONFIRMADA',cambios[2])
        self.assertEqual(f.original,s)

class Accesos(TestCase):
    def denegado(self):
        from sqlalchemy.exc import DBAPIError
        return DBAPIError(None,None,Exception({'S':'FATAL','C':'28P01','M':'password authentication failed for user "bdii"'}),False)
    @patch('accesos.comprobar')
    def test_previa(self,probar):
        from accesos import previa
        probar.side_effect=self.denegado()
        with self.assertRaisesRegex(Pausa,'28P01'): previa('postgres',{'PG_PASS':'prueba'},lambda x:None)
    @patch('flujo.probar')
    def test_no_corregir_clave(self,prueba):
        prueba.side_effect=self.denegado()
        ia=Mock()
        ia.pedir.return_value={'motor':'postgres','motivo':'SERIAL'}
        f=Flujo(Path('ejemplos_sql/control_postgres.sql').read_text(),5,lambda *a:None)
        with self.assertRaisesRegex(Pausa,'28P01'): f.ejecutar(ia,{})
        self.assertEqual(ia.pedir.call_count,1)
        self.assertEqual(f.correcciones,0)
    def test_sincronizacion(self):
        from tempfile import TemporaryDirectory
        import accesos
        with TemporaryDirectory() as d, patch('accesos.BASE',Path(d)):
            p=Path(d)/'.env'
            inicial=''.join(k+'=anterior123\n' for k in accesos.KEYS)+'GEMINI_API_KEY=valorDePrueba\n'
            p.write_text(inicial)
            logs=[]
            def verificar(k,v):
                if k=='PG_PASS' and v!='claveVerificada': raise ValueError()
            with patch('accesos.comprobar',side_effect=verificar),patch('accesos.del_contenedor',return_value='claveVerificada') as leer:
                accesos.sincronizar(logs.append)
                leer.assert_called_once_with('PG_PASS')
            self.assertEqual(p.read_text(),inicial.replace('PG_PASS=anterior123','PG_PASS=claveVerificada'))
            self.assertNotIn('claveVerificada',str(logs))
            self.assertNotIn('valorDePrueba',str(logs))
    def test_no_sobrescribir_al_fallar(self):
        import accesos,tempfile
        with tempfile.TemporaryDirectory() as d,patch('accesos.BASE',Path(d)):
            p=Path(d)/'.env'
            p.write_text('PG_PASS=anterior123\n')
            with patch('accesos.comprobar',side_effect=ValueError()),patch('accesos.del_contenedor',return_value='fallida123'):
                with self.assertRaises(Pausa): accesos.sincronizar(lambda x:None)
            self.assertEqual(p.read_text(),'PG_PASS=anterior123\n')
