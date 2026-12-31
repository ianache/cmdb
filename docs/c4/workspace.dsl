workspace "CMDB y Trazabilidad" "Modelo C4 del backend de Configuration Management." {

    !identifiers hierarchical

    model {
        client = person "Cliente REST" "Usuario o sistema que consulta y mantiene la CMDB."
        agent = softwareSystem "Agente de IA" "Cliente MCP que consulta y registra información." "Externo"

        idp = softwareSystem "Proveedor de identidad" "Emite los tokens y los roles de quien usa la API y el servidor MCP (OIDC). En local, Keycloak 26." "Externo"

        cmdb = softwareSystem "CMDB y Trazabilidad" "Gestiona CIs, relaciones con vigencia, funcionalidades y su impacto." {
            api = container "API REST" "Expone /api/v1: catálogos, relaciones, funcionalidades, trazabilidad, impacto y auditoría." "Python, FastAPI" {
                router = component "Routers v1" "Validan la entrada, registran la petición y traducen errores de dominio a HTTP." "app/api/"
                auth = component "Autenticación" "Valida los tokens y obtiene los roles." "app/auth.py"
                write = component "Ruta de escritura" "Una transacción, auditoría obligatoria, reintentos por bloqueo e idempotencia." "app/db/tx.py"
                catalog = component "Catálogos" "Tipos de CI y de relación." "app/services/catalog_service.py"
                ci = component "CIs" "Atributos, ciclo de vida, búsqueda e historial." "app/services/ci_service.py"
                party = component "Responsables" "Personas y equipos, y de qué CIs responden." "app/services/party_service.py"
                rel = component "Relaciones" "Crea, cierra y reemplaza relaciones; valida tipos y vigencia." "app/services/rel_service.py"
                func = component "Funcionalidades" "Anclaje a CIs y DAG sin ciclos." "app/services/functionality_service.py"
                trace = component "Trazabilidad" "Épicas, historias, criterios y casos de prueba." "app/services/trace_service.py"
                offering = component "Servicios y ofertas" "Ofertas de los servicios y su catálogo." "app/services/offering_service.py"
                impact = component "Impacto" "Recorre relaciones vigentes, según su dirección, y el DAG." "app/services/impact_service.py"
                change = component "Cambios" "Decide qué escrituras exigen referencia de cambio y lleva las emergencias." "app/services/change_service.py"
                provenance = component "Procedencia y discrepancias" "Fuentes, origen de cada valor y diferencias por resolver." "app/services/provenance_service.py"
                load = component "Cargas" "Carga CIs desde una fuente y los concilia." "app/services/load_service.py"
                verification = component "Verificación" "Comprobaciones contra la realidad y resolución de discrepancias." "app/services/verification_service.py"
                baseline = component "Líneas base" "Fotos de CIs y relaciones, y su comparación." "app/services/baseline_service.py"
                agreement = component "Contratos" "Acuerdos con proveedores y los CIs que cubren." "app/services/agreement_service.py"
                finding = component "Hallazgos" "Vulnerabilidades que informan herramientas externas." "app/services/finding_service.py"
                indicator = component "Indicadores" "Completitud, exactitud y vigencia de la información." "app/services/indicator_service.py"
                audit = component "Auditoría" "Registra quién, qué y por qué de cada escritura, y lo consulta." "app/services/audit_service.py"
            }
            mcp = container "Servidor MCP" "Expone tools para agentes de IA." "Python, FastMCP" {
                tools = component "Tools MCP" "Doce tools con las mismas reglas que la API." "app/mcp_server.py"
                auth = component "Autenticación" "Valida los tokens por HTTP; por stdio, la identidad es configurada." "app/mcp_http.py"
                write = component "Ruta de escritura" "Mismo módulo que usa la API." "app/db/tx.py"
                rel = component "Relaciones" "Mismo módulo que usa la API." "app/services/rel_service.py"
                func = component "Funcionalidades" "Mismo módulo que usa la API." "app/services/functionality_service.py"
                ci = component "CIs" "Mismo módulo que usa la API." "app/services/ci_service.py"
                trace = component "Trazabilidad" "Mismo módulo que usa la API." "app/services/trace_service.py"
                offering = component "Servicios y ofertas" "Mismo módulo que usa la API." "app/services/offering_service.py"
                impact = component "Impacto" "Mismo módulo que usa la API." "app/services/impact_service.py"
                change = component "Cambios" "Mismo módulo que usa la API." "app/services/change_service.py"
                verification = component "Verificación" "Mismo módulo que usa la API." "app/services/verification_service.py"
                baseline = component "Líneas base" "Mismo módulo que usa la API." "app/services/baseline_service.py"
                agreement = component "Contratos" "Mismo módulo que usa la API." "app/services/agreement_service.py"
                finding = component "Hallazgos" "Mismo módulo que usa la API." "app/services/finding_service.py"
                indicator = component "Indicadores" "Mismo módulo que usa la API." "app/services/indicator_service.py"
                audit = component "Auditoría" "Mismo módulo que usa la API." "app/services/audit_service.py"
            }
            db = container "Base de datos" "CIs, relaciones, funcionalidades, trazabilidad ágil, auditoría y claves de idempotencia." "MySQL 8.0" "Base de datos"
        }

        client -> cmdb.api.router "Usa" "HTTP/JSON"
        agent -> cmdb.mcp.tools "Invoca tools" "MCP"

        cmdb.api.auth -> idp "Obtiene las claves de firma" "HTTPS"
        client -> idp "Obtiene un token" "OIDC"
        cmdb.mcp.auth -> idp "Obtiene las claves de firma" "HTTPS"
        agent -> idp "Inicia la sesión de una persona" "OAuth 2.1"
        cmdb.mcp.tools -> cmdb.mcp.auth "Usa"

        cmdb.api -> cmdb.db "Lee y escribe" "SQL"
        cmdb.mcp -> cmdb.db "Lee y escribe" "SQL"

        cmdb.api.router -> cmdb.api.auth "Usa"
        cmdb.api.router -> cmdb.api.write "Usa"
        cmdb.api.router -> cmdb.api.audit "Consulta"
        cmdb.api.router -> cmdb.api.catalog "Usa"
        cmdb.api.router -> cmdb.api.ci "Usa"
        cmdb.api.router -> cmdb.api.party "Usa"
        cmdb.api.router -> cmdb.api.offering "Usa"
        cmdb.api.offering -> cmdb.db "Lee y escribe" "SQL"
        cmdb.api.offering -> cmdb.api.audit "Registra"
        cmdb.api.impact -> cmdb.api.offering "Consulta"
        cmdb.api.impact -> cmdb.api.ci "Consulta etapas"
        cmdb.mcp.impact -> cmdb.mcp.offering "Consulta"
        cmdb.mcp.impact -> cmdb.mcp.ci "Consulta etapas"
        cmdb.mcp.offering -> cmdb.db "Lee" "SQL"
        cmdb.api.router -> cmdb.api.change "Usa"
        cmdb.api.change -> cmdb.db "Lee y escribe" "SQL"
        cmdb.api.change -> cmdb.api.audit "Registra"
        cmdb.api.router -> cmdb.api.provenance "Usa"
        cmdb.api.provenance -> cmdb.db "Lee y escribe" "SQL"
        cmdb.api.provenance -> cmdb.api.audit "Registra"
        cmdb.api.router -> cmdb.api.load "Usa"
        cmdb.api.load -> cmdb.db "Lee y escribe" "SQL"
        cmdb.api.load -> cmdb.api.audit "Registra"
        cmdb.api.router -> cmdb.api.verification "Usa"
        cmdb.api.verification -> cmdb.db "Lee y escribe" "SQL"
        cmdb.api.verification -> cmdb.api.audit "Registra"
        cmdb.api.router -> cmdb.api.baseline "Usa"
        cmdb.api.baseline -> cmdb.db "Lee y escribe" "SQL"
        cmdb.api.baseline -> cmdb.api.audit "Registra"
        cmdb.api.ci -> cmdb.api.change "Comprueba la referencia"
        cmdb.api.party -> cmdb.api.change "Comprueba la referencia"
        cmdb.api.rel -> cmdb.api.change "Comprueba la referencia"
        cmdb.api.offering -> cmdb.api.change "Comprueba la referencia"
        cmdb.api.func -> cmdb.api.change "Comprueba la referencia"
        cmdb.api.ci -> cmdb.api.provenance "Registra el origen"
        cmdb.api.load -> cmdb.api.ci "Escribe CIs"
        cmdb.api.load -> cmdb.api.provenance "Abre discrepancias"
        cmdb.api.verification -> cmdb.api.ci "Escribe CIs"
        cmdb.api.verification -> cmdb.api.provenance "Abre y cierra discrepancias"
        cmdb.api.baseline -> cmdb.api.ci "Consulta"
        cmdb.mcp.rel -> cmdb.mcp.change "Comprueba la referencia"
        cmdb.mcp.change -> cmdb.db "Lee y escribe" "SQL"
        cmdb.mcp.verification -> cmdb.db "Lee" "SQL"
        cmdb.mcp.baseline -> cmdb.db "Lee" "SQL"
        cmdb.mcp.baseline -> cmdb.mcp.ci "Consulta"
        cmdb.api.router -> cmdb.api.agreement "Usa"
        cmdb.api.agreement -> cmdb.db "Lee y escribe" "SQL"
        cmdb.api.agreement -> cmdb.api.audit "Registra"
        cmdb.api.agreement -> cmdb.api.change "Comprueba la referencia"
        cmdb.api.router -> cmdb.api.finding "Usa"
        cmdb.api.finding -> cmdb.db "Lee y escribe" "SQL"
        cmdb.api.finding -> cmdb.api.audit "Registra"
        cmdb.api.finding -> cmdb.api.provenance "Consulta la fuente"
        cmdb.api.router -> cmdb.api.indicator "Usa"
        cmdb.api.indicator -> cmdb.api.ci "Cuenta CIs"
        cmdb.mcp.tools -> cmdb.mcp.agreement "Usa"
        cmdb.mcp.agreement -> cmdb.db "Lee" "SQL"
        cmdb.mcp.tools -> cmdb.mcp.finding "Usa"
        cmdb.mcp.finding -> cmdb.db "Lee" "SQL"
        cmdb.mcp.tools -> cmdb.mcp.indicator "Usa"
        cmdb.mcp.indicator -> cmdb.mcp.ci "Cuenta CIs"
        cmdb.api.router -> cmdb.api.rel "Usa"
        cmdb.api.router -> cmdb.api.func "Usa"
        cmdb.api.router -> cmdb.api.trace "Usa"
        cmdb.api.router -> cmdb.api.impact "Usa"
        cmdb.mcp.tools -> cmdb.mcp.write "Usa"
        cmdb.mcp.tools -> cmdb.mcp.rel "Usa"
        cmdb.mcp.tools -> cmdb.mcp.func "Usa"
        cmdb.mcp.tools -> cmdb.mcp.trace "Usa"
        cmdb.mcp.tools -> cmdb.mcp.impact "Usa"
        cmdb.api.write -> cmdb.db "Lee y escribe" "SQL"
        cmdb.api.catalog -> cmdb.db "Lee y escribe" "SQL"
        cmdb.api.rel -> cmdb.db "Lee y escribe" "SQL"
        cmdb.api.func -> cmdb.db "Lee y escribe" "SQL"
        cmdb.api.trace -> cmdb.db "Lee y escribe" "SQL"
        cmdb.api.impact -> cmdb.db "Lee" "SQL"
        cmdb.api.catalog -> cmdb.api.audit "Registra"
        cmdb.api.ci -> cmdb.api.audit "Registra y consulta"
        cmdb.api.party -> cmdb.api.audit "Registra"
        cmdb.api.ci -> cmdb.db "Lee y escribe" "SQL"
        cmdb.api.party -> cmdb.db "Lee y escribe" "SQL"
        cmdb.mcp.tools -> cmdb.mcp.ci "Usa"
        cmdb.mcp.tools -> cmdb.mcp.verification "Usa"
        cmdb.mcp.tools -> cmdb.mcp.baseline "Usa"
        cmdb.mcp.ci -> cmdb.db "Lee" "SQL"
        cmdb.api.rel -> cmdb.api.audit "Registra"
        cmdb.api.func -> cmdb.api.audit "Registra"
        cmdb.api.trace -> cmdb.api.audit "Registra"
        cmdb.api.audit -> cmdb.db "Lee y añade" "SQL"
        cmdb.mcp.write -> cmdb.db "Lee y escribe" "SQL"
        cmdb.mcp.rel -> cmdb.db "Lee y escribe" "SQL"
        cmdb.mcp.func -> cmdb.db "Lee y escribe" "SQL"
        cmdb.mcp.trace -> cmdb.db "Lee y escribe" "SQL"
        cmdb.mcp.impact -> cmdb.db "Lee" "SQL"
        cmdb.mcp.rel -> cmdb.mcp.audit "Registra"
        cmdb.mcp.func -> cmdb.mcp.audit "Registra"
        cmdb.mcp.trace -> cmdb.mcp.audit "Registra"
        cmdb.mcp.audit -> cmdb.db "Añade" "SQL"
    }

    views {
        systemContext cmdb "1-contexto" {
            title "C4 nivel 1: contexto"
            include *
            autoLayout tb
        }
        container cmdb "2-contenedores" {
            title "C4 nivel 2: contenedores"
            include *
            autoLayout tb
        }
        component cmdb.api "3-componentes-api" {
            title "C4 nivel 3: componentes de la API REST"
            include *
            autoLayout tb
        }
        component cmdb.mcp "3-componentes-mcp" {
            title "C4 nivel 3: componentes del servidor MCP"
            include *
            autoLayout tb
        }

        styles {
            element "Element" {
                background #1168bd
                color #ffffff
                shape RoundedBox
            }
            element "Boundary" {
                color #0b4884
            }
            element "Person" {
                background #08427b
                shape Person
            }
            element "Component" {
                background #85bbf0
                color #000000
            }
            element "Externo" {
                background #6b6b6b
            }
            element "Base de datos" {
                shape Cylinder
            }
        }
    }
}
