USE cmdb_traceability;

INSERT INTO ci_type (code, name, description) VALUES
  ('WEB_PORTAL', 'Web Portal', 'Aplicación web de mayor composición orientada a usuarios'),
  ('MICROSERVICE', 'Microservice', 'Servicio backend de alcance acotado'),
  ('DATABASE', 'Database', 'Motor o instancia de persistencia')
ON DUPLICATE KEY UPDATE name = VALUES(name);

INSERT INTO rel_type (code, name, description, is_active) VALUES
  ('COMPOSITION', 'Composition', 'Ejemplo de catálogo: relación parte-todo de ciclo de vida acoplado', 1),
  ('HIERARCHY', 'Hierarchy', 'Ejemplo de catálogo: estructura jerárquica o de niveles', 1),
  ('DEPENDENCY', 'Dependency', 'Dependencia operativa o de consumo entre CIs', 1)
ON DUPLICATE KEY UPDATE description = VALUES(description);
