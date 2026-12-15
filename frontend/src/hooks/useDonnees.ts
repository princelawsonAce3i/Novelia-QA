'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

/** Charge des données et les relit régulièrement (les tests avancent en arrière-plan). */
export function useDonnees<T>(charger: () => Promise<T>, intervalle = 0) {
  const [donnees, setDonnees] = useState<T | null>(null);
  const [erreur, setErreur] = useState('');
  const fonction = useRef(charger);
  useEffect(() => {
    fonction.current = charger;
  });

  const relire = useCallback(async () => {
    try {
      setDonnees(await fonction.current());
      setErreur('');
    } catch (e) {
      setErreur((e as Error).message);
    }
  }, []);

  useEffect(() => {
    relire();
    if (!intervalle) return;
    const minuteur = setInterval(() => document.visibilityState === 'visible' && relire(), intervalle);
    return () => clearInterval(minuteur);
  }, [relire, intervalle]);

  return { donnees, erreur, relire };
}
