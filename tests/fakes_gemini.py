"""
Fake determinista de Gemini para tests — sin red ni credenciales.

Reimplementa, a propósito, una heurística de solapamiento de texto como
sustituto del razonamiento real del modelo. No es "inteligente" — es un doble
de prueba que permite verificar que el código arma el payload correcto, llama
al modelo, y usa la respuesta como se espera, sin depender de si Gemini está
disponible. La calidad semántica real solo se puede validar contra la API
de verdad (ver README, sección de credenciales).
"""

import hashlib
import json
import re
import unicodedata

_DIM_EMBEDDING = 64


def _normalizar(texto: str) -> str:
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFKD", (texto or "").lower())
        if not unicodedata.combining(c)
    )
    return re.sub(r"[^a-z0-9]+", " ", sin_tildes).strip()


def _tokens(texto: str) -> set[str]:
    return {t for t in _normalizar(texto).split() if len(t) > 2}


def fake_generar_json(*, system_instruction, contents, response_schema, model=None, temperature=0.0, pdf=None):
    nombre_schema = response_schema.__name__
    if nombre_schema == "CvExtraido":
        return _fake_cv(pdf, response_schema)
    payload = json.loads(contents)

    if nombre_schema == "ClasificacionRol":
        return _fake_clasificacion(payload, response_schema)
    if nombre_schema == "ExtraccionPura":
        return _fake_extraccion_pura(payload, response_schema)
    if nombre_schema == "ReconciliacionRequisitos":
        return _fake_reconciliacion(payload, response_schema)
    if nombre_schema == "AuditoriaFit":
        return _fake_auditoria(payload, response_schema)
    raise NotImplementedError(f"FakeGemini no soporta el esquema {nombre_schema}")


def _fake_cv(pdf, schema):
    """El "PDF" de test es el encabezado más una habilidad por línea."""
    habilidades = pdf.decode().splitlines()[1:]
    return schema(
        es_cv=bool(habilidades), resumen="Resumen de prueba.", habilidades=habilidades,
        experiencia=[{
            "puesto": "Dev", "empresa": "X", "descripcion": "Backend",
            "fecha_desde": None, "fecha_hasta": "2022-05", "vigente": False,
        }] if habilidades else [],
        formacion=[], proyectos=[],
    )


def _fake_clasificacion(payload, schema):
    puesto = payload["puesto"]
    puesto_tokens = _tokens(f"{puesto['titulo']} {puesto['descripcion']}")

    mejor, mejor_score = None, 0
    for rol in payload["catalogo_roles"]:
        rol_tokens = _tokens(f"{rol['nombre_normalizado']} {rol['descripcion_consolidada']}")
        solapamiento = len(puesto_tokens & rol_tokens)
        if solapamiento > mejor_score:
            mejor_score, mejor = solapamiento, rol

    if mejor and mejor_score > 0:
        return schema(
            es_rol_nuevo=False,
            rol_existente_id=mejor["id"],
            nombre_normalizado=mejor["nombre_normalizado"],
            descripcion_consolidada=mejor["descripcion_consolidada"],
        )
    return schema(
        es_rol_nuevo=True,
        rol_existente_id=None,
        nombre_normalizado=puesto["titulo"],
        descripcion_consolidada=puesto["descripcion"],
    )


def _fake_extraccion_pura(payload, schema):
    """
    Paso 1 (extracción, sin catálogo): cada token "relevante" del puesto es
    un candidato. La reconciliación contra el catálogo pasa en el paso 2
    (`_fake_reconciliacion`) o, antes de eso, en el piso 0/1 determinístico
    del propio `extractor_requisitos.py` -- acá no hay nada que reconciliar.
    """
    puesto = payload["puesto"]
    tokens_puesto = _tokens(f"{puesto['titulo']} {puesto['descripcion']}")

    from agents.extractor_requisitos import RequisitoExtraido

    detectados = [
        RequisitoExtraido(nombre=tok.capitalize(), tipo="herramienta")
        for tok in sorted(tokens_puesto)
    ]
    return schema(requisitos=detectados)


def _fake_reconciliacion(payload, schema):
    """
    Paso 2 (reconciliación batcheada): para cada candidato ambiguo, mira si
    su nombre solapa (en cualquier dirección) con alguna entrada de su lista
    corta preseleccionada por embedding -- mismo criterio de solapamiento de
    tokens que el resto de los fakes, no juicio semántico real.
    """
    from agents.extractor_requisitos import ReconciliacionRequisito

    resultados = []
    for item in payload["candidatos"]:
        tokens_candidato = _tokens(item["nombre_candidato"])
        mejor_id = None
        for entrada in item["candidatos_catalogo"]:
            tokens_entrada = _tokens(entrada["nombre"])
            if not tokens_candidato or not tokens_entrada:
                continue
            if tokens_entrada.issubset(tokens_candidato) or tokens_candidato.issubset(tokens_entrada):
                mejor_id = entrada["id"]
                break
        resultados.append(ReconciliacionRequisito(
            nombre_candidato=item["nombre_candidato"], requisito_existente_id=mejor_id,
        ))
    return schema(resultados=resultados)


def _fake_auditoria(payload, schema):
    from agents.auditor_fit import EvaluacionRequisito

    tokens_cv = _tokens(payload.get("cv_texto", ""))
    requisitos = payload["requisitos"]

    evaluaciones = []
    cumplidos = 0
    for req in requisitos:
        tokens_req = _tokens(req["nombre"])
        cumplido = bool(tokens_req) and tokens_req.issubset(tokens_cv)
        if cumplido:
            cumplidos += 1
        evaluaciones.append(EvaluacionRequisito(
            requisito_id=req["id"],
            cumplido=cumplido,
            sugerencia=None if cumplido else f"Sumar '{req['nombre']}' a tu perfil o experiencia.",
        ))

    total = len(requisitos)
    score = round(100 * cumplidos / total) if total else 0
    if total == 0:
        justificacion = "El puesto no tiene requisitos extraídos; no se puede auditar."
    elif score >= 75:
        justificacion = f"Fuerte coincidencia: {cumplidos}/{total} requisitos cubiertos."
    elif score >= 50:
        justificacion = f"Coincidencia parcial: {cumplidos}/{total} requisitos cubiertos."
    else:
        justificacion = f"Baja coincidencia: solo {cumplidos}/{total} requisitos cubiertos."

    return schema(score=score, justificacion=justificacion, evaluaciones=evaluaciones)


def fake_generar_embedding_vector(texto: str, *, model: str | None = None) -> list[float]:
    """
    Vector determinista por hashing de tokens (bag-of-words), NO un embedding
    semántico real. Alcanza para que `find_nearest()` en el fake de Firestore
    ordene por solapamiento de vocabulario en los tests.
    """
    if not texto or not texto.strip():
        return []

    vector = [0.0] * _DIM_EMBEDDING
    for tok in _tokens(texto):
        idx = int(hashlib.sha256(tok.encode("utf-8")).hexdigest(), 16) % _DIM_EMBEDDING
        vector[idx] += 1.0

    norma = sum(v * v for v in vector) ** 0.5
    if norma == 0:
        return vector
    return [v / norma for v in vector]
