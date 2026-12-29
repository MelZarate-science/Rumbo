"""
Suma empresas y puestos ficticios a una base que ya tiene datos, y los indexa.

Complementa a `seed_data.py`: cubre los roles con pocos puestos (datos, IA,
producto, frontend), porque con menos de 3 por rol el Auditor no distingue
"estándar del mercado" de "particular de esta empresa".

Se puede correr más de una vez: saltea lo que ya existe y completa lo que haya
quedado sin indexar. No toca empresas ni puestos ajenos a esta lista.

Uso (con las mismas variables de entorno que el backend):
    python -m scripts.seed_empresas_demo
"""

import secrets
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from backend.models.empresa import Empresa
from backend.models.puesto import Puesto
from backend.pipeline.matching_pipeline import ejecutar_pipeline_indexado
from backend.services.auth import hashear_password
from backend.services.firestore_client import crear, listar, obtener
from backend.services.gemini_client import GeminiError

EMPRESAS = {
    "andes-ia": ("Andes IA", "Startup de productos con LLM para atención al cliente. Equipo chico, remoto, mucha experimentación y foco en evaluar calidad."),
    "credisur": ("CrediSur", "Fintech de créditos para pymes. Decisiones basadas en datos, modelos auditables y cultura de documentación."),
    "clinia": ("Clinia Salud", "Healthtech que ordena historias clínicas y turnos. Cuidado extremo de la privacidad y trabajo con equipos médicos."),
    "mercado-verde": ("Mercado Verde", "Marketplace de alimentos con entregas propias. Ritmo rápido, equipos por objetivo y decisiones con experimentos."),
    "logitrack": ("LogiTrack", "Plataforma de logística y rastreo de flotas. Mucho dato en tiempo real y foco en operación."),
    "aulaviva": ("AulaViva", "Edtech con cursos en línea para Latinoamérica. Equipo distribuido, producto centrado en quien aprende."),
    "segurnet": ("SegurNet", "Insurtech en crecimiento. Combina negocio tradicional con equipos de datos y producto nuevos."),
    "pixelnorte": ("Pixel Norte", "Estudio de producto digital para clientes de la región. Diseño y desarrollo trabajan juntos desde el día uno."),
}

# Cada grupo se indexa en orden para que el clasificador reutilice el rol recién
# creado en vez de duplicarlo; los grupos no comparten rol y corren en paralelo.
GRUPOS = [
    [
        ("clinia", "Machine Learning Engineer", "Llevar modelos de aprendizaje automático a producción en salud. Stack: Python, scikit-learn, XGBoost, FastAPI, Docker, MLflow. Requisitos: feature engineering, validación cruzada, monitoreo de modelos, SQL y experiencia desplegando modelos."),
        ("logitrack", "Ingeniero/a de Machine Learning", "Modelos de predicción de demanda y tiempos de entrega. Python, pandas, scikit-learn, LightGBM, Airflow, Docker, AWS. Requisitos: series temporales, pipelines reproducibles, SQL, Git y despliegue de modelos."),
        ("andes-ia", "AI Engineer (LLM y RAG)", "Construir asistentes con modelos de lenguaje. Python, RAG, embeddings, pgvector, FastAPI, Docker, APIs de Gemini o Claude. Requisitos: evaluación de LLM, diseño de prompts, bases vectoriales y buenas prácticas de backend."),
        ("segurnet", "Ingeniero/a de IA Generativa", "Automatizar la lectura de pólizas y reclamos con LLM. Python, RAG, embeddings, bases vectoriales, LangChain, Docker. Requisitos: evaluación de respuestas, diseño de prompts, APIs REST y manejo de datos sensibles."),
        ("aulaviva", "LLM Engineer", "Tutor conversacional para estudiantes. Python, RAG, embeddings, PostgreSQL con pgvector, FastAPI. Requisitos: evaluación de LLM, diseño de prompts, observabilidad de costos y calidad, inglés técnico."),
    ],
    [
        ("credisur", "Data Scientist de Riesgo", "Modelos de scoring crediticio. Python, pandas, scikit-learn, XGBoost, SQL. Requisitos: regresión logística, estadística, validación de modelos, interpretabilidad y comunicación con áreas de negocio."),
        ("mercado-verde", "Data Scientist", "Recomendación de productos y experimentos de precios. Python, pandas, scikit-learn, SQL, pruebas A/B. Requisitos: estadística, sistemas de recomendación, segmentación con clustering y comunicación de resultados."),
        ("segurnet", "Científico/a de Datos", "Detección de fraude y predicción de siniestros. Python, scikit-learn, LightGBM, SQL, Power BI. Requisitos: estadística, econometría, clasificación con clases desbalanceadas y presentación a personas no técnicas."),
        ("mercado-verde", "Analista de Datos", "Tableros y análisis para operaciones y marketing. SQL, Power BI, Excel, Python con pandas. Requisitos: definición de KPI, visualización de datos, estadística básica y comunicación con el negocio."),
        ("aulaviva", "Data Analyst", "Entender cómo aprenden las personas en la plataforma. SQL, Looker o Power BI, Excel, Python. Requisitos: definición de KPI, análisis de cohortes, visualización de datos y pruebas A/B."),
        ("credisur", "Analista de Business Intelligence", "Reportes de cartera y cobranzas. SQL, Power BI, Excel, modelado de datos. Requisitos: definición de KPI, visualización de datos, automatización de reportes y trato con áreas de negocio."),
    ],
    [
        ("logitrack", "Data Engineer", "Pipelines de datos de flotas en tiempo real. Python, SQL, Airflow, Kafka, Snowflake, AWS S3. Requisitos: ETL, modelado de datos, calidad de datos, Docker y Git."),
        ("clinia", "Ingeniero/a de Datos", "Integrar fuentes clínicas en un repositorio único. Python, SQL, Airflow, dbt, PostgreSQL. Requisitos: ETL, modelado de datos, calidad de datos, privacidad y Docker."),
        ("credisur", "Analytics Engineer / Data Engineer", "Mantener el modelo de datos de la compañía. SQL, dbt, Snowflake, Airflow, Python. Requisitos: ETL, modelado de datos, pruebas de calidad, Git y documentación."),
    ],
    [
        ("pixelnorte", "Frontend Developer React", "Interfaces para clientes de varios rubros. React, TypeScript, CSS, Next.js, Git. Requisitos: diseño responsive, accesibilidad, consumo de APIs REST y pruebas automatizadas."),
        ("aulaviva", "Desarrollador/a Frontend", "Experiencia de estudiantes en web. React, TypeScript, Tailwind, Vite. Requisitos: accesibilidad, rendimiento web, consumo de APIs REST, pruebas con Jest y Git."),
        ("mercado-verde", "Product Manager", "Liderar la experiencia de compra. Requisitos: descubrimiento con usuarios, priorización de roadmap, definición de métricas, pruebas A/B, SQL básico y coordinación con diseño y tecnología."),
        ("clinia", "Product Manager de Plataforma", "Definir la evolución del producto para equipos médicos. Requisitos: descubrimiento con usuarios, priorización de roadmap, gestión de stakeholders, definición de métricas y metodologías ágiles."),
    ],
]


