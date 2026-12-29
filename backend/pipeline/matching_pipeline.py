"""
Pipeline de matching — secuencia fija, sin coordinador con modelo.

Este NO es un agente: es orquestación en código plano. La secuencia está
definida de antemano y ningún modelo decide el enrutamiento. Esa es una
decisión de arquitectura deliberada (patrón secuencial, no coordinador):
el flujo es determinístico, así que un coordinador con modelo agregaría
llamadas, costo y latencia sin aportar flexibilidad.

Backlog: tareas 2.7 a 2.11
"""

import logging
from concurrent.futures import ThreadPoolExecutor

from agents.auditor_fit import calcular_score_y_roadmap
from agents.clasificador_roles import clasificar_puesto
from agents.extractor_requisitos import extraer_requisitos
from backend.services.embeddings import generar_embedding_perfil
from backend.services.firestore_client import actualizar, crear, listar, obtener
from backend.services.retrieval import buscar_puestos_de_roles, buscar_roles_afines

log = logging.getLogger(__name__)

_AUDITORIAS_EN_PARALELO = 10


def ejecutar_pipeline_matching(perfil_id: str) -> list[str]:
    """
    Corre el matching completo para un perfil recién registrado (o con CV actualizado).

    Disparado de forma síncrona desde la ruta PUT /perfiles/{id}/cv.
    (Pub/Sub está diferido — backlog 2.11, prioridad 🟡).

    Los matches que siguen en `pendiente` se recalculan con el CV actual; los que
    ya avanzaron (notificado, confirmado, rechazado) no se tocan.

    Returns:
        Lista de `match_id` creados (nuevos; no duplica perfil_id + puesto_id).
    """
    generar_embedding_perfil(perfil_id)                 # se regenera en cada corrida (cv_data pudo cambiar)
    roles_ids = buscar_roles_afines(perfil_id)          # Nivel 1 — find_nearest()
    puestos_ids = buscar_puestos_de_roles(roles_ids)    # Nivel 2 — filtro simple

    existentes = {m["puesto_id"]: m for m in listar("matches", {"perfil_id": perfil_id}) if m.get("puesto_id")}
    pendientes = [pid for pid, m in existentes.items() if m.get("estado") == "pendiente"]
    nuevos = [pid for pid in puestos_ids if pid not in existentes]
    a_auditar = nuevos + pendientes
    if not a_auditar:
        return []

    # Una llamada a Gemini por puesto: en paralelo, porque la persona espera.
    matches_creados = []
    errores = []
    with ThreadPoolExecutor(max_workers=_AUDITORIAS_EN_PARALELO) as pool:
        futuros = {pid: pool.submit(calcular_score_y_roadmap, perfil_id, pid) for pid in a_auditar}

    for puesto_id, futuro in futuros.items():
        try:
            resultado = futuro.result()
        except Exception as exc:  # noqa: BLE001 — un puesto fallido no frena al resto
            log.exception("falló la auditoría perfil=%s puesto=%s", perfil_id, puesto_id)
            errores.append(exc)
            continue

        datos = {campo: resultado[campo] for campo in ("score", "roadmap", "justificacion")}
        if puesto_id in existentes:
            actualizar("matches", existentes[puesto_id]["_document_id"], datos)
            continue

        # Resolver empresa_id desde el puesto para el modelo Match
        puesto = obtener("puestos", puesto_id)
        matches_creados.append(crear("matches", {
            "perfil_id": perfil_id,
            "empresa_id": puesto.get("empresa_id") if puesto else None,
            "puesto_id": puesto_id,
            **datos,
            "estado": "pendiente",
        }))

    if len(errores) == len(a_auditar):
        raise errores[0]
    return matches_creados


def ejecutar_pipeline_indexado(puesto_id: str) -> None:
    """
    Corre al cargarse un puesto nuevo o al actualizarlo: lo clasifica en un rol
    y extrae sus requisitos, actualizando las frecuencias del rol de forma idempotente.

    Backlog: tareas 2.3, 2.5, 2.6
    """
    from backend.services.firestore_client import obtener
    puesto = obtener("puestos", puesto_id)
    if puesto is None:
        raise ValueError(f"puesto {puesto_id} no encontrado")

    # Requisitos previos para decremento en frecuencias (reindexado)
    requisitos_viejos = puesto.get("requisitos_extraidos") or []

    rol_id = clasificar_puesto(puesto_id)
    req_ids, _nuevos = extraer_requisitos(puesto_id)

    # Actualizar frecuencias del rol de forma idempotente
    if rol_id:
        from backend.services.normalizacion import actualizar_frecuencias
        actualizar_frecuencias(rol_id, puesto_id, req_ids, requisitos_viejos)
