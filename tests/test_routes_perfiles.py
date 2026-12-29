"""
Tests de endpoints de perfiles.
"""

import pytest

from tests.conftest import auth_headers


def test_crear_perfil_ok(client, sample_perfil):
    r = client.post("/perfiles", json=sample_perfil)
    assert r.status_code == 201
    data = r.json()
    assert "perfil_id" in data
    assert data["nombre"] == "Test"
    assert data["email"] == "test@example.com"


def test_crear_perfil_email_invalido(client, sample_perfil):
    sample_perfil["email"] = "no-es-email"
    r = client.post("/perfiles", json=sample_perfil)
    assert r.status_code == 422
    assert r.json()["codigo"] == "ERROR_VALIDACION"


def test_crear_perfil_email_duplicado_falla(client, sample_perfil):
    r = client.post("/perfiles", json=sample_perfil)
    assert r.status_code == 201
    r = client.post("/perfiles", json={**sample_perfil, "nombre": "Otro"})
    assert r.status_code == 409
    assert r.json()["codigo"] == "EMAIL_YA_REGISTRADO"


def test_crear_perfil_telefono_invalido(client, sample_perfil):
    sample_perfil["telefono"] = "abc"
    r = client.post("/perfiles", json=sample_perfil)
    assert r.status_code == 422
    assert r.json()["codigo"] == "ERROR_VALIDACION"


def test_obtener_perfil_ok(client, sample_perfil):
    r = client.post("/perfiles", json=sample_perfil)
    pid = r.json()["perfil_id"]
    r = client.get(f"/perfiles/{pid}")
    assert r.status_code == 200
    assert r.json()["perfil_id"] == pid


def test_obtener_perfil_no_existe(client):
    r = client.get("/perfiles/no-existe")
    assert r.status_code == 404
    assert r.json()["codigo"] == "PERFIL_NO_ENCONTRADO"


def test_actualizar_perfil_ok(client, sample_perfil):
    r = client.post("/perfiles", json=sample_perfil)
    pid = r.json()["perfil_id"]
    token = r.json()["token"]
    r = client.put(f"/perfiles/{pid}", json={"nombre": "Nuevo", "apellido": "Nombre"}, headers=auth_headers(token))
    assert r.status_code == 200
    assert r.json()["nombre"] == "Nuevo"
    assert r.json()["apellido"] == "Nombre"
    # email no cambia
    assert r.json()["email"] == "test@example.com"


def test_actualizar_cv_texto_original(client, sample_perfil):
    r = client.post("/perfiles", json=sample_perfil)
    pid, token = r.json()["perfil_id"], r.json()["token"]
    r = client.put(f"/perfiles/{pid}", json={"cv_texto_original": "Backend Python"}, headers=auth_headers(token))
    assert r.status_code == 200
    assert r.json()["cv_texto_original"] == "Backend Python"


def test_actualizar_perfil_sin_token_falla(client, sample_perfil):
    r = client.post("/perfiles", json=sample_perfil)
    pid = r.json()["perfil_id"]
    r = client.put(f"/perfiles/{pid}", json={"nombre": "Nuevo"})
    assert r.status_code == 401


def test_actualizar_cv_dispara_matching(client, sample_perfil):
    r = client.post("/perfiles", json=sample_perfil)
    pid = r.json()["perfil_id"]
    token = r.json()["token"]

    cv = {
        "experiencia": [],
        "formacion": [],
        "habilidades": ["Python", "FastAPI", "Docker"],
        "proyectos": [],
    }
    r = client.put(f"/perfiles/{pid}/cv", json=cv, headers=auth_headers(token))
    assert r.status_code == 200
    data = r.json()
    assert "perfil" in data
    assert "matches_creados" in data
    assert isinstance(data["matches_creados"], list)
    assert data["perfil"]["cv_data"]["habilidades"] == cv["habilidades"]


def test_listar_matches_perfil_oculta_empresa_pendiente(client, sample_perfil, sample_empresa, sample_puesto):
    # Crear perfil
    r = client.post("/perfiles", json=sample_perfil)
    pid = r.json()["perfil_id"]
    token_perfil = r.json()["token"]

    # Crear empresa y puesto (indexado automático)
    r = client.post("/empresas", json=sample_empresa)
    eid = r.json()["empresa_id"]
    token_empresa = r.json()["token"]
    r = client.post(f"/empresas/{eid}/puestos", json=sample_puesto, headers=auth_headers(token_empresa))
    assert r.status_code == 201

    # Actualizar CV -> matching
    cv = {
        "experiencia": [],
        "formacion": [],
        "habilidades": ["Python", "FastAPI", "PostgreSQL"],
        "proyectos": [],
    }
    r = client.put(f"/perfiles/{pid}/cv", json=cv, headers=auth_headers(token_perfil))
    assert r.status_code == 200
    matches = r.json()["matches_creados"]
    assert len(matches) > 0

    # Listar matches del perfil
    r = client.get(f"/perfiles/{pid}/matches")
    assert r.status_code == 200
    data = r.json()
    assert len(data) > 0
    # Estado pendiente -> no debe haber empresa_nombre
    for m in data:
        assert m["estado"] == "pendiente"
        assert m["empresa_nombre"] is None


