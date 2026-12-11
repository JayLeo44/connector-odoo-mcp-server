"""Tools MCP para Contactos (res.partner)."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..odoo_client import OdooClient

PARTNER_FIELDS = [
    "id",
    "name",
    "vat",
    "supplier_rank",
    "customer_rank",
    "l10n_latam_identification_type_id",
]


def register(mcp: FastMCP, client: OdooClient) -> None:

    @mcp.tool()
    def odoo_partner_search(
        name: str | None = None,
        only_suppliers: bool = False,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Busca contactos (res.partner) por nombre o identificacion (vat).

        Args:
            name: filtra por nombre o vat (busqueda parcial).
            only_suppliers: si True, solo contactos con supplier_rank > 0.
            limit: maximo de registros a devolver (default 20).
        """
        domain: list = []
        if name:
            domain.append("|")
            domain.append(("name", "ilike", name))
            domain.append(("vat", "ilike", name))
        if only_suppliers:
            domain.append(("supplier_rank", ">", 0))
        return client.search_read("res.partner", domain, PARTNER_FIELDS, limit=limit)
