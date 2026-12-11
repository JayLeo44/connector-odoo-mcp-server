# odoo-mcp-server

Servidor MCP (Model Context Protocol) que conecta **Claude** — Desktop, Cowork o Claude Code — con **Odoo ERP** vía XML-RPC, sin necesidad de instalar ningún módulo dentro de Odoo.

Pensado especialmente para usarse con **tareas programadas de Cowork**: que Claude cree leads, mueva tareas de proyecto, registre horas, deje un resumen en el chatter o consulte stock de forma autónoma, en horario definido.

## Características

- Conexión estándar por XML-RPC (`/xmlrpc/2/common` y `/xmlrpc/2/object`), compatible con Odoo Community y Enterprise, self-hosted u Odoo.sh/Odoo Online.
- Autenticación por API Key (no expone tu contraseña).
- Soporte **multi-instancia**: el mismo código puede apuntar a distintas bases Odoo (ej. producción y una instancia de cliente) sin duplicar el proyecto, vía `ODOO_ENV_FILE`.
- Tools organizadas en un módulo por modelo/concern de Odoo (ver [Tools disponibles](#tools-disponibles)):
  CRM, Ventas, Inventario, Compras, Proyectos y Tareas, Chatter, Hojas de horas, Contactos, Knowledge, y una tool genérica de solo lectura para cualquier otro modelo.
- Configuración de credenciales 100% vía `.env` (nunca hardcodeadas ni versionadas).

## Instalación

Requiere Python 3.10+.

```bash
git clone <url-del-repo>
cd odoo-mcp-server
pip install -e .
```

## Configuración

1. Copia el archivo de ejemplo:

   ```bash
   cp .env.example .env
   ```

2. Completa `.env` con los datos de tu instancia. Hay **dos formas de autenticar**, elige una:

   **Opción A — API Key (recomendada)**

   ```
   ODOO_URL=https://tuinstancia.odoo.com
   ODOO_DB=nombre_de_tu_bd
   ODOO_USERNAME=usuario@tuempresa.com
   ODOO_API_KEY=tu_api_key_aqui
   ```

   La API Key se genera en Odoo desde **Ajustes → Usuarios → (tu usuario) → pestaña "Seguridad de la cuenta" → Claves API → Nueva clave API**. Es revocable sin tocar tu contraseña de login, y es la forma recomendada para producción.

   **Opción B — Password (si no tienes acceso para generar una API Key)**

   ```
   ODOO_URL=https://tuinstancia.odoo.com
   ODOO_DB=nombre_de_tu_bd
   ODOO_USERNAME=usuario@tuempresa.com
   ODOO_PASSWORD=tu_password
   ```

   Deja `ODOO_API_KEY` vacío o sin definir. Funciona igual (Odoo acepta password en el mismo parámetro de autenticación XML-RPC), pero es menos seguro: revocar el acceso implica cambiar tu contraseña de login, y si el password se filtra, compromete la cuenta completa (no solo el conector). Útil sobre todo para probar rápido contra una instancia local/dev, como en este mismo repo lo hicimos durante el desarrollo.

   Si ambas variables están presentes, `ODOO_API_KEY` tiene prioridad.

   **Instancia local con certificado self-signed o sin HTTPS real:** revisa también `ODOO_VERIFY_SSL` y la nota sobre `http://` vs `https://` en [Troubleshooting](#troubleshooting) — es el error más común al conectar contra una instancia local.

3. `.env` ya está en `.gitignore` — nunca se sube al repositorio.

### Múltiples instancias Odoo (`ODOO_ENV_FILE`)

Si necesitas que Claude hable con más de una instancia Odoo (ej. tu propia empresa y la de un cliente), no hace falta clonar el proyecto de nuevo: crea un `.env` adicional por instancia (ej. `.env.cliente`) y, en cada registro de servidor MCP de `claude_desktop_config.json`, pasa el nombre de ese archivo vía la variable de entorno `ODOO_ENV_FILE`:

```json
{
  "mcpServers": {
    "odoo": {
      "command": "odoo-mcp-server"
    },
    "odoo-cliente": {
      "command": "odoo-mcp-server",
      "env": { "ODOO_ENV_FILE": ".env.cliente" }
    }
  }
}
```

Cada servidor queda expuesto con su propio nombre y su propio set de tools (`odoo__odoo_ping`, `odoo-cliente__odoo_ping`, etc.), apuntando a bases distintas con el mismo código. El secreto en sí nunca viaja por `claude_desktop_config.json` — solo el nombre del archivo `.env.*`, que vive localmente junto al proyecto.

## Uso con Claude Desktop / Cowork

Agrega el servidor a tu `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "odoo": {
      "command": "odoo-mcp-server"
    }
  }
}
```

O, si prefieres no instalarlo globalmente, apuntando al intérprete del entorno virtual:

```json
{
  "mcpServers": {
    "odoo": {
      "command": "/ruta/a/tu/venv/bin/odoo-mcp-server"
    }
  }
}
```

Reinicia Claude Desktop (cierra la app desde el ícono de la bandeja del sistema con **Quit/Salir** — cerrar solo la ventana no recarga la configuración) y el conector debería aparecer disponible.

### Windows + WSL

Si instalaste el venv dentro de WSL pero Claude Desktop corre nativo en Windows, invócalo a través de `wsl.exe` apuntando directo al Python del venv (evita `bash -lc`: un shell de login puede imprimir texto extra en stdout — motd, prompts de activación, etc. — y eso rompe el protocolo MCP, que exige stdout limpio):

```json
{
  "mcpServers": {
    "odoo": {
      "command": "wsl.exe",
      "args": [
        "-e",
        "/ruta/wsl/a/tu/proyecto/odoo-mcp-server/venv/bin/python3",
        "-m",
        "odoo_mcp.server"
      ]
    }
  }
}
```

La ruta del proyecto en formato WSL para una carpeta de Windows es `/mnt/c/Users/TuUsuario/...`.

## Verificar conexión

Con el `.env` configurado, puedes probar el arranque manualmente:

```bash
python -m odoo_mcp.server
```

O ejecutar `python test_connection.py` para una prueba aislada (sin pasar por MCP) que además avisa qué módulos de Odoo requeridos por las tools (crm, sale, project, hr_timesheet, stock, purchase) no están instalados en esa instancia.

Desde Claude, invoca el tool `odoo_ping` para confirmar conectividad y ver la versión de tu instancia Odoo.

## Tools disponibles

Cada tabla corresponde a un módulo de `src/odoo_mcp/tools/`, uno por modelo/concern de Odoo.

### CRM (`crm.py`)
| Tool | Descripción |
|---|---|
| `odoo_crm_list_leads` | Lista leads/oportunidades, con filtros por etapa, vendedor y tipo. |
| `odoo_crm_create_lead` | Crea un lead u oportunidad nuevo. |
| `odoo_crm_update_lead` | Actualiza campos de un lead existente. |

### Ventas (`sales.py`)
| Tool | Descripción |
|---|---|
| `odoo_sales_list_orders` | Lista cotizaciones/pedidos de venta. |
| `odoo_sales_create_order` | Crea una cotización con líneas de producto. |

### Inventario (`inventory.py`)
| Tool | Descripción |
|---|---|
| `odoo_inventory_list_products` | Lista productos y su stock disponible. |

### Compras (`purchase.py`)
| Tool | Descripción |
|---|---|
| `odoo_purchase_list_orders` | Lista órdenes de compra. |
| `odoo_purchase_create_order` | Crea una orden de compra con líneas. |

### Proyectos y Tareas (`projects.py`)
| Tool | Descripción |
|---|---|
| `odoo_project_list_projects` | Lista proyectos. |
| `odoo_project_list_tasks` | Lista tareas, con filtros por proyecto, responsable y etapa. |
| `odoo_project_read_task` | Lee una tarea puntual por su ID exacto. |
| `odoo_project_create_task` | Crea una tarea dentro de un proyecto. |
| `odoo_project_update_task` | Actualiza una tarea (ej. cambiar de etapa/kanban). |

### Chatter (`mail.py`)
| Tool | Descripción |
|---|---|
| `odoo_project_post_message` | Publica un mensaje o nota en el chatter de una tarea. Recibe texto plano (párrafos y listas con "- ") y arma el HTML real, evitando el escape defensivo de `message_post` llamado por XML-RPC externo. |
| `odoo_project_read_messages` | Lee los últimos mensajes/notas del chatter de una tarea, para revisar lo publicado antes de sumar más. |
| `odoo_message_delete` | Elimina un mensaje del chatter por ID (para corregir publicaciones). |

### Hojas de horas (`timesheets.py`)
| Tool | Descripción |
|---|---|
| `odoo_timesheet_create` | Registra una línea de hoja de horas (`account.analytic.line`) sobre una tarea. |
| `odoo_timesheet_delete` | Elimina una línea de hoja de horas por ID. |

### Contactos (`partners.py`)
| Tool | Descripción |
|---|---|
| `odoo_partner_search` | Busca contactos (`res.partner`) por nombre o identificación (vat); puede filtrar solo proveedores. |

### Inventario/Stock — transferencias (`stock.py`)
| Tool | Descripción |
|---|---|
| `odoo_stock_list_picking_types` | Lista tipos de operación de inventario (recepciones, entregas, transferencias internas, etc.). |
| `odoo_stock_list_pickings` | Lista transferencias (`stock.picking`), con filtros por tipo, contacto, estado y origen. |
| `odoo_stock_read_picking` | Lee una transferencia completa: cabecera + líneas de movimiento. |
| `odoo_stock_list_picking_reasons` | Lista los motivos de transferencia configurados. |

### Knowledge (`knowledge.py`)
| Tool | Descripción |
|---|---|
| `odoo_knowledge_list_articles` | Lista artículos de Knowledge, con filtros por nombre o artículo padre. |
| `odoo_knowledge_read_article` | Lee un artículo completo (incluye su body). |
| `odoo_knowledge_create_article` | Crea un artículo nuevo, opcionalmente bajo un padre. |
| `odoo_knowledge_update_article` | Actualiza nombre/contenido/ícono de un artículo existente. |

### Genérico (`generic.py`)
| Tool | Descripción |
|---|---|
| `odoo_search_read` | Lectura genérica de solo lectura sobre cualquier modelo de Odoo, para investigar un modelo nuevo sin agregar una tool dedicada. |

### General (`server.py`)
| Tool | Descripción |
|---|---|
| `odoo_ping` | Verifica conectividad y devuelve la versión de Odoo. |

## Troubleshooting

**`SSLEOFError: UNEXPECTED_EOF_WHILE_READING`**
No es un problema de certificado: el servidor está respondiendo HTTP plano, no HTTPS, en esa URL/puerto (muy común en instancias locales o en Docker). Cambia `ODOO_URL` a `http://` en vez de `https://`.

**`Autenticación rechazada por Odoo`**
Verifica `ODOO_DB` exacto (case-sensitive), y que `ODOO_USERNAME` + `ODOO_API_KEY`/`ODOO_PASSWORD` correspondan a un usuario activo con acceso a esa base de datos.

**Error de certificado SSL contra una instancia `https://` real**
Si es una instancia local/dev con certificado self-signed, agrega `ODOO_VERIFY_SSL=false` al `.env`. Nunca lo desactives contra producción.

**`ConnectionRefusedError`**
El host/puerto no es alcanzable desde donde estás corriendo el conector. Si usas WSL contra un Odoo en Windows (o viceversa), confirma que el `localhost` se reenvía entre ambos (por defecto en WSL2 sí, pero revisa tu configuración de red si no).

**`ModuleNotFoundError: No module named 'mcp.server.fastmcp'`**
Se instaló `mcp` 2.x, que renombró `FastMCP` a `MCPServer`. Este proyecto fija `mcp<2.0.0` en `pyproject.toml`; si ya tenías el venv creado desde antes, reinstala: `pip install "mcp<2.0.0" --force-reinstall`.

**`Server disconnected` en Claude Desktop (sin más detalle)**
Revisa los logs de MCP de la app (Settings → Developer → logs del servidor). Casi siempre es una excepción de Python al arrancar (dependencia faltante, `.env` no encontrado, credenciales inválidas) que se ve clara ahí. Evita invocar el server a través de un shell de login (`bash -lc`, `zsh -l`) — cualquier salida extra en stdout antes del JSON-RPC tumba la conexión.

## Seguridad

- Usa siempre una **API Key dedicada**, nunca tu contraseña de usuario.
- Considera crear un usuario Odoo con permisos acotados (grupo específico) para el conector, en lugar de un administrador.
- `.env` (y cualquier `.env.*` adicional de instancias extra) nunca debe subirse a git ni compartirse.

## Licencia

MIT