def test_cv_fecha_rango_invalido(client, sample_perfil):
    sample_perfil["cv_data"] = {
        "experiencia": [{
            "puesto": "Dev",
            "empresa": "X",
            "descripcion": "x",
            "fecha_desde": "2023-01-01T00:00:00+00:00",
            "fecha_hasta": "2022-01-01T00:00:00+00:00",  # antes que desde
            "actual": False,
        }],
        "formacion": [],
        "habilidades": [],
        "proyectos": [],
    }
    r = client.post("/perfiles", json=sample_perfil)
    assert r.status_code == 422
    assert r.json()["codigo"] == "ERROR_VALIDACION"


def _subir_pdf(client, pid, token, contenido):
    headers = {**auth_headers(token), "Content-Type": "application/pdf"}
    return client.post(f"/perfiles/{pid}/cv/pdf", content=contenido, headers=headers)


def test_cargar_cv_pdf_extrae_y_recalcula_matches(client, sample_perfil, sample_empresa, sample_puesto):
    r = client.post("/empresas", json=sample_empresa)
    client.post(f"/empresas/{r.json()['empresa_id']}/puestos", json=sample_puesto, headers=auth_headers(r.json()["token"]))
    r = client.post("/perfiles", json=sample_perfil)
    pid, token = r.json()["perfil_id"], r.json()["token"]

    r = _subir_pdf(client, pid, token, b"%PDF-1.7\nPython\npython\nFastAPI")
    assert r.status_code == 200
    assert r.json()["matching_ok"] is True
    assert r.json()["cv_data"]["habilidades"] == ["Python", "FastAPI"]
    antes = client.get(f"/perfiles/{pid}/matches").json()
    assert len(antes) == 1

    _subir_pdf(client, pid, token, b"%PDF-1.7\nPython\nFastAPI\nPostgreSQL\nDocker")
    despues = client.get(f"/perfiles/{pid}/matches").json()
    assert [m["match_id"] for m in despues] == [m["match_id"] for m in antes]
    assert despues[0]["score"] > antes[0]["score"]
    perfil = client.get(f"/perfiles/{pid}").json()
    assert perfil["cv_texto_original"] == "Resumen de prueba."


def test_cargar_cv_pdf_no_toca_matches_avanzados(client, fake_db, sample_perfil, sample_empresa, sample_puesto):
    from backend.services.firestore_client import actualizar

    r = client.post("/empresas", json=sample_empresa)
    client.post(f"/empresas/{r.json()['empresa_id']}/puestos", json=sample_puesto, headers=auth_headers(r.json()["token"]))
    r = client.post("/perfiles", json=sample_perfil)
    pid, token = r.json()["perfil_id"], r.json()["token"]
    _subir_pdf(client, pid, token, b"%PDF-1.7\nPython")
    antes = client.get(f"/perfiles/{pid}/matches").json()[0]
    actualizar("matches", antes["match_id"], {"estado": "notificado"})

    _subir_pdf(client, pid, token, b"%PDF-1.7\nPython\nFastAPI\nPostgreSQL\nDocker")
    despues = client.get(f"/perfiles/{pid}/matches").json()
    assert len(despues) == 1
    assert despues[0]["score"] == antes["score"]


def test_cargar_cv_pdf_rechaza_archivos_invalidos(client, sample_perfil):
    r = client.post("/perfiles", json=sample_perfil)
    pid, token = r.json()["perfil_id"], r.json()["token"]
    assert _subir_pdf(client, pid, token, b"hola").json()["codigo"] == "PDF_INVALIDO"
    assert _subir_pdf(client, pid, token, b"%PDF-1.7").json()["codigo"] == "CV_ILEGIBLE"
    r = client.post(f"/perfiles/{pid}/cv/pdf", content=b"%PDF-1.7\nPython", headers={"Content-Type": "application/pdf"})
    assert r.status_code == 401
    # Un PDF fallido no pisa el CV que ya estaba
    assert client.get(f"/perfiles/{pid}").json()["cv_data"]["habilidades"] == ["Python", "FastAPI"]
