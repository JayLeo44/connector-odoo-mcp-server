"""Tools MCP para Inventario/Stock (stock.picking, stock.picking.type,
stock.location, motivos de transferencia).

Pensadas para explorar datos reales de una instancia Odoo (picking
types existentes, transferencias ya hechas, motivos configurados) antes
de diseñar una integracion sobre supuestos -- mismo criterio que las
demas tools de este conector: leer lo que de verdad hay en Odoo, no lo
que se recuerda o se infiere del codigo.

Contactos (res.partner) viven en partners.py, no acá.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..odoo_client import OdooClient

PICKING_TYPE_FIELDS = ["id", "name", "code", "sequence_code", "warehouse_id", "active"]

PICKING_FIELDS = [
    "id",
    "name",
    "picking_type_id",
    "partner_id",
    "state",
    "origin",
    "scheduled_date",
    "location_id",
    "location_dest_id",
]

PICKING_FIELDS_FULL = PICKING_FIELDS + ["note"]

MOVE_LINE_FIELDS = [
    "id",
    "product_id",
    # product_uom_qty NO existe en stock.move.line (es de stock.move,
    # la cantidad planeada) -- aca solo aplica "quantity", lo que
    # realmente se movio/confirmo por linea.
    "quantity",
    "lot_id",
    "location_id",
    "location_dest_id",
    "state",
]


def register(mcp: FastMCP, client: OdooClient) -> None:

    @mcp.tool()
    def odoo_stock_list_picking_types(
        name: str | None = None, limit: int = 30
    ) -> list[dict[str, Any]]:
        """Lista tipos de operacion de inventario (stock.picking.type),
        ej. "Recepciones", "Entregas", "Transferencias internas" o
        cualquier tipo custom (como uno de "Devolucion a Proveedor" si
        existe en esta instancia).

        Args:
            name: filtra por nombre (busqueda parcial).
            limit: maximo de registros a devolver (default 30).
        """
        domain: list = []
        if name:
            domain.append(("name", "ilike", name))
        return client.search_read(
            "stock.picking.type", domain, PICKING_TYPE_FIELDS, limit=limit
        )

    @mcp.tool()
    def odoo_stock_list_pickings(
        picking_type_id: int | None = None,
        picking_type_name: str | None = None,
        partner_name: str | None = None,
        state: str | None = None,
        origin: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Lista transferencias (stock.picking).

        Args:
            picking_type_id: filtra por el ID exacto del tipo de
                operacion (ver odoo_stock_list_picking_types). Mucho
                mas rapido que picking_type_name en instancias grandes
                -- preferir este cuando ya se conoce el id, porque un
                ilike sobre picking_type_id.name hace un join de texto
                contra TODOS los tipos de la compania (puede haber
                cientos con el mismo nombre en instancias
                multi-almacen) y puede tardar o dar timeout.
            picking_type_name: filtra por nombre del tipo de operacion
                (busqueda parcial), ej. "Devolucion". Se ignora si se
                pasa picking_type_id.
            partner_name: filtra por nombre del contacto (proveedor/
                cliente) asociado.
            state: filtra por estado ('draft', 'waiting', 'confirmed',
                'assigned', 'done', 'cancel').
            origin: filtra por el documento de origen (busqueda
                parcial).
            limit: maximo de registros a devolver (default 20).
        """
        domain: list = []
        if picking_type_id:
            domain.append(("picking_type_id", "=", picking_type_id))
        elif picking_type_name:
            domain.append(("picking_type_id.name", "ilike", picking_type_name))
        if partner_name:
            domain.append(("partner_id.name", "ilike", partner_name))
        if state:
            domain.append(("state", "=", state))
        if origin:
            domain.append(("origin", "ilike", origin))
        return client.search_read(
            "stock.picking", domain, PICKING_FIELDS, limit=limit, order="id desc"
        )

    @mcp.tool()
    def odoo_stock_read_picking(picking_id: int) -> dict[str, Any]:
        """Lee una transferencia completa: cabecera + sus lineas de
        movimiento (producto, cantidad, lote).

        Args:
            picking_id: ID del stock.picking.
        """
        rows = client.read("stock.picking", [picking_id], PICKING_FIELDS_FULL)
        if not rows:
            raise ValueError(f"No se encontró el picking {picking_id}.")
        picking = rows[0]
        picking["move_lines"] = client.search_read(
            "stock.move.line", [("picking_id", "=", picking_id)], MOVE_LINE_FIELDS
        )
        return picking

    @mcp.tool()
    def odoo_stock_list_picking_reasons(limit: int = 30) -> list[dict[str, Any]]:
        """Lista los motivos de transferencia configurados
        (stock.picking.reason), usados en el campo picking_reason_id de
        las transferencias (ej. NORMAL, DEVOLUCION, MERMA).

        Args:
            limit: maximo de registros a devolver (default 30).
        """
        return client.search_read(
            "stock.picking.reason", [], ["id", "name", "active"], limit=limit
        )
