#!/bin/bash
# A database and an account for Keycloak in the same server as the CMDB. The image runs it when it
# creates the volume; on an older volume run it by hand, it can be repeated:
#   docker compose exec mysql bash /docker-entrypoint-initdb.d/10-keycloak.sh
MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot <<SQL
CREATE DATABASE IF NOT EXISTS keycloak CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'keycloak'@'%';
ALTER USER 'keycloak'@'%' IDENTIFIED BY '$KEYCLOAK_DB_PASSWORD';
GRANT ALL PRIVILEGES ON keycloak.* TO 'keycloak'@'%';
SQL
