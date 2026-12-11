"""Tool generica de solo lectura para investigar cualquier modelo Odoo
sin tener que agregar una tool dedicada cada vez que hace falta mirar un
modelo nuevo (ej. product.packaging, product.segmentation.type). Para
escritura/creacion seguimos agregando tools especificas a proposito --
esta es deliberadamente read-only.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..odoo_client import OdooClient


def register(mcp: FastMCP, client: OdooClient) -> None:

    @mcp.tool()
    def odoo_search_read(
        model: str,
        fields: list[str],
        domain: list | None = None,
        limit: int = 20,
        order: str | None = None,
    ) -> list[dict[str, Any]]:
        """Lee registros de CUALQUIER modelo Odoo (search_read generico,
        solo lectura). Util para investigar un modelo nuevo sin tener
        que agregar una tool dedicada.

        Args:
            model: nombre tecnico del modelo, ej. "product.packaging".
            fields: lista de campos a traer, ej. ["id","name","qty"].
            domain: dominio de busqueda estilo Odoo, ej.
                [["product_id","=",123]]. Vacio/None trae todo (respeta
                el limit).
            limit: maximo de registros a devolver (default 20).
            order: ej. "id desc".
        """
        return client.search_read(
            model, domain or [], fields, limit=limit, order=order or None
        )
