"""Atomik yazımın son adımı: geçici dosyayı hedefin yerine koyar (yarıda kesilen yazım eski dosyayı bozmaz)."""
import os
import time


def yerine_koy(gecici, yol, deneme=20, bekle=0.1):
    """os.replace; Windows'ta hedef dosyayı o an başka bir süreç (virüs tarayıcısı, dizinleyici) tutuyorsa
    PermissionError verir: kısa aralıkla birkaç kez yeniden dener. Linux'ta ilk denemede biter."""
    for i in range(deneme):
        try:
            return os.replace(gecici, yol)
        except PermissionError:
            if os.name != "nt" or i == deneme - 1:
                raise
            time.sleep(bekle)
