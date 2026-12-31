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

INSERT IGNORE INTO rel_role_type (rel_type_id, allowed_ci_type_id, role_slot, name, description)
SELECT r.id, c.id, d.slot, d.name, d.name
FROM (
  SELECT 'COMPOSITION' AS rel_code, 'WEB_PORTAL' AS ci_code, 1 AS slot, 'whole' AS name
  UNION ALL SELECT 'COMPOSITION', 'MICROSERVICE', 2, 'part'
  UNION ALL SELECT 'HIERARCHY', 'WEB_PORTAL', 1, 'parent'
  UNION ALL SELECT 'HIERARCHY', 'MICROSERVICE', 2, 'child'
  UNION ALL SELECT 'DEPENDENCY', 'MICROSERVICE', 1, 'consumer'
  UNION ALL SELECT 'DEPENDENCY', 'DATABASE', 2, 'provider'
) d
JOIN rel_type r ON r.code = d.rel_code
JOIN ci_type c ON c.code = d.ci_code
ORDER BY r.id, d.slot;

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
