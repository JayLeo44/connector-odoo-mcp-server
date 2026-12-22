"""Tools MCP para Helpdesk (helpdesk.ticket) -- tickets de soporte.

Requiere el modulo Helpdesk de Odoo (Enterprise). Probado contra Odoo 19,
donde helpdesk.ticket.type no existe: la categoria del ticket se maneja
con etiquetas (helpdesk.tag).

Prioridad (campo selection "priority" de helpdesk.ticket):
    "0" Baja, "1" Media, "2" Alta, "3" Urgente.
"""

from __future__ import annotations

import base64
import html
import re
import mimetypes
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from ..odoo_client import OdooClient
from .mail import _plain_text_to_html

# Carpeta de adjuntos permitida: <raiz del servidor>/adjuntos. La tool de
# adjuntar solo lee archivos de aqui, para que no pueda subir a Odoo
# cualquier archivo del equipo.
ATTACH_DIR = Path(__file__).resolve().parents[3] / "adjuntos"

TICKET_FIELDS = [
    "id", "ticket_ref", "name", "team_id", "partner_id", "partner_name",
    "partner_email", "user_id", "stage_id", "priority", "tag_ids", "create_date",
]


ANALYSIS_FIELD = "x_studio_anlisis_funcional"  # campo Studio "Analisis funcional"
PARENT_FIELD = "x_studio_ticket_principal"  # campo Studio "Ticket principal"
MEDIO_FIELD = "x_studio_medio"  # campo Studio "Medio" (many2one)
PRIORITIES = {"0", "1", "2", "3"}


def _analysis_to_html(text: str) -> str:
    """Texto plano a HTML simple: "## " titulo, "- " vinetas, "1. " numerada."""
    out: list[str] = []
    list_tag: str | None = None

    def close_list() -> None:
        nonlocal list_tag
        if list_tag:
            out.append(f"</{list_tag}>")
            list_tag = None

    for raw in text.strip().splitlines():
        line = raw.strip()
        if not line:
            close_list()
            continue
        if line.startswith("## "):
            close_list()
            out.append(f"<h4>{html.escape(line[3:])}</h4>")
            continue
        m_ul = re.match(r"^[-*] (.*)", line)
        m_ol = re.match(r"^\d+\. (.*)", line)
        if m_ul or m_ol:
            tag = "ul" if m_ul else "ol"
            if list_tag != tag:
                close_list()
                out.append(f"<{tag}>")
                list_tag = tag
            out.append(f"<li>{html.escape((m_ul or m_ol).group(1))}</li>")
            continue
        close_list()
        out.append(f"<p>{html.escape(line)}</p>")
    close_list()
    return "".join(out)


