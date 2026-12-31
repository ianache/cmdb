-- Safe to run more than once.
USE cmdb_traceability;

INSERT INTO ci_type (code, name, description) VALUES
  ('WEB_PORTAL', 'Web Portal', 'Aplicación web de mayor composición orientada a usuarios'),
  ('MICROSERVICE', 'Microservice', 'Servicio backend de alcance acotado'),
  ('DATABASE', 'Database', 'Motor o instancia de persistencia')
ON DUPLICATE KEY UPDATE name = VALUES(name);

INSERT INTO rel_type (code, name, description) VALUES
  ('COMPOSITION', 'Composition', 'Ejemplo de catálogo: relación parte-todo de ciclo de vida acoplado'),
  ('HIERARCHY', 'Hierarchy', 'Ejemplo de catálogo: estructura jerárquica o de niveles'),
  ('DEPENDENCY', 'Dependency', 'Dependencia operativa o de consumo entre CIs')
ON DUPLICATE KEY UPDATE description = VALUES(description);

CREATE TEMPORARY TABLE seed_role
  SELECT 'COMPOSITION' AS rel_code, 'WEB_PORTAL' AS ci_code, 1 AS slot, 'whole' AS name
  UNION ALL SELECT 'COMPOSITION', 'MICROSERVICE', 2, 'part'
  UNION ALL SELECT 'HIERARCHY', 'WEB_PORTAL', 1, 'parent'
  UNION ALL SELECT 'HIERARCHY', 'MICROSERVICE', 2, 'child'
  UNION ALL SELECT 'DEPENDENCY', 'MICROSERVICE', 1, 'consumer'
  UNION ALL SELECT 'DEPENDENCY', 'DATABASE', 2, 'provider'
  UNION ALL SELECT 'SUPPORTED_BY', 'WEB_PORTAL', 2, 'support'
  UNION ALL SELECT 'SUPPORTED_BY', 'MICROSERVICE', 2, 'support'
  UNION ALL SELECT 'SUPPORTED_BY', 'DATABASE', 2, 'support';

INSERT IGNORE INTO rel_role_type (rel_type_id, role_slot, name, description)
  SELECT r.id, d.slot, d.name, d.name FROM seed_role d JOIN rel_type r ON r.code = d.rel_code ORDER BY r.id, d.slot;
INSERT IGNORE INTO rel_role_allowed_type (rel_role_type_id, ci_type_id)
  SELECT rrt.id, c.id FROM seed_role d
  JOIN rel_type r ON r.code = d.rel_code AND (r.code <> 'SUPPORTED_BY' OR r.name = 'Soportado por')
  JOIN rel_role_type rrt ON rrt.rel_type_id = r.id AND rrt.role_slot = d.slot
  JOIN ci_type c ON c.code = d.ci_code;
DROP TEMPORARY TABLE seed_role;

-- Ejemplo: el Portal Web se compone del microservicio de Kilometraje.
INSERT IGNORE INTO ci (ci_type_id, external_key, name, status)
  SELECT id, 'portal-web', 'Portal Web', 'ACTIVE' FROM ci_type WHERE code = 'WEB_PORTAL';
INSERT IGNORE INTO ci (ci_type_id, external_key, name, status)
  SELECT id, 'ms-kilometraje', 'Microservice Kilometraje', 'ACTIVE' FROM ci_type WHERE code = 'MICROSERVICE';

INSERT IGNORE INTO party (kind, external_key, name) VALUES ('TEAM', 'equipo-portal', 'Equipo Portal');
INSERT IGNORE INTO ci_responsibility (ci_id, role, party_id, from_date)
  SELECT c.id, 'OWNER', p.id, '2026-01-01' FROM ci c JOIN party p ON p.external_key = 'equipo-portal'
  WHERE c.external_key IN ('portal-web', 'ms-kilometraje')
    AND NOT EXISTS (SELECT 1 FROM ci_responsibility r WHERE r.ci_id = c.id AND r.role = 'OWNER');

INSERT IGNORE INTO rel (guid, rel_type_id, from_date)
  SELECT '00000000-0000-4000-8000-000000000001', id, '2026-01-01' FROM rel_type WHERE code = 'COMPOSITION';
INSERT IGNORE INTO rel_role (rel_id, rel_type_id, rel_role_type_id, ci_id, role_slot)
  SELECT r.id, r.rel_type_id, rrt.id, c.id, rrt.role_slot
  FROM rel r
  JOIN rel_role_type rrt ON rrt.rel_type_id = r.rel_type_id
  JOIN ci c ON c.external_key = IF(rrt.role_slot = 1, 'portal-web', 'ms-kilometraje')
  WHERE r.guid = '00000000-0000-4000-8000-000000000001';

INSERT IGNORE INTO functionality (code, name, anchor_ci_id)
  SELECT 'F-KILOMETRAJE', 'Consultar kilometraje', id FROM ci WHERE external_key = 'portal-web';

-- Ejemplo: el servicio que recibe el usuario, con su instancia, su base de datos y su oferta.
-- Si ya tenías tipos de relación propios con esos códigos, las relaciones de ejemplo no se crean.
INSERT IGNORE INTO ci (ci_type_id, external_key, name, status)
  SELECT id, 'srv-movilidad', 'Movilidad', 'ACTIVE' FROM ci_type WHERE code = 'BUSINESS_SERVICE';
INSERT IGNORE INTO ci (ci_type_id, external_key, name, status)
  SELECT id, 'srv-movilidad-prod', 'Movilidad (producción)', 'ACTIVE' FROM ci_type WHERE code = 'SERVICE_INSTANCE';
INSERT IGNORE INTO ci (ci_type_id, external_key, name, status)
  SELECT id, 'bd-kilometraje', 'Base de datos de Kilometraje', 'ACTIVE' FROM ci_type WHERE code = 'DATABASE';
