import pytest
from google.genai import errors

from backend.services import gemini_client


def _falla_y_responde(codigo, clase, fallas):
    intentos = []

    def fn():
        intentos.append(1)
        if len(intentos) <= fallas:
            raise clase(codigo, {"error": {"code": codigo, "message": "x", "status": "X"}})
        return "ok"

    return fn, intentos


@pytest.mark.parametrize(("codigo", "clase", "espera"), [(429, errors.ClientError, 20), (503, errors.ServerError, 3)])
def test_reintenta_errores_transitorios(monkeypatch, codigo, clase, espera):
    esperas = []
    monkeypatch.setattr(gemini_client.time, "sleep", esperas.append)
    fn, _ = _falla_y_responde(codigo, clase, fallas=1)
    assert gemini_client._con_reintentos(fn, etiqueta="t") == "ok"
    assert esperas == [espera]


def test_no_reintenta_errores_definitivos(monkeypatch):
    monkeypatch.setattr(gemini_client.time, "sleep", lambda _: pytest.fail("no debía esperar"))
    fn, intentos = _falla_y_responde(403, errors.ClientError, fallas=9)
    with pytest.raises(errors.ClientError):
        gemini_client._con_reintentos(fn, etiqueta="t")
    assert len(intentos) == 1
