CREATE TABLE clientes (id SERIAL PRIMARY KEY, nombre VARCHAR(60) NOT NULL);
CREATE TABLE pedidos (id SERIAL PRIMARY KEY, cliente_id INT NOT NULL, FOREIGN KEY (cliente_id) REFERENCES clientes(id));
CREATE TABLE detalles (id SERIAL PRIMARY KEY, pedido_id INT NOT NULL, cantidad INT CHECK (cantidad > 0), FOREIGN KEY (pedido_id) REFERENCES pedidos(id));