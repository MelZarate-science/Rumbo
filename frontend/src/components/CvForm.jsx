import { useEffect, useRef, useState } from 'react';
import { api, ApiError } from '../api';

const MAX_BYTES = 10 * 1024 * 1024;

export default function CvForm({ perfilId, onGuardado }) {
  const inputRef = useRef(null);
  const [resumen, setResumen] = useState('');
  const [habilidades, setHabilidades] = useState([]);
  const [subiendo, setSubiendo] = useState(false);
  const [error, setError] = useState('');
  const [aviso, setAviso] = useState('');

  useEffect(() => {
    let vigente = true;
    api(`/perfiles/${perfilId}`, { auth: true })
      .then((perfil) => {
        if (!vigente) return;
        setResumen(perfil.cv_texto_original || '');
        setHabilidades(perfil.cv_data?.habilidades || []);
      })
      .catch(() => vigente && setError('No se pudo cargar tu CV. Recargá la página.'));
    return () => { vigente = false; };
  }, [perfilId]);

  async function subir(e) {
    const archivo = e.target.files[0];
    e.target.value = ''; // permite volver a elegir el mismo archivo
    if (!archivo) return;
    setError('');
    setAviso('');
    if (!archivo.name.toLowerCase().endsWith('.pdf')) {
      setError('El archivo tiene que ser un PDF.');
      return;
    }
    if (archivo.size > MAX_BYTES) {
      setError('El PDF no puede superar los 10 MB.');
      return;
    }
    setSubiendo(true);
    try {
      const data = await api(`/perfiles/${perfilId}/cv/pdf`, { method: 'POST', auth: true, archivo });
      setResumen(data.cv_texto_original);
      setHabilidades(data.cv_data.habilidades || []);
      setAviso(data.matching_ok
        ? 'Listo. Leímos tu CV y actualizamos tus posiciones afines.'
        : 'Leímos y guardamos tu CV, pero no pudimos actualizar tus posiciones. Subilo de nuevo en un rato.');
      onGuardado();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No se pudo subir tu CV. Probá de nuevo.');
    } finally {
      setSubiendo(false);
    }
  }

  const tieneCv = Boolean(resumen || habilidades.length);

  return (
    <section style={{ padding: '3rem 8vw 0', maxWidth: 1300, margin: '0 auto' }}>
      <div style={{ background: '#fff', color: 'var(--navy)', borderRadius: 18, padding: '2rem', maxWidth: 640 }}>
        <h2 style={{ fontSize: '1.3rem', marginBottom: '0.5rem' }}>Tu CV</h2>
        <p style={{ fontSize: '0.9rem', color: '#5a6a7a', margin: '0 0 1.2rem' }}>
          Adjuntá tu CV en PDF (hasta 10 MB). Leemos tu experiencia y habilidades, y buscamos tus posiciones afines.
        </p>

        {tieneCv && (
          <div style={{ marginBottom: '1.4rem' }}>
            {resumen && <p style={{ fontSize: '0.92rem', lineHeight: 1.6, margin: '0 0 1rem' }}>{resumen}</p>}
            <ul aria-label="Habilidades" style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', listStyle: 'none', margin: 0, padding: 0 }}>
              {habilidades.map((h) => (
                <li key={h} style={{ fontSize: '0.8rem', background: 'var(--cream)', border: '1px solid #e3e7eb', borderRadius: 999, padding: '0.25rem 0.7rem' }}>{h}</li>
              ))}
            </ul>
          </div>
        )}

        <input ref={inputRef} type="file" accept="application/pdf,.pdf" onChange={subir} hidden aria-label="CV en PDF" />
        <button type="button" className="btn btn-primary" onClick={() => inputRef.current.click()} disabled={subiendo}>
          {subiendo ? 'Leyendo tu CV y buscando posiciones…' : tieneCv ? 'Reemplazar CV' : 'Adjuntar CV en PDF'}
        </button>
        {subiendo && <p role="status" style={{ fontSize: '0.85rem', color: '#5a6a7a', margin: '0.8rem 0 0' }}>Puede tardar un minuto. No cierres la página.</p>}
        {error && <p className="field-error" role="alert" style={{ margin: '0.8rem 0 0' }}>{error}</p>}
        {aviso && <p role="status" style={{ fontSize: '0.88rem', margin: '0.8rem 0 0' }}>{aviso}</p>}
      </div>
    </section>
  );
}
