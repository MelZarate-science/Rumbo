import { useEffect, useState } from 'react';
import { api, ApiError } from '../api';

export default function CvForm({ perfilId, onGuardado }) {
  const [cvData, setCvData] = useState(null);
  const [texto, setTexto] = useState('');
  const [habilidades, setHabilidades] = useState('');
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState('');
  const [aviso, setAviso] = useState('');

  useEffect(() => {
    let vigente = true;
    api(`/perfiles/${perfilId}`, { auth: true })
      .then((perfil) => {
        if (!vigente) return;
        setCvData(perfil.cv_data || {});
        setTexto(perfil.cv_texto_original || '');
        setHabilidades((perfil.cv_data?.habilidades || []).join(', '));
      })
      .catch(() => vigente && setError('No se pudo cargar tu CV. Recargá la página.'));
    return () => { vigente = false; };
  }, [perfilId]);

  async function guardar(e) {
    e.preventDefault();
    const lista = habilidades.split(',').map((h) => h.trim()).filter(Boolean);
    setError('');
    setAviso('');
    if (!texto.trim() && lista.length === 0) {
      setError('Contanos tu experiencia o cargá al menos una habilidad.');
      return;
    }
    setGuardando(true);
    try {
      // El texto va primero: PUT /cv dispara el matching y lo usa.
      await api(`/perfiles/${perfilId}`, { method: 'PUT', auth: true, body: { cv_texto_original: texto.trim() } });
      // Conserva experiencia, formación y proyectos ya cargados.
      const nuevo = { ...cvData, habilidades: lista };
      await api(`/perfiles/${perfilId}/cv`, { method: 'PUT', auth: true, body: nuevo });
      setCvData(nuevo);
      setAviso('Guardado. Ya buscamos tus posiciones afines.');
      onGuardado();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No se pudo guardar tu CV. Probá de nuevo.');
    } finally {
      setGuardando(false);
    }
  }

  return (
    <section style={{ padding: '3rem 8vw 0', maxWidth: 1300, margin: '0 auto' }}>
      <form onSubmit={guardar} style={{ background: '#fff', color: 'var(--navy)', borderRadius: 18, padding: '2rem', maxWidth: 640 }}>
        <h2 style={{ fontSize: '1.3rem', marginBottom: '1.2rem' }}>Tu CV</h2>
        <label className="field-label" htmlFor="cv-texto">Sobre tu experiencia (texto libre)</label>
        <textarea id="cv-texto" className="field-input" value={texto} onChange={(e) => setTexto(e.target.value)} placeholder="Ej: Desarrolladora Python con 5 años en backend y APIs REST." />
        <label className="field-label" htmlFor="cv-habilidades">Habilidades (separadas por coma)</label>
        <input id="cv-habilidades" className="field-input" value={habilidades} onChange={(e) => setHabilidades(e.target.value)} placeholder="Python, FastAPI, PostgreSQL, Docker" />
        {error && <p className="field-error" role="alert">{error}</p>}
        {aviso && <p role="status" style={{ fontSize: '0.88rem' }}>{aviso}</p>}
        <button type="submit" className="btn btn-primary" disabled={guardando || !cvData}>
          {guardando ? 'Guardando y buscando posiciones…' : 'Guardar mi CV'}
        </button>
      </form>
    </section>
  );
}
