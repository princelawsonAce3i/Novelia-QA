'use client';

import { useEffect, useState } from 'react';

/** Journal d'une exécution, en direct puis relu une fois terminée. */
export function useJournal(id: number, auTerme: () => void) {
  const [lignes, setLignes] = useState<string[]>([]);

  useEffect(() => {
    setLignes([]);
    const flux = new EventSource(`/api/executions/${id}/flux`);
    let tampon: string[] = [];
    // Une longue exécution envoie des milliers de lignes d'un coup : on les affiche par paquets
    const vider = () => {
      if (!tampon.length) return;
      const recues = tampon;
      tampon = [];
      setLignes((avant) => avant.concat(recues));
    };
    const minuteur = setInterval(vider, 200);
    flux.onopen = () => {
      tampon = [];
      setLignes([]); // après une reconnexion, le serveur renvoie tout depuis le début
    };
    flux.onmessage = (m) => tampon.push(JSON.parse(m.data));
    flux.addEventListener('fin', () => {
      flux.close();
      vider();
      auTerme();
    });
    return () => {
      clearInterval(minuteur);
      flux.close();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  return lignes;
}
