from unittest import TestCase
from unittest.mock import Mock,patch
import sqlalchemy as sa
from relacional import poblar,esquema
from destinos import grafo
class Puentes(TestCase):
    def prueba(self,n,unico=False):
        db=sa.create_engine('sqlite://')
        with db.begin() as c:
            c.exec_driver_sql('PRAGMA foreign_keys=ON')
            for t in ['artistas','obras']: c.exec_driver_sql(f'CREATE TABLE {t}(id INTEGER PRIMARY KEY)')
            c.exec_driver_sql('CREATE TABLE autorias(a INTEGER REFERENCES artistas(id), b INTEGER REFERENCES obras(id),PRIMARY KEY(a,b))')
            if unico: c.exec_driver_sql('CREATE UNIQUE INDEX uno ON autorias(a)')
            meta=sa.MetaData()
            meta.reflect(bind=c)
            ia=Mock()
            ia.pedir.side_effect=lambda etapa,prompt,d: {'filas':[{} for _ in range(d['cantidad'])]}
            filas=poblar(c,meta,esquema(meta),n,ia,lambda x:None)['autorias']
            self.assertEqual(len({(r['a'],r['b']) for r in filas}),n)
            self.assertFalse(c.exec_driver_sql('PRAGMA foreign_key_check').all())
            for k in ['a','b']:
                self.assertEqual(len({r[k] for r in filas}),n if unico or n<3 else n-1)
    def test_siete(self): self.prueba(7)
    def test_minimos(self):
        for n in [1,2,3]: self.prueba(n)
    def test_lotes(self): self.prueba(50)
    def test_unico(self): self.prueba(7,True)
    @patch('destinos.GraphDatabase.driver')
    def test_segunda_opinion(self,driver):
        ia=Mock()
        ia.pedir.side_effect=[{'etiquetas':{'a':'Autor','b':'Obra'},'relaciones':{'b':[r]}} for r in ('TIENE_AUTOR','ESCRIBE')]
        tx=Mock()
        tx.run.return_value.single.return_value={'nodos':2,'enlaces':1}
        driver.return_value.__enter__.return_value.session.return_value.__enter__.return_value.execute_write.side_effect=lambda fn:fn(tx)
        info={'a':{'PK':['id'],'FK':[]},'b':{'PK':['id'],'FK':[{'padre':'a','columnas':['autor'],'destino':['id']}]}}
        p=grafo('bd123',{'NEO_PASS':'test'},info,{'a':[{'id':1}],'b':[{'id':1,'autor':1}]},ia,lambda x:None)
        self.assertEqual(p['lectura'],['Autor → ESCRIBE → Obra'])
        self.assertEqual(ia.pedir.call_count,2)

    @patch('destinos.GraphDatabase.driver')
    def test_puente_es_relacion(self,driver):
        from decimal import Decimal
        ia=Mock()
        ia.pedir.return_value={'etiquetas':{'estudiantes':'Estudiante','cursos':'Curso'},'relaciones':{},'puentes':{'matriculas':'CURSA'}}
        tx=Mock()
        tx.run.return_value.single.return_value={'nodos':3,'enlaces':2}
        driver.return_value.__enter__.return_value.session.return_value.__enter__.return_value.execute_write.side_effect=lambda fn:fn(tx)
        info={'estudiantes':{'PK':['id'],'FK':[],'columnas':{'id':1}},
              'cursos':{'PK':['id'],'FK':[],'columnas':{'id':1}},
              'matriculas':{'PK':['estudiante_id','curso_id'],'columnas':{'estudiante_id':1,'curso_id':1,'nota':1},
                            'FK':[{'padre':'estudiantes','columnas':['estudiante_id'],'destino':['id']},
                                  {'padre':'cursos','columnas':['curso_id'],'destino':['id']}]}}
        datos={'estudiantes':[{'id':1}],'cursos':[{'id':1},{'id':2}],
               'matriculas':[{'estudiante_id':1,'curso_id':1,'nota':Decimal('4.5')},{'estudiante_id':1,'curso_id':2,'nota':Decimal('3.0')}]}
        p=grafo('bd123',{'NEO_PASS':'test'},info,datos,ia,lambda x:None)
        self.assertEqual(p['lectura'],['Estudiante → CURSA {nota} → Curso   (tabla puente matriculas)'])
        llamadas=str(tx.run.call_args_list)
        self.assertIn('MERGE (a)-[r:CURSA',llamadas)
        self.assertIn("'nota': 4.5",llamadas)
        self.assertNotIn(':Matricula',llamadas)
        nodos=[c for c in tx.run.call_args_list if 'MERGE (n:RegistroBDII' in c.args[0]]
        self.assertEqual(sorted(c.kwargs['t'] for c in nodos),['cursos','estudiantes'])
    def test_detecta_solo_puentes(self):
        from destinos import puentes_de
        base={'a':{'PK':['id'],'FK':[]},'b':{'PK':['id'],'FK':[]}}
        fk=lambda p,c:{'padre':p,'columnas':[c],'destino':['id']}
        self.assertEqual(puentes_de({**base,'p':{'PK':['x','y'],'FK':[fk('a','x'),fk('b','y')]}}),['p'])
        self.assertEqual(puentes_de({**base,'p':{'PK':['id'],'FK':[fk('a','x'),fk('b','y')]}}),[])
        self.assertEqual(puentes_de({**base,'p':{'PK':['x','y'],'FK':[fk('a','x'),fk('b','y')]},'q':{'PK':['id'],'FK':[fk('p','z')]}}),[])

    @patch('destinos.GraphDatabase.driver')
    def test_nombres_de_ia_se_normalizan(self,driver):
        ia=Mock()
        ia.pedir.return_value={'etiquetas':{'estudiantes':'Estudiante','cursos':'Curso'},'relaciones':{},'puentes':{'matriculas':['Está matriculado en']}}
        tx=Mock()
        tx.run.return_value.single.return_value={'nodos':2,'enlaces':1}
        driver.return_value.__enter__.return_value.session.return_value.__enter__.return_value.execute_write.side_effect=lambda fn:fn(tx)
        info={'estudiantes':{'PK':['id'],'FK':[],'columnas':{'id':1}},'cursos':{'PK':['id'],'FK':[],'columnas':{'id':1}},
              'matriculas':{'PK':['e','c'],'columnas':{'e':1,'c':1},'FK':[{'padre':'estudiantes','columnas':['e'],'destino':['id']},{'padre':'cursos','columnas':['c'],'destino':['id']}]}}
        datos={'estudiantes':[{'id':1}],'cursos':[{'id':1}],'matriculas':[{'e':1,'c':1}]}
        p=grafo('bd123',{'NEO_PASS':'test'},info,datos,ia,lambda x:None)
        self.assertEqual(p['puentes']['matriculas'],'Esta_matriculado_en')

    @patch('destinos.GraphDatabase.driver')
    def test_sentido_del_puente_lo_decide_el_sujeto(self,driver):
        ia=Mock()
        ia.pedir.return_value={'etiquetas':{'estudiantes':'Estudiante','cursos':'Curso'},'relaciones':{},
                               'puentes':{'matriculas':{'tipo':'MATRICULADO_EN','origen':'estudiantes'}}}
        tx=Mock()
        tx.run.return_value.single.return_value={'nodos':2,'enlaces':1}
        driver.return_value.__enter__.return_value.session.return_value.__enter__.return_value.execute_write.side_effect=lambda fn:fn(tx)
        info={'estudiantes':{'PK':['id'],'FK':[],'columnas':{'id':1}},'cursos':{'PK':['id'],'FK':[],'columnas':{'id':1}},
              'matriculas':{'PK':['c','e'],'columnas':{'c':1,'e':1,'nota':1},
                            'FK':[{'padre':'cursos','columnas':['c'],'destino':['id']},{'padre':'estudiantes','columnas':['e'],'destino':['id']}]}}
        datos={'estudiantes':[{'id':1}],'cursos':[{'id':1}],'matriculas':[{'c':1,'e':1,'nota':4}]}
        p=grafo('bd123',{'NEO_PASS':'test'},info,datos,ia,lambda x:None)
        self.assertEqual(p['lectura'],['Estudiante → MATRICULADO_EN {nota} → Curso   (tabla puente matriculas)'])
        rel=[c for c in tx.run.call_args_list if 'MERGE (a)-[r:MATRICULADO_EN' in c.args[0]][0]
        self.assertEqual((rel.kwargs['ta'],rel.kwargs['tb']),('estudiantes','cursos'))

    @patch('destinos.GraphDatabase.driver')
    def test_origen_por_etiqueta_o_mayusculas(self,driver):
        for origen in ('Estudiante','ESTUDIANTES','estudiante'):
            ia=Mock()
            ia.pedir.return_value={'etiquetas':{'estudiantes':'Estudiante','cursos':'Curso'},'relaciones':{},
                                   'puentes':{'matriculas':{'tipo':'MATRICULADO_EN','origen':origen}}}
            tx=Mock()
            tx.run.return_value.single.return_value={'nodos':2,'enlaces':1}
            driver.return_value.__enter__.return_value.session.return_value.__enter__.return_value.execute_write.side_effect=lambda fn:fn(tx)
            info={'estudiantes':{'PK':['id'],'FK':[],'columnas':{'id':1}},'cursos':{'PK':['id'],'FK':[],'columnas':{'id':1}},
                  'matriculas':{'PK':['c','e'],'columnas':{'c':1,'e':1},
                                'FK':[{'padre':'cursos','columnas':['c'],'destino':['id']},{'padre':'estudiantes','columnas':['e'],'destino':['id']}]}}
            datos={'estudiantes':[{'id':1}],'cursos':[{'id':1}],'matriculas':[{'c':1,'e':1}]}
            p=grafo('bd123',{'NEO_PASS':'test'},info,datos,ia,lambda x:None)
            self.assertTrue(p['lectura'][0].startswith('Estudiante → MATRICULADO_EN'),origen)

    @patch('destinos.GraphDatabase.driver')
    def test_sentido_por_frase(self,driver):
        for frase,empieza in (('Estudiante CURSA Curso','Estudiante'),('Curso REGISTRA Estudiante','Curso')):
            ia=Mock()
            ia.pedir.return_value={'etiquetas':{'estudiantes':'Estudiante','cursos':'Curso'},'relaciones':{},
                                   'puentes':{'matriculas':{'tipo':'CURSA','frase':frase}}}
            tx=Mock()
            tx.run.return_value.single.return_value={'nodos':2,'enlaces':1}
            driver.return_value.__enter__.return_value.session.return_value.__enter__.return_value.execute_write.side_effect=lambda fn:fn(tx)
            info={'estudiantes':{'PK':['id'],'FK':[],'columnas':{'id':1}},'cursos':{'PK':['id'],'FK':[],'columnas':{'id':1}},
                  'matriculas':{'PK':['c','e'],'columnas':{'c':1,'e':1},
                                'FK':[{'padre':'cursos','columnas':['c'],'destino':['id']},{'padre':'estudiantes','columnas':['e'],'destino':['id']}]}}
            datos={'estudiantes':[{'id':1}],'cursos':[{'id':1}],'matriculas':[{'c':1,'e':1}]}
            p=grafo('bd123',{'NEO_PASS':'test'},info,datos,ia,lambda x:None)
            self.assertTrue(p['lectura'][0].startswith(empieza+' →'),frase)

    @patch('destinos.GraphDatabase.driver')
    def test_puente_como_frase_simple(self,driver):
        for frase,empieza,verbo in (('Estudiante MATRICULADO_EN Curso','Estudiante','MATRICULADO_EN'),('Curso REGISTRA Estudiante','Curso','REGISTRA')):
            ia=Mock()
            ia.pedir.return_value={'etiquetas':{'estudiantes':'Estudiante','cursos':'Curso'},'relaciones':{},'puentes':{'matriculas':frase}}
            tx=Mock()
            tx.run.return_value.single.return_value={'nodos':2,'enlaces':1}
            driver.return_value.__enter__.return_value.session.return_value.__enter__.return_value.execute_write.side_effect=lambda fn:fn(tx)
            info={'estudiantes':{'PK':['id'],'FK':[],'columnas':{'id':1}},'cursos':{'PK':['id'],'FK':[],'columnas':{'id':1}},
                  'matriculas':{'PK':['c','e'],'columnas':{'c':1,'e':1},
                                'FK':[{'padre':'cursos','columnas':['c'],'destino':['id']},{'padre':'estudiantes','columnas':['e'],'destino':['id']}]}}
            datos={'estudiantes':[{'id':1}],'cursos':[{'id':1}],'matriculas':[{'c':1,'e':1}]}
            logs=[]
            p=grafo('bd123',{'NEO_PASS':'test'},info,datos,ia,logs.append)
            self.assertTrue(p['lectura'][0].startswith(empieza+' → '+verbo),frase)
            self.assertTrue(any('Tabla puente matriculas' in x for x in logs))

    @patch('destinos.GraphDatabase.driver')
    def test_si_gemini_solo_da_verbo_se_pregunta_el_sujeto(self,driver):
        ia=Mock()
        ia.pedir.side_effect=[{'etiquetas':{'estudiantes':'Estudiante','cursos':'Curso'},'relaciones':{},'puentes':{'matriculas':'CURSA'}},
                              {'sujeto':'Estudiante'}]
        tx=Mock()
        tx.run.return_value.single.return_value={'nodos':2,'enlaces':1}
        driver.return_value.__enter__.return_value.session.return_value.__enter__.return_value.execute_write.side_effect=lambda fn:fn(tx)
        info={'estudiantes':{'PK':['id'],'FK':[],'columnas':{'id':1}},'cursos':{'PK':['id'],'FK':[],'columnas':{'id':1}},
              'matriculas':{'PK':['c','e'],'columnas':{'c':1,'e':1},
                            'FK':[{'padre':'cursos','columnas':['c'],'destino':['id']},{'padre':'estudiantes','columnas':['e'],'destino':['id']}]}}
        datos={'estudiantes':[{'id':1}],'cursos':[{'id':1}],'matriculas':[{'c':1,'e':1}]}
        p=grafo('bd123',{'NEO_PASS':'test'},info,datos,ia,lambda x:None)
        self.assertEqual(ia.pedir.call_count,2)
        self.assertTrue(p['lectura'][0].startswith('Estudiante → CURSA'))
