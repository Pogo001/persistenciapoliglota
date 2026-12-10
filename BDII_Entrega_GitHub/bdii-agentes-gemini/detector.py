import os
import re
import sys
from pathlib import Path
from typing import Literal, Optional, Tuple

import sqlglot
from sqlglot.errors import SqlglotError


Dialecto = Literal["mysql", "postgres"]




# Patrones característicos para distinguir MySQL de PostgreSQL incluso con errores de sintaxis
PATRONES_MYSQL = [
    r"`[^`]+`",                      # Identificadores con backticks
    r"\bAUTO_INCREMENT\b",           # Autoincremento MySQL
    r"\bENGINE\s*=\s*\w+",           # ENGINE=InnoDB / MyISAM
    r"\bDEFAULT\s+CHARSET\b",        # DEFAULT CHARSET=utf8mb4
    r"\bUNSIGNED\b",                 # Enteros sin signo
    r"\b(TINYINT|MEDIUMINT|LONGTEXT|DATETIME)\b",
    r"\bIFNULL\s*\(",                # Función IFNULL
    r"\bLIMIT\s+\d+\s*,\s*\d+",      # LIMIT offset, count
    r"\bSHOW\s+(TABLES|DATABASES)\b",
    r"\bUSE\s+[`'\"]?\w+[`'\"]?\s*;",
]

PATRONES_POSTGRES = [
    r"\b(SMALLSERIAL|SERIAL|BIGSERIAL)\b",
    r"::[a-zA-Z_]\w*",               # Operador de cast ::tipo
    r"\bILIKE\b",                    # Búsqueda insensible a mayúsculas
    r"\bRETURNING\b",                # Cláusula RETURNING
    r"\b(JSONB|BYTEA|TIMESTAMPTZ|UUID)\b",
    r"\bGENERATED\s+(ALWAYS|BY\s+DEFAULT)\s+AS\s+IDENTITY\b",
    r"\bON\s+CONFLICT\b",            # Upsert en PostgreSQL
    r"\bCREATE\s+EXTENSION\b",
    r"\$\$.*?\$\$",                  # Bloques dollar-quoted (PL/pgSQL)
    r"\bVARCHAR\s*\(\d+\)\s*\[\]",   # Arrays nativos
]


# Para puntuar, se reemplazan los literales y comentarios por espacios.
_RUIDO = re.compile(
    r"""--[^\r\n]*|\#[^\r\n]*|/\*.*?\*/|(?P<tag>\$(?:[A-Za-z_]\w*)?\$).*?(?P=tag)|"""
    r"""'(?:''|\\.|[^'\\])*'|"(?:""|\\.|[^"\\])*"|`(?:``|[^`])*`""", re.S
)

def detectar_dialecto(sql: str) -> Tuple[Dialecto, dict]:
    limpio = _RUIDO.sub(lambda m: "`id`" if m[0].startswith("`") else " ", sql)
    detalles = {}
    for motor, patrones, pesos in [
        ("mysql", PATRONES_MYSQL, [3, 5, 5, 4, 3, 2, 2, 2, 2, 2]),
        ("postgres", PATRONES_POSTGRES, [3, 4, 3, 2, 4, 5, 4, 4, 1, 3]),
    ]:
        pistas = {}
        for patron, peso in zip(patrones, pesos):
            match = re.search(patron, limpio, re.I | re.S)
            if match:
                pistas["comillas invertidas" if patron.startswith("`") else match[0]] = peso
        detalles["patrones_" + motor] = pistas
        detalles["puntos_" + motor] = sum(pistas.values())
        detalles["valido_" + motor] = validar_sql(sql, motor)[0]
    if detalles["valido_mysql"] != detalles["valido_postgres"]:
        ganador = "mysql" if detalles["valido_mysql"] else "postgres"
        detalles["puntos_" + ganador] += 2
        detalles["patrones_" + ganador]["análisis exclusivo"] = 2
    diferencia = detalles["puntos_postgres"] - detalles["puntos_mysql"]
    detalles["empate"] = diferencia == 0
    return ("postgres" if diferencia > 0 else "mysql"), detalles


def validar_sql(sql: str, dialecto: Dialecto) -> Tuple[bool, Optional[str]]:
    """Valida la sintaxis de un script SQL bajo un dialecto específico."""
    try:
        sentencias = sqlglot.parse(sql, read=dialecto)
        if not sentencias or all(s is None for s in sentencias):
            return False, "El script está vacío o no contiene sentencias SQL válidas."
        return True, None
    except SqlglotError as e:
        return False, str(e)


