"""Tools MCP para el Knowledge de Odoo (knowledge.article).

knowledge.article.body es un campo Html (sanitize=True). Se escribe
via write(), NO via ningun metodo tipo message_post -- ese es el mismo
motivo por el que el chatter (projects.py) quedaba con el HTML escapado
a texto literal cuando se posteaba externamente: message_post() aplica
un escape defensivo al body cuando se llama desde fuera de Odoo.
write() en cambio pasa por el sanitizador normal del campo Html
(whitelist de tags), que preserva el markup real.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..odoo_client import OdooClient

ARTICLE_FIELDS = [
    "id", "name", "parent_id", "icon", "category",
    "is_article_item", "write_date",
]

ARTICLE_FIELDS_FULL = ARTICLE_FIELDS + ["body"]


def register(mcp: FastMCP, client: OdooClient) -> None:

    @mcp.tool()
    def odoo_knowledge_list_articles(
        name: str | None = None,
        parent_name: str | None = None,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        """Lista articulos del Knowledge (knowledge.article), sin el body
        (para eso usar odoo_knowledge_read_article).

        Args:
            name: filtra por titulo (busqueda parcial).
            parent_name: filtra por el titulo (parcial) del articulo
                padre -- util para listar los hijos de una carpeta, ej.
                "WMS Xadis integracion".
            limit: maximo de registros a devolver (default 30).
        """
        domain: list = []
        if name:
            domain.append(("name", "ilike", name))
        if parent_name:
            parents = client.search_read(
                "knowledge.article",
                [("name", "ilike", parent_name)],
                ["id"],
                limit=10,
            )
            parent_ids = [p["id"] for p in parents]
            if not parent_ids:
                return []
            domain.append(("parent_id", "in", parent_ids))
        return client.search_read(
            "knowledge.article", domain, ARTICLE_FIELDS, limit=limit
        )

    @mcp.tool()
    def odoo_knowledge_read_article(article_id: int) -> dict[str, Any]:
        """Devuelve un articulo completo (incluye el body en HTML) por su ID.

        Args:
            article_id: ID del knowledge.article.
        """
        rows = client.read("knowledge.article", [article_id], ARTICLE_FIELDS_FULL)
        if not rows:
            raise ValueError(f"No se encontró el artículo {article_id}.")
        return rows[0]

    @mcp.tool()
    def odoo_knowledge_create_article(
        name: str,
        parent_id: int | None = None,
        parent_name: str | None = None,
        body_html: str | None = None,
        icon: str | None = None,
    ) -> dict[str, Any]:
        """Crea un articulo nuevo en el Knowledge, opcionalmente como hijo
        de otro articulo.

        Args:
            name: titulo del articulo (requerido).
            parent_id: ID exacto del articulo padre.
            parent_name: alternativa a parent_id -- busca el padre por
                titulo (debe matchear exactamente un articulo).
            body_html: contenido como HTML (ver nota del modulo sobre por
                que aca si se puede mandar HTML real, a diferencia del
                chatter).
            icon: emoji del articulo, ej. "📘".
        """
        target_parent_id = parent_id
        if target_parent_id is None and parent_name:
            parents = client.search_read(
                "knowledge.article", [("name", "=", parent_name)], ["id"], limit=2
            )
            if len(parents) != 1:
                raise ValueError(
                    f"parent_name='{parent_name}' no matcheo exactamente un "
                    f"articulo ({len(parents)} encontrados). Usa parent_id."
                )
            target_parent_id = parents[0]["id"]

        values: dict[str, Any] = {"name": name}
        if target_parent_id is not None:
            values["parent_id"] = target_parent_id
        if icon:
            values["icon"] = icon
        new_id = client.create("knowledge.article", values)
        if body_html is not None:
            client.write("knowledge.article", [new_id], {"body": body_html})
        return {"id": new_id, "name": name, "parent_id": target_parent_id, "status": "created"}

    @mcp.tool()
    def odoo_knowledge_update_article(
        article_id: int,
        name: str | None = None,
        body_html: str | None = None,
        icon: str | None = None,
    ) -> dict[str, Any]:
        """Actualiza campos de un articulo existente. Solo cambia los
        campos provistos.

        Args:
            article_id: ID del knowledge.article a modificar.
            name: nuevo titulo, si se quiere cambiar.
            body_html: nuevo contenido como HTML (reemplaza el body
                completo, no hace merge).
            icon: nuevo emoji.
        """
        values: dict[str, Any] = {}
        if name is not None:
            values["name"] = name
        if body_html is not None:
            values["body"] = body_html
        if icon is not None:
            values["icon"] = icon
        if not values:
            raise ValueError("No se proveyó ningún campo para actualizar.")
        ok = client.write("knowledge.article", [article_id], values)
        return {"id": article_id, "updated": ok}
