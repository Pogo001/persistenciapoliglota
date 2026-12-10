# BD II · Persistencia políglota con agentes de IA

Aplicación gráfica de Bases de Datos II con Gemini y cinco motores en Docker. Para empezar en Windows, consulta la sección **Inicio en Windows sin terminal**.

- [Informe técnico con capturas](Informe_BDII.pdf)
- [Auditoría de la prueba real de matrículas](evidencias/auditoria-matriculas.md)
- [Scripts de prueba](ejemplos_sql/)

La mejora de Neo4j convierte cada fila de una tabla puente elegible en una relación dirigida con propiedades. Con cinco programas, cinco cursos, cinco estudiantes y cinco matrículas se esperan 15 nodos y 10 relaciones. La auditoría incluida documenta el diseño anterior de 20 nodos y 15 relaciones.

## Recuperar accesos sin reiniciar Docker

Con los servicios encendidos, abre Conexión y pulsa **Sincronizar accesos**. La ventana pide confirmación para comprobar las contraseñas actuales y, cuando fallen, probar las de los contenedores del proyecto. Solo actualiza campos de conexión verificados en el .env de esta carpeta. La clave de Gemini y las bases permanecen sin cambios. Cassandra no utiliza contraseña en este laboratorio.

Cuando el contenedor fue recreado con una contraseña distinta de la del volumen, usa **Buscar .env anterior** y selecciona la carpeta que tenía el .env en la última ejecución correcta. No compartas ese archivo. Si todos los accesos funcionan, abre el SQL original y ejecuta una prueba nueva. Un error 28P01 pausa el proceso y no se envía a Gemini.

## Cómo leer la pestaña Cambios

Al abrir el archivo se muestra una lectura preliminar sin ejecutar sentencias ni enviar datos a Gemini. Las tablas y referencias se estiman con tokens SQL. Los nombres calificados, DDL parcial y las restricciones en ALTER pueden requerir verificación en el catálogo. En SQL original puedes consultar el texto cargado.

Al pulsar Ejecutar todo se conserva el diagnóstico de cada fallo y se compara cada propuesta recibida de Gemini con la entrada de ese intento. El rojo indica el contenido anterior y el verde la propuesta. La ubicación señalada por el analizador puede preceder al punto de inserción. La confirmación solo aparece cuando el motor acepta el DDL en una base temporal. Una comparación separada identifica las transformaciones de SQLGlot. Guardar auditoría incluye Cambios en el Markdown.

Las pestañas de destino contienen muestras recuperadas de las bases. No son traducciones literales del SQL. En MongoDB se ven documentos, en Cassandra se ven consultas y particiones y en Neo4j aparecen nodos y relaciones. Las muestras pueden corresponder a distintas filas. Usa el identificador de ejecución y las claves para comparar.

## Inicio en Windows sin terminal

1. Usa Windows con Python 3.12 de 64 bits, Tkinter, el lanzador de archivos .pyw y Docker Desktop con contenedores Linux y Compose V2. Abre Docker Desktop, espera a que indique que está activo y detén los proyectos anteriores que usen los mismos puertos. Evita borrar volúmenes.
2. Extrae todo el ZIP en una carpeta de usuario con permiso de escritura. Haz doble clic en Inicio.pyw y elige **Preparar y abrir**. El asistente instala las dependencias en .venv con salida oculta. Si Windows abre el editor, usa Abrir con y selecciona Python (ventana), pythonw.exe de tu instalación. No ejecutes desde el ZIP.
3. Pulsa **Iniciar Docker**. El programa comprueba los cinco estados antes de lanzar servicios. Si todos están listos se omite el arranque. Cada cinco segundos se informa qué comprobación de salud sigue pendiente mientras se espera la inicialización. El programa genera la configuración .env privada una vez. Espera los cinco estados listos. Conserva esa carpeta y su .env en ejecuciones posteriores. Un segundo proyecto con contraseñas nuevas y los mismos volúmenes no podrá autenticarse.
4. En **Conexión**, selecciona un modelo y pega la clave de Google AI Studio solo en el campo oculto. También se admite GEMINI_API_KEY mediante variable de entorno o en .env excluido de Git. Pulsa **Probar IA**. Espera «Prueba correcta» y el nombre del modelo. Cada solicitud usa generateContent y pide JSON. Ante 503, 502, 504 o modelo no encontrado se puede cambiar a otro Gemini de la lista. Comprueba tu nivel gratuito en AI Studio. No se activa facturación desde la app. Ante 429 revisa la cuota. Si falla la prueba pulsa **Probar IA** de nuevo. **Reanudar** solo sirve para un flujo SQL interrumpido.
5. Pulsa **Abrir SQL** y selecciona mysql.sql o postgres.sql. Cada uno contiene tres tablas relacionadas y un cierre faltante. Los archivos control_ son válidos y permiten aislar errores de infraestructura. Introduce 1 a 50 filas por tabla y pulsa **Ejecutar todo**. Se enviarán el DDL y metadatos o registros sintéticos al servicio. Usa solo ejemplos académicos. La aplicación invoca Docker internamente. No hay que escribir comandos.
6. Revisa SQL original, SQL revisado, Auditoría y las cuatro pestañas de datos. **Guardar auditoría** exporta Markdown. Verifica que no haya secretos y agrega capturas reales al informe. Para Neo4j pulsa **Ver grafo** y abre la vista de nodos RegistroBDII en Neo4j Browser. Si hay varios ensayos, filtra por la propiedad _run que muestra la app.
7. Si el servicio se cae, conserva la ventana abierta. **Reanudar** reintenta la fase pendiente. La inspección y el poblado forman una unidad transaccional y se repiten juntos si fallan. El avance solo se conserva en memoria. **Ejecutar todo** crea otra ejecución. Para detener los contenedores usa el botón de detener en Docker Desktop, proyecto bdii-agentes.

