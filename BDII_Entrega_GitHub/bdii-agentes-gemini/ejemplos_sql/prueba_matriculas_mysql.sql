CREATE TABLE programas (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nombre VARCHAR(70) NOT NULL UNIQUE
);

CREATE TABLE estudiantes (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nombre VARCHAR(80) NOT NULL,
    correo VARCHAR(100) NOT NULL UNIQUE,
    programa_id INT NOT NULL,
    FOREIGN KEY (programa_id) REFERENCES programas(id)
);

CREATE TABLE cursos (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nombre VARCHAR(80) NOT NULL UNIQUE,
    creditos INT NOT NULL CHECK (creditos BETWEEN 1 AND 6)
);

CREATE TABLE matriculas (
    estudiante_id INT NOT NULL,
    curso_id INT NOT NULL,
    nota DECIMAL(3,1) NOT NULL CHECK (nota BETWEEN 0 AND 5),
    PRIMARY KEY (estudiante_id, curso_id),
    FOREIGN KEY (estudiante_id) REFERENCES estudiantes(id),
    FOREIGN KEY (curso_id) REFERENCES cursos(codigo)
);