def _obtener_o_crear_empresa(clave: str) -> str:
    nombre, contexto = EMPRESAS[clave]
    email = f"talento@{clave}.example"
    existentes = listar("empresas", {"email_registro": email})
    if existentes:
        return existentes[0]["_document_id"]
    # Contraseña al azar que no se guarda: son cuentas de relleno, nadie entra.
    empresa = Empresa(
        nombre_empresa=nombre, contexto=contexto, email_registro=email,
        password_hash=hashear_password(secrets.token_urlsafe(32)), created_at=datetime.now(UTC),
    )
    return crear("empresas", empresa.model_dump(mode="python", exclude_none=True, exclude={"empresa_id"}))


def _indexado(puesto: dict) -> bool:
    rol = obtener("roles_normalizados", puesto["rol_normalizado_id"]) if puesto.get("rol_normalizado_id") else None
    return bool(rol) and puesto["_document_id"] in (rol.get("puestos_ids") or [])


def _cargar_puesto(empresa_id: str, titulo: str, descripcion: str) -> str:
    existentes = [p for p in listar("puestos", {"empresa_id": empresa_id}) if p.get("titulo") == titulo]
    if existentes:
        if _indexado(existentes[0]):
            return "ya estaba"
        puesto_id = existentes[0]["_document_id"]
    else:
        puesto = Puesto(empresa_id=empresa_id, titulo=titulo, descripcion=descripcion, created_at=datetime.now(UTC))
        puesto_id = crear("puestos", puesto.model_dump(mode="python", exclude_none=True, exclude={"puesto_id"}))

    for intento in range(3):
        try:
            ejecutar_pipeline_indexado(puesto_id)
            return "cargado"
        except GeminiError as exc:
            if intento == 2:
                return f"SIN INDEXAR ({str(exc)[:120]}); volvé a correr el script"
            time.sleep(15 * (intento + 1))  # límite de uso por minuto


def main() -> int:
    empresas = {clave: _obtener_o_crear_empresa(clave) for clave in EMPRESAS}

    def _grupo(puestos):
        resultados = []
        for clave, titulo, descripcion in puestos:
            estado = _cargar_puesto(empresas[clave], titulo, descripcion)
            print(f"{EMPRESAS[clave][0]} - {titulo}: {estado}", flush=True)
            resultados.append(estado)
        return resultados

    with ThreadPoolExecutor(len(GRUPOS)) as pool:
        estados = [e for grupo in pool.map(_grupo, GRUPOS) for e in grupo]
    pendientes = sum(e.startswith("SIN") for e in estados)
    print(f"{len(empresas)} empresas, {len(estados)} puestos, {pendientes} sin indexar")
    return 1 if pendientes else 0


if __name__ == "__main__":
    sys.exit(main())
