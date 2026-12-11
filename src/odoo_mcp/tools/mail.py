"""Tools MCP para el chatter (mail.message) de tareas de proyecto.

Separado de projects.py porque es un concern de mail.thread/mail.message,
no de project.task en sí -- el mismo patrón podría reusarse a futuro para
el chatter de otros modelos.
"""

from __future__ import annotations

import html
import re
from typing import Any

from mcp.server.fastmcp import FastMCP

from ..odoo_client import OdooClient


def _plain_text_to_html(text: str) -> str:
    """Convierte texto plano (parrafos separados por linea en blanco,
    items de lista con "- " al inicio) a HTML real.

    message_post() de Odoo, llamado via XML-RPC externo, le aplica un
    escape defensivo completo al body (cualquier <, >, & se escapa antes
    de envolver todo en un unico <p>, sin convertir saltos de linea a
    <br/>) -- por eso hace falta armar el HTML nosotros y escribirlo
    directo sobre mail.message.body despues (ver odoo_project_post_message),
    en vez de confiar en lo que message_post hace con el string.
    """
    blocks = re.split(r"\n\s*\n", text.strip())
    html_blocks = []
    for block in blocks:
        lines = [line.strip() for line in block.strip().splitlines() if line.strip()]
        if not lines:
            continue
        if all(line.startswith(("- ", "* ")) for line in lines):
            items = "".join(
                "<li>{}</li>".format(html.escape(line[2:].strip())) for line in lines
            )
            html_blocks.append("<ul>{}</ul>".format(items))
        else:
            escaped = "<br/>".join(html.escape(line) for line in lines)
            html_blocks.append("<p>{}</p>".format(escaped))
    return "".join(html_blocks)


def register(mcp: FastMCP, client: OdooClient) -> None:

    @mcp.tool()
    def odoo_project_post_message(
        task_id: int, body: str, as_note: bool = False
    ) -> dict[str, Any]:
        """Publica un mensaje en el chatter (mail.thread) de una tarea.

        Usa message_post, NO el campo description -- es el hilo de
        seguimiento/bitácora de la tarea, no su descripción.

        Args:
            task_id: ID de la tarea (project.task) donde publicar.
            body: texto PLANO. Los párrafos se separan con una línea en
                blanco; una línea que empieza con "- " (todas las líneas
                de ese párrafo) se renderiza como lista con viñetas. No
                hace falta (ni sirve) escribir HTML a mano: message_post
                llamado externamente escapa cualquier <, >, & que le
                mandes, así que las etiquetas terminan viéndose como
                texto literal en el chatter. Este tool arma el HTML por
                vos a partir del texto plano.
            as_note: True para registrarlo como "Nota" interna (no
                notifica a los seguidores) en vez de "Mensaje" (default
                False), igual que el botón "Registrar nota" del chatter.
        """
        html_body = _plain_text_to_html(body)

        kwargs: dict[str, Any] = {"body": " "}
        if as_note:
            kwargs["message_type"] = "comment"
            kwargs["subtype_xmlid"] = "mail.mt_note"
        message_id = client.execute_kw(
            "project.task", "message_post", [[task_id]], kwargs
        )
        msg_id = message_id[0] if isinstance(message_id, list) else message_id

        # Se escribe el HTML real directo sobre mail.message.body (campo
        # Html con sanitize=True) en vez de confiar en message_post, que
        # escapa el body cuando se llama externamente (ver
        # _plain_text_to_html). write() pasa por el sanitizador de
        # lxml/whitelist, que preserva las etiquetas permitidas como
        # markup real en vez de escaparlas a texto visible.
        client.write("mail.message", [msg_id], {"body": html_body})

        return {"task_id": task_id, "message_id": message_id}

    @mcp.tool()
    def odoo_project_read_messages(task_id: int, limit: int = 20) -> list[dict[str, Any]]:
        """Lee los últimos mensajes/notas del chatter (mail.message) de una tarea.

        Útil para retomar contexto antes de asumir que un resumen ya
        quedó registrado -- lee lo que de verdad hay en Odoo, no lo que
        se recuerda de la conversación.

        Args:
            task_id: ID de la tarea (project.task) cuyo chatter leer.
            limit: máximo de mensajes a devolver, más recientes primero
                (default 20).
        """
        return client.search_read(
            "mail.message",
            [("model", "=", "project.task"), ("res_id", "=", task_id)],
            ["id", "date", "author_id", "body", "message_type", "subtype_id"],
            limit=limit,
            order="date desc",
        )

    @mcp.tool()
    def odoo_message_delete(message_id: int) -> dict[str, Any]:
        """Elimina un mensaje del chatter (mail.message) por su ID.

        Útil para corregir un mensaje mal publicado (ej. tipo o
        formato incorrecto) volviendo a publicarlo después.

        Args:
            message_id: ID del mail.message a eliminar (lo devuelve
                odoo_project_post_message al crearlo).
        """
        ok = client.unlink("mail.message", [message_id])
        return {"message_id": message_id, "deleted": ok}