def register(mcp: FastMCP, client: OdooClient) -> None:

    @mcp.tool()
    def odoo_helpdesk_list_teams(limit: int = 20) -> list[dict[str, Any]]:
        """Lista los equipos de Helpdesk (helpdesk.team)."""
        return client.search_read("helpdesk.team", [], ["id", "name"], limit=limit)

    @mcp.tool()
    def odoo_helpdesk_list_tags(name: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        """Lista las etiquetas de Helpdesk (helpdesk.tag), ej. Incidencia, Consulta.

        Args:
            name: filtra por nombre (busqueda parcial).
            limit: maximo de registros.
        """
        domain: list = [("name", "ilike", name)] if name else []
        return client.search_read("helpdesk.tag", domain, ["id", "name"], limit=limit)

    @mcp.tool()
    def odoo_helpdesk_list_tickets(
        partner_id: int | None = None,
        team_id: int | None = None,
        text: str | None = None,
        only_open: bool = True,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Busca tickets de Helpdesk (helpdesk.ticket), mas recientes primero.

        Args:
            partner_id: ID del cliente (res.partner).
            team_id: ID del equipo de Helpdesk.
            text: busqueda parcial en el asunto.
            only_open: True (default) excluye tickets en etapas plegadas
                (cerrados/cancelados).
            limit: maximo de registros.
        """
        domain: list = []
        if partner_id:
            domain.append(("partner_id", "=", partner_id))
        if team_id:
            domain.append(("team_id", "=", team_id))
        if text:
            domain.append(("name", "ilike", text))
        if only_open:
            domain.append(("stage_id.fold", "=", False))
        return client.search_read(
            "helpdesk.ticket", domain, TICKET_FIELDS, limit=limit, order="create_date desc"
        )

    @mcp.tool()
    def odoo_helpdesk_read_ticket(ticket_id: int) -> dict[str, Any]:
        """Lee un ticket de Helpdesk por su ID exacto (incluye la descripcion)."""
        rows = client.read("helpdesk.ticket", [ticket_id], TICKET_FIELDS + ["description"])
        if not rows:
            raise ValueError(f"No se encontro el ticket {ticket_id}.")
        return rows[0]

    @mcp.tool()
    def odoo_helpdesk_create_ticket(
        name: str,
        team_id: int,
        description: str | None = None,
        partner_id: int | None = None,
        partner_name: str | None = None,
        partner_email: str | None = None,
        priority: str = "1",
        tag_ids: list[int] | None = None,
        user_id: int | None = None,
    ) -> dict[str, Any]:
        """Crea un ticket de Helpdesk (helpdesk.ticket).

        Args:
            name: asunto del ticket (requerido).
            team_id: ID del equipo de Helpdesk (requerido).
            description: detalle del caso en texto PLANO (parrafos separados
                por linea en blanco; lineas con "- " se vuelven lista).
            partner_id: ID del cliente (res.partner), si existe en Odoo.
            partner_name: nombre del cliente si no existe en Odoo.
            partner_email: correo del cliente si no existe en Odoo.
            priority: "0" Baja, "1" Media (default), "2" Alta, "3" Urgente.
            tag_ids: IDs de etiquetas (helpdesk.tag), ej. la categoria.
            user_id: ID del usuario (res.users) asignado. Si se omite,
                Odoo aplica la asignacion automatica del equipo.
        """
        if priority not in ("0", "1", "2", "3"):
            raise ValueError('priority debe ser "0", "1", "2" o "3".')
        values: dict[str, Any] = {"name": name, "team_id": team_id, "priority": priority}
        if description:
            values["description"] = _plain_text_to_html(description)
        if partner_id:
            values["partner_id"] = partner_id
        if partner_name:
            values["partner_name"] = partner_name
        if partner_email:
            values["partner_email"] = partner_email
        if tag_ids:
            values["tag_ids"] = [(6, 0, tag_ids)]
        if user_id:
            values["user_id"] = user_id
        new_id = client.create("helpdesk.ticket", values)
        ref = client.read("helpdesk.ticket", [new_id], ["ticket_ref"])
        return {
            "id": new_id,
            "ticket_ref": ref[0]["ticket_ref"] if ref else None,
            "status": "created",
        }

    @mcp.tool()
    def odoo_helpdesk_post_message(
        ticket_id: int, body: str, as_note: bool = True
    ) -> dict[str, Any]:
        """Publica en el chatter de un ticket. Por defecto como nota interna.

        Args:
            ticket_id: ID del helpdesk.ticket.
            body: texto PLANO (mismo formato que odoo_project_post_message).
            as_note: True (default) = nota interna, no notifica al cliente.
                False = mensaje que SI se envia a los seguidores (cliente).
        """
        if not as_note:
            # Equivale al boton "Enviar mensaje": comment + mail.mt_comment,
            # que notifica por correo a los seguidores (cliente). El body
            # debe ir completo en el message_post (body_is_html, Odoo 17+),
            # porque el correo se envia en ese momento: escribir el body
            # despues dejaria el correo vacio.
            message_id = client.execute_kw(
                "helpdesk.ticket",
                "message_post",
                [[ticket_id]],
                {
                    "body": _plain_text_to_html(body),
                    "body_is_html": True,
                    "message_type": "comment",
                    "subtype_xmlid": "mail.mt_comment",
                },
            )
            msg_id = message_id[0] if isinstance(message_id, list) else message_id
            return {"ticket_id": ticket_id, "message_id": msg_id, "sent_to_followers": True}

        kwargs: dict[str, Any] = {
            "body": " ",
            "message_type": "comment",
            "subtype_xmlid": "mail.mt_note",
        }
        message_id = client.execute_kw("helpdesk.ticket", "message_post", [[ticket_id]], kwargs)
        msg_id = message_id[0] if isinstance(message_id, list) else message_id
        # Igual que en mail.py: message_post escapa el body via XML-RPC,
        # asi que se escribe el HTML real directo sobre mail.message.
        client.write("mail.message", [msg_id], {"body": _plain_text_to_html(body)})
        return {"ticket_id": ticket_id, "message_id": msg_id}

    @mcp.tool()
    def odoo_helpdesk_attach_file(
        ticket_id: int, file_name: str, note: str | None = None
    ) -> dict[str, Any]:
        """Adjunta un archivo al ticket y lo publica en su chatter como nota interna.

        Solo acepta archivos que esten en la carpeta "adjuntos" de la raiz
        del servidor MCP (ATTACH_DIR). Copia ahi el archivo antes de llamar.

        Args:
            ticket_id: ID del helpdesk.ticket.
            file_name: nombre del archivo dentro de la carpeta adjuntos
                (sin rutas), ej. "video_cliente.mp4".
            note: texto plano opcional para la nota que acompana al adjunto.
        """
        base = ATTACH_DIR.resolve()
        path = (base / file_name).resolve()
        if path.parent != base or not path.is_file():
            raise ValueError(
                f"El archivo debe estar directamente en {base} (recibido: {file_name})."
            )
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        mimetype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        attachment_id = client.create(
            "ir.attachment",
            {
                "name": path.name,
                "datas": data,
                "mimetype": mimetype,
                "res_model": "helpdesk.ticket",
                "res_id": ticket_id,
            },
        )
        message_id = client.execute_kw(
            "helpdesk.ticket",
            "message_post",
            [[ticket_id]],
            {
                "body": note or f"Adjunto: {path.name}",
                "message_type": "comment",
                "subtype_xmlid": "mail.mt_note",
                "attachment_ids": [attachment_id],
            },
        )
        msg_id = message_id[0] if isinstance(message_id, list) else message_id
        return {
            "ticket_id": ticket_id,
            "attachment_id": attachment_id,
            "message_id": msg_id,
            "bytes": path.stat().st_size,
        }

    @mcp.tool()
    def odoo_helpdesk_set_functional_analysis(
        ticket_id: int, text: str, overwrite: bool = False
    ) -> dict[str, Any]:
        """Escribe el campo "Analisis funcional" (x_studio_anlisis_funcional) de un ticket.

        Unico campo que esta tool modifica. Si el campo ya tiene contenido,
        se rechaza salvo overwrite=True.

        Args:
            ticket_id: ID del helpdesk.ticket.
            text: texto PLANO. "## " = titulo, "- " = vineta, "1. " = lista
                numerada, linea en blanco = separador de parrafo.
            overwrite: True para reemplazar un contenido existente.
        """
        rows = client.read("helpdesk.ticket", [ticket_id], [ANALYSIS_FIELD])
        if not rows:
            raise ValueError(f"No se encontro el ticket {ticket_id}.")
        if rows[0].get(ANALYSIS_FIELD) and not overwrite:
            raise ValueError(
                "El Analisis funcional ya tiene contenido; usa overwrite=True para reemplazarlo."
            )
        ok = client.write("helpdesk.ticket", [ticket_id], {ANALYSIS_FIELD: _analysis_to_html(text)})
        return {"ticket_id": ticket_id, "updated": ok}

    @mcp.tool()
    def odoo_helpdesk_list_stages(team_id: int) -> list[dict[str, Any]]:
        """Lista las etapas (helpdesk.stage) de un equipo, en orden."""
        return client.search_read(
            "helpdesk.stage", [("team_ids", "in", [team_id])],
            ["id", "name", "sequence", "fold"], order="sequence",
        )

    @mcp.tool()
    def odoo_helpdesk_update_ticket(
        ticket_id: int,
        stage_id: int | None = None,
        add_tag_ids: list[int] | None = None,
        parent_ticket_id: int | None = None,
        user_id: int | None = None,
        priority: str | None = None,
        partner_id: int | None = None,
        medio_id: int | None = None,
    ) -> dict[str, Any]:
        """Actualiza etapa, etiquetas (agrega, no quita), ticket principal,
        asignado, prioridad, cliente y medio.

        Args:
            ticket_id: ID del helpdesk.ticket a modificar.
            stage_id: ID de la etapa destino (ver odoo_helpdesk_list_stages).
            add_tag_ids: IDs de etiquetas a AGREGAR; las existentes se conservan.
            parent_ticket_id: ID del ticket principal (campo Studio
                x_studio_ticket_principal) para marcarlo como subticket.
            user_id: ID del usuario (res.users) a asignar ("Asignado a").
            priority: "0" Baja, "1" Media, "2" Alta, "3" Urgente.
            partner_id: ID del cliente (res.partner) a asociar.
            medio_id: ID del "Medio" (campo Studio x_studio_medio) por el
                que llego el ticket. Valores vistos: 3 Direct, 11 Whatsapp,
                12 Correo, 13 Presencial, 16 Portal.
        """
        values: dict[str, Any] = {}
        if stage_id:
            values["stage_id"] = stage_id
        if user_id:
            values["user_id"] = user_id
        if priority is not None:
            priority = str(priority).strip()
            if priority not in PRIORITIES:
                raise ValueError(
                    f"Prioridad invalida {priority!r}: use una de {sorted(PRIORITIES)}."
                )
            values["priority"] = priority
        if partner_id:
            values["partner_id"] = partner_id
        if medio_id:
            values[MEDIO_FIELD] = medio_id
        if add_tag_ids:
            values["tag_ids"] = [(4, tag_id) for tag_id in add_tag_ids]
        if parent_ticket_id:
            if parent_ticket_id == ticket_id:
                raise ValueError("Un ticket no puede ser su propio ticket principal.")
            values[PARENT_FIELD] = parent_ticket_id
        if not values:
            raise ValueError("No se indico ningun cambio.")
        ok = client.write("helpdesk.ticket", [ticket_id], values)
        return {"ticket_id": ticket_id, "updated": ok, "fields": sorted(values)}
