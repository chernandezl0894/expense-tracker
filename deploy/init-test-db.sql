-- Crea la base que usan los tests si no existe.
-- El entrypoint de la imagen solo ejecuta este archivo en el primer arranque
-- del volumen. Si el volumen ya existe, crea la base a mano con createdb.
SELECT 'CREATE DATABASE finance_test'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'finance_test')\gexec
