workspace "CMDB y Trazabilidad" "Modelo C4 del backend de Configuration Management." {

    !identifiers hierarchical

    model {
        client = person "Cliente REST" "Usuario o sistema que consulta y mantiene la CMDB."
        agent = softwareSystem "Agente de IA" "Cliente MCP que consulta y registra información." "Externo"

        cmdb = softwareSystem "CMDB y Trazabilidad" "Gestiona CIs, relaciones con vigencia, funcionalidades y su impacto." {
            api = container "API REST" "Expone /api/v1: crear y reemplazar relaciones, y consultar impacto." "Python, FastAPI" {
                router = component "Router v1" "Valida la entrada, aplica idempotencia y traduce errores de dominio a HTTP." "app/api/v1/rels.py"
                rel = component "Servicio de relaciones" "Crea y reemplaza relaciones; valida tipos de CI y vigencia." "app/services/rel_service.py"
                impact = component "Servicio de impacto" "Recorre relaciones vigentes y el DAG de funcionalidades." "app/services/impact_service.py"
            }
            mcp = container "Servidor MCP" "Expone tools para agentes de IA." "Python, FastMCP" {
                tools = component "Tools MCP" "Crear relación, registrar caso de prueba y analizar impacto." "app/mcp_server.py"
                rel = component "Servicio de relaciones" "Crea relaciones; mismo módulo que usa la API." "app/services/rel_service.py"
                trace = component "Servicio de trazabilidad" "Registra casos de prueba y su traza a criterios de aceptación." "app/services/trace_service.py"
                impact = component "Servicio de impacto" "Recorre relaciones vigentes; mismo módulo que usa la API." "app/services/impact_service.py"
            }
            db = container "Base de datos" "CIs, relaciones, funcionalidades, trazabilidad ágil y claves de idempotencia." "MySQL 8.0" "Base de datos"
        }

        client -> cmdb.api.router "Usa" "HTTP/JSON"
        agent -> cmdb.mcp.tools "Invoca tools" "MCP"

        cmdb.api -> cmdb.db "Lee y escribe" "SQL"
        cmdb.mcp -> cmdb.db "Lee y escribe" "SQL"

        cmdb.api.router -> cmdb.api.rel "Crea y reemplaza relaciones"
        cmdb.api.router -> cmdb.api.impact "Consulta impacto"
        cmdb.api.router -> cmdb.db "Lee y guarda claves de idempotencia" "SQL"
        cmdb.api.rel -> cmdb.db "Lee y escribe" "SQL"
        cmdb.api.impact -> cmdb.db "Lee" "SQL"

        cmdb.mcp.tools -> cmdb.mcp.rel "Crea relaciones"
        cmdb.mcp.tools -> cmdb.mcp.trace "Registra casos de prueba"
        cmdb.mcp.tools -> cmdb.mcp.impact "Consulta impacto"
        cmdb.mcp.rel -> cmdb.db "Lee y escribe" "SQL"
        cmdb.mcp.trace -> cmdb.db "Escribe" "SQL"
        cmdb.mcp.impact -> cmdb.db "Lee" "SQL"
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