INSERT IGNORE INTO ci_responsibility (ci_id, role, party_id, from_date)
  SELECT c.id, 'OWNER', p.id, '2026-01-01' FROM ci c JOIN party p ON p.external_key = 'equipo-portal'
  WHERE c.external_key IN ('srv-movilidad', 'srv-movilidad-prod', 'bd-kilometraje')
    AND NOT EXISTS (SELECT 1 FROM ci_responsibility r WHERE r.ci_id = c.id AND r.role = 'OWNER');
INSERT IGNORE INTO rel (guid, rel_type_id, from_date)
  SELECT '00000000-0000-4000-8000-000000000002', id, '2026-01-01' FROM rel_type
  WHERE code = 'DELIVERED_BY' AND name = 'Prestado por';
INSERT IGNORE INTO rel (guid, rel_type_id, from_date)
  SELECT '00000000-0000-4000-8000-000000000003', id, '2026-01-01' FROM rel_type
  WHERE code = 'SUPPORTED_BY' AND name = 'Soportado por';
INSERT IGNORE INTO rel (guid, rel_type_id, from_date)
  SELECT '00000000-0000-4000-8000-000000000004', id, '2026-01-01' FROM rel_type
  WHERE code = 'SUPPORTED_BY' AND name = 'Soportado por';
INSERT IGNORE INTO rel_role (rel_id, rel_type_id, rel_role_type_id, ci_id, role_slot)
  SELECT r.id, r.rel_type_id, rrt.id, c.id, rrt.role_slot
  FROM rel r
  JOIN rel_role_type rrt ON rrt.rel_type_id = r.rel_type_id
  JOIN ci c ON c.external_key = CASE
    WHEN r.guid LIKE '%2' THEN IF(rrt.role_slot = 1, 'srv-movilidad', 'srv-movilidad-prod')
    WHEN r.guid LIKE '%3' THEN IF(rrt.role_slot = 1, 'srv-movilidad-prod', 'portal-web')
    ELSE IF(rrt.role_slot = 1, 'srv-movilidad-prod', 'bd-kilometraje') END
  WHERE r.guid IN ('00000000-0000-4000-8000-000000000002', '00000000-0000-4000-8000-000000000003',
                   '00000000-0000-4000-8000-000000000004');
INSERT IGNORE INTO service_offering
    (service_ci_id, code, name, availability_target, support_hours, resolution_minutes, status)
  SELECT id, 'MOVILIDAD-ESTANDAR', 'Movilidad estándar', 99.5, 'Lunes a viernes, 8:00 a 18:00', 240, 'PUBLISHED'
  FROM ci WHERE external_key = 'srv-movilidad';


-- Ejemplo: la base de datos guarda viajes de clientes y está cubierta por un contrato.
-- Los tipos creados después de la migración se añaden al rol que trata los datos.
INSERT IGNORE INTO rel_role_allowed_type (rel_role_type_id, ci_type_id)
  SELECT rrt.id, c.id FROM rel_role_type rrt
  JOIN rel_type t ON t.id = rrt.rel_type_id AND t.code = 'HANDLES_DATA' AND t.handles_data = 1
  JOIN ci_type c ON c.code IN ('WEB_PORTAL', 'MICROSERVICE', 'DATABASE')
  WHERE rrt.role_slot = 1;
INSERT IGNORE INTO ci (ci_type_id, external_key, name, status, classification)
  SELECT id, 'datos-viajes', 'Viajes de clientes', 'ACTIVE', 'CONFIDENTIAL' FROM ci_type WHERE code = 'INFORMATION_ASSET';
INSERT IGNORE INTO ci_responsibility (ci_id, role, party_id, from_date)
  SELECT c.id, 'OWNER', p.id, '2026-01-01' FROM ci c JOIN party p ON p.external_key = 'equipo-portal'
  WHERE c.external_key = 'datos-viajes'
    AND NOT EXISTS (SELECT 1 FROM ci_responsibility r WHERE r.ci_id = c.id AND r.role = 'OWNER');
INSERT IGNORE INTO rel (guid, rel_type_id, from_date)
  SELECT '00000000-0000-4000-8000-000000000005', id, '2026-01-01' FROM rel_type
  WHERE code = 'HANDLES_DATA' AND handles_data = 1;
INSERT IGNORE INTO rel_role (rel_id, rel_type_id, rel_role_type_id, ci_id, role_slot)
  SELECT r.id, r.rel_type_id, rrt.id, c.id, rrt.role_slot
  FROM rel r
  JOIN rel_role_type rrt ON rrt.rel_type_id = r.rel_type_id
  JOIN ci c ON c.external_key = IF(rrt.role_slot = 1, 'bd-kilometraje', 'datos-viajes')
  WHERE r.guid = '00000000-0000-4000-8000-000000000005';
INSERT IGNORE INTO party (kind, external_key, name) VALUES ('SUPPLIER', 'proveedor-bd', 'Proveedor de bases de datos');
INSERT IGNORE INTO agreement (code, name, supplier_id, start_date)
  SELECT 'CT-BD', 'Soporte de bases de datos', id, '2026-01-01' FROM party
  WHERE external_key = 'proveedor-bd' AND kind = 'SUPPLIER';
INSERT IGNORE INTO agreement_ci (agreement_id, ci_id, from_date)
  SELECT a.id, c.id, '2026-01-01' FROM agreement a JOIN ci c ON c.external_key = 'bd-kilometraje'
  WHERE a.code = 'CT-BD' AND NOT EXISTS (SELECT 1 FROM agreement_ci k WHERE k.agreement_id = a.id AND k.ci_id = c.id);
