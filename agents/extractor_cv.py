"""
Agente 4 — Extractor de CV.

Lee el PDF del CV con Gemini (multimodal, así que también sirve para PDF
escaneados) y lo devuelve como `CvData` más un resumen de la experiencia.
El PDF no se guarda.
"""

from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from backend.models.perfil import CvData, ExperienciaItem, FormacionItem, ProyectoItem
from backend.services import gemini_client

_PROMPT = (Path(__file__).parent / "prompts" / "extractor_cv_prompt.txt").read_text(encoding="utf-8")


class ExperienciaExtraida(BaseModel):
    puesto: str
    empresa: str
    descripcion: str
    fecha_desde: str | None
    fecha_hasta: str | None
    vigente: bool


class FormacionExtraida(BaseModel):
    titulo: str
    institucion: str
    descripcion: str | None
    fecha_desde: str | None
    fecha_hasta: str | None
    vigente: bool


class ProyectoExtraido(BaseModel):
    nombre: str
    descripcion: str


class CvExtraido(BaseModel):
    es_cv: bool
    resumen: str
    habilidades: list[str]
    experiencia: list[ExperienciaExtraida]
    formacion: list[FormacionExtraida]
    proyectos: list[ProyectoExtraido]


class CvIlegibleError(ValueError):
    """El PDF no es un CV o no tiene contenido profesional aprovechable."""


def _fecha(valor: str | None) -> datetime | None:
    """Convierte AAAA-MM (o AAAA) a fecha. None si falta o no se entiende."""
    for formato in ("%Y-%m", "%Y-%m-%d", "%Y"):
        try:
            return datetime.strptime((valor or "").strip(), formato).replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


def _rango(item: ExperienciaExtraida | FormacionExtraida) -> dict:
    desde, hasta = _fecha(item.fecha_desde), _fecha(item.fecha_hasta)
    if item.vigente or (desde and hasta and hasta < desde):
        hasta = None  # un rango mal leído no puede tirar abajo la carga entera
    return {"fecha_desde": desde, "fecha_hasta": hasta}


def _sin_repetidas(habilidades: list[str]) -> list[str]:
    unicas = {}
    for habilidad in habilidades:
        limpia = habilidad.strip()
        if limpia:
            unicas.setdefault(limpia.lower(), limpia)
    return list(unicas.values())


def extraer_cv(pdf: bytes) -> tuple[str, CvData]:
    """
    Returns: (resumen de la experiencia, cv_data).

    Raises:
        CvIlegibleError: si el PDF no es un CV o no se pudo extraer nada útil.
        GeminiError: si falla la llamada al modelo.
    """
    cv = gemini_client.generar_json(
        system_instruction=_PROMPT,
        contents="Extraé el contenido del CV adjunto.",
        response_schema=CvExtraido,
        pdf=pdf,
    )
    habilidades = _sin_repetidas(cv.habilidades)
    if not cv.es_cv or not (habilidades or cv.experiencia or cv.formacion or cv.proyectos):
        raise CvIlegibleError("el PDF no tiene contenido de CV")

    return cv.resumen.strip(), CvData(
        habilidades=habilidades,
        experiencia=[
            ExperienciaItem(puesto=e.puesto, empresa=e.empresa, descripcion=e.descripcion, actual=e.vigente, **_rango(e))
            for e in cv.experiencia
        ],
        formacion=[
            FormacionItem(titulo=f.titulo, institucion=f.institucion, descripcion=f.descripcion, en_curso=f.vigente, **_rango(f))
            for f in cv.formacion
        ],
        proyectos=[ProyectoItem(nombre=p.nombre, descripcion=p.descripcion) for p in cv.proyectos],
    )
