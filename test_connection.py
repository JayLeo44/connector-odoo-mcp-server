"""Prueba rápida y aislada de conexión a Odoo, sin pasar por MCP.

Uso:
    python test_connection.py
"""

from odoo_mcp.config import ConfigError, OdooConfig
from odoo_mcp.odoo_client import OdooAuthError, OdooClient

# Módulos de Odoo que las distintas tools de este conector asumen
# instalados. No todas las instancias tienen todo (ej. una instancia sin
# hr_timesheet no puede usar odoo_timesheet_create) -- mejor avisarlo acá
# de entrada que dejar que cada tool falle más adelante con un error
# críptico de modelo inexistente.
REQUIRED_MODULES = ["crm", "sale", "project", "hr_timesheet", "stock", "purchase"]


def main() -> None:
    try:
        config = OdooConfig.from_env()
    except ConfigError as e:
        print(f"[config] {e}")
        return

    print(f"Conectando a {config.url} (db={config.db}, user={config.username})...")
    client = OdooClient(config)

    try:
        version = client.version()
        print("OK — versión de Odoo:", version.get("server_version"))
    except Exception as e:
        print(f"[conexión] {type(e).__name__}: {e}")
        print(
            "\nSi ves un error de certificado SSL, agrega ODOO_VERIFY_SSL=false "
            "a tu .env (solo recomendado para instancias locales/dev)."
        )
        return

    try:
        uid = client._authenticate()
        print(f"OK — autenticado como uid={uid}")
    except OdooAuthError as e:
        print(f"[auth] {e}")
        return

    partners = client.search_read("res.partner", limit=1)
    print(f"OK — acceso a datos confirmado (res.partner: {len(partners)} registro(s) leído(s)).")

    installed = {
        row["name"]
        for row in client.search_read(
            "ir.module.module",
            [("name", "in", REQUIRED_MODULES), ("state", "=", "installed")],
            ["name"],
        )
    }
    print("\nMódulos requeridos por las tools de este conector:")
    missing = []
    for name in REQUIRED_MODULES:
        if name in installed:
            print(f"  OK  {name}")
        else:
            print(f"  --  {name} (no instalado)")
            missing.append(name)
    if missing:
        print(
            f"\nAviso: {', '.join(missing)} no está(n) instalado(s) en esta "
            "instancia -- las tools que dependen de ellos van a fallar."
        )

    print("\nTodo funcionando correctamente.")


if __name__ == "__main__":
    main()