## Puertos publicados en 127.0.0.1

| Motor | Puerto | Acceso de laboratorio |
|---|---|---|
| PostgreSQL | 15432 | Usuario bdii, PG_PASS. En DBeaver elige la base bd… del registro y el esquema public. |
| MySQL | 13306 | Usuario bdii, MY_PASS. Elige la base bd… de la ejecución. |
| MongoDB | 27018 | Usuario bdii, MONGO_PASS, autenticación admin. En Compass selecciona la base bd… |
| Cassandra | 19042 | Laboratorio sin autenticación en puerto de bucle local. La pestaña Cassandra usa cqlsh internamente. |
| Neo4j | 17474 y 17687 | Browser en http://localhost:17474 y conexión bolt://localhost:17687. Usuario neo4j y NEO_PASS. |

Las contraseñas de bases se generan en .env. No proyectes ese archivo. Evita subir .env, .venv, registros y capturas con claves. El presupuesto máximo conjunto de los contenedores es 6,5 GiB más la sobrecarga. No se ha medido su comportamiento en el PC de destino.

## Responsabilidades y límites

Inicio.pyw prepara el entorno. app.py controla la ventana y la cola de eventos. flujo.py coordina seis etapas. remoto.py envía solicitudes con roles distintos a Gemini. detector.py calcula evidencia ponderada. relacional.py inspecciona y llena el esquema. destinos.py implementa las migraciones. entorno.py administra Compose. No hay una reparación por reglas ni una IA simulada en la aplicación.

Se acepta DDL académico con CREATE TABLE, CREATE INDEX y ALTER TABLE ADD CONSTRAINT, sin bases externas. Se requieren PK y dependencias sin ciclos. Se filtran operaciones fuera del alcance. No es un entorno para SQL hostil. SQLGlot puede normalizar el DDL, por eso el SQL revisado puede diferir incluso sin reparación. La IA propone valores y el código asigna FK de padres existentes. Para tablas puente de dos FK que forman la PK, con padres distintos y sin unicidad individual, desde tres filas se cruzan las primeras parejas para mostrar multiplicidad en ambos sentidos. Los demás casos se asignan por posición. Cada ejecución usa nombres nuevos. MySQL puede confirmar DDL implícitamente, así que además del intento de reversión se descarta la base de prueba. Los errores transitorios admiten cuatro solicitudes por llamada. Un corte en una escritura puede dejar datos parciales en un destino. Verifica los conteos antes de presentar.

Las pruebas de test_proyecto.py utilizan respuestas simuladas y SQLite en memoria para aislar la lógica. No sustituyen una ejecución de integración real. La aplicación no usa SQLite. Los modelos de Cassandra guardan una clave de partición y orden textual más el identificador y un documento desnormalizado con padres. La selección de claves depende del plan del modelo. El grafo conserva las tablas puente como nodos con sus relaciones entrantes. Los casos de ciclos, tipos complejos y restricciones avanzadas requieren pruebas adicionales.


## Pruebas de la versión 5

Conserva la auditoría de la prueba anterior. Ejecuta una prueba nueva con postgres.sql, cinco filas y un identificador nuevo. Los datos anteriores no se modifican. Si Gemini elige embeber pedidos y detalles, expande hijos_pedidos y después hijos_detalles en el mismo cliente. Cassandra muestra la consulta física por grupo con un valor de ejemplo, ordenada por la columna textual orden. El grafo se lee del padre al hijo. Verifica el identificador de la ejecución para distinguir el grafo nuevo del anterior. En este ejemplo espera 15 nodos y 10 relaciones. Las nuevas comprobaciones automáticas son aisladas, no demuestran el funcionamiento real de los tres motores.

## Verificación de la versión 8

Guarda la auditoría anterior. Abre ejemplos_sql/prueba_matriculas_mysql.sql, elige 7 filas y pulsa Ejecutar todo. MySQL debe rechazar cursos(codigo) y Gemini debe proponer cursos(id). En Relacional busca tres matrículas con dos estudiantes y dos cursos distintos en total. Con siete matrículas repartidas de este modo quedarán un curso y un estudiante sin matrícula. En Neo4j revisa que los verbos se lean del padre al hijo. Si aparece PERTENECE_A o TIENE seguido del nombre del padre se solicita una revisión adicional a Gemini. Esta comprobación cubre patrones concretos y requiere revisión visual. La ejecución crea otro identificador y conserva la anterior.
