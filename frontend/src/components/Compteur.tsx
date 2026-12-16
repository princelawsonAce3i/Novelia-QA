'use client';

import { useEffect, useRef, useState } from 'react';

/** Nombre qui défile jusqu'à sa valeur (désactivé si l'utilisateur limite les animations). */
export function Compteur({ valeur }: { valeur: number }) {
  const [affiche, setAffiche] = useState(0);
  const depart = useRef(0);
  useEffect(() => {
    const debut = depart.current;
    if (matchMedia('(prefers-reduced-motion: reduce)').matches || debut === valeur) {
      depart.current = valeur;
      setAffiche(valeur);
      return;
    }
    const t0 = performance.now();
    let image = 0;
    const pas = (t: number) => {
      const p = Math.min(1, (t - t0) / 900);
      const v = Math.round(debut + (valeur - debut) * (1 - (1 - p) ** 3));
      setAffiche(v);
      if (p < 1) image = requestAnimationFrame(pas);
      else depart.current = valeur;
    };
    image = requestAnimationFrame(pas);
    return () => cancelAnimationFrame(image);
  }, [valeur]);
  return <>{affiche.toLocaleString('fr-FR')}</>;
}

/** Tuiles de chiffres clés. */
export function Chiffres({ tuiles }: { tuiles: { valeur: number; texte: string; ton: string; detail?: string }[] }) {
  return (
    <ul className="chiffres">
      {tuiles.map((t, i) => (
        <li key={t.texte} className={`tuile ${t.ton}`} style={{ animationDelay: `${i * 70}ms` }}>
          <strong><Compteur valeur={t.valeur} /></strong>
          <span>{t.texte}</span>
          {t.detail && <small>{t.detail}</small>}
        </li>
      ))}
    </ul>
  );
}

/** Barre de répartition animée (conformes, problèmes, non vérifiés). */
export function Repartition({ parts }: { parts: { valeur: number; ton: string; texte: string }[] }) {
  const total = parts.reduce((s, p) => s + p.valeur, 0);
  if (!total) return null;
  return (
    <div className="repartition" role="img" aria-label={parts.map((p) => `${p.valeur} ${p.texte}`).join(', ')}>
      {parts.filter((p) => p.valeur).map((p) => (
        <span key={p.texte} className={p.ton} style={{ flexGrow: p.valeur }} title={`${p.valeur} ${p.texte}`} />
      ))}
    </div>
  );
}
