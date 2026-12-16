"""Gera versões leves dos GIFs de exercícios (mesmo visual, bem menos memória).

Para cada static/gifs/<nome>.gif cria static/gifs/leve/<nome>.webp:
  * 320 px de largura (o app nunca mostra maior que isso no celular)
  * metade dos quadros (cada quadro fica o dobro do tempo → mesma velocidade)
  * WebP animado com qualidade 70

Uso:  .venv\\Scripts\\python.exe tools\\otimizar_gifs.py
"""
import os
import sys

from PIL import Image, ImageSequence

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = os.path.join(ROOT, "static", "gifs")
DST = os.path.join(SRC, "leve")
LARGURA = 320
PULO = 2          # usa 1 a cada 2 quadros (só em GIFs com mais de 60 quadros)
QUALIDADE = 70


def converter(caminho: str, destino: str) -> tuple[int, int, int]:
    with Image.open(caminho) as im:
        pulo = PULO if getattr(im, "n_frames", 1) > 60 else 1
        quadros, duracoes = [], []
        tamanho = None
        for i, fr in enumerate(ImageSequence.Iterator(im)):
            dur = fr.info.get("duration", im.info.get("duration", 40)) or 40
            if i % pulo:
                if duracoes:
                    duracoes[-1] += dur
                continue
            rgb = fr.convert("RGB")
            if tamanho is None:
                w, h = rgb.size
                tamanho = (LARGURA, round(h * LARGURA / w)) if w > LARGURA else (w, h)
            quadros.append(rgb.resize(tamanho, Image.LANCZOS))
            duracoes.append(dur)
        total = i + 1
    quadros[0].save(destino, "WEBP", save_all=True, append_images=quadros[1:], duration=duracoes,
                    loop=0, quality=QUALIDADE, method=6)
    return total, len(quadros), os.path.getsize(destino)


def main(nomes):
    os.makedirs(DST, exist_ok=True)
    arquivos = sorted(f for f in os.listdir(SRC) if f.lower().endswith(".gif"))
    if nomes:
        arquivos = [f for f in arquivos if os.path.splitext(f)[0] in nomes]
    antes = depois = 0
    for f in arquivos:
        origem = os.path.join(SRC, f)
        destino = os.path.join(DST, os.path.splitext(f)[0] + ".webp")
        try:
            total, usados, tam = converter(origem, destino)
        except Exception as e:  # noqa: BLE001
            print(f"ERRO {f}: {e}")
            continue
        antes += os.path.getsize(origem)
        depois += tam
        print(f"{f:34s} {os.path.getsize(origem) / 1024:7.0f} KB -> {tam / 1024:5.0f} KB  ({usados}/{total} quadros)")
    print(f"\ntotal: {antes / 1048576:.1f} MB -> {depois / 1048576:.1f} MB em {len(arquivos)} arquivos")


if __name__ == "__main__":
    main(sys.argv[1:])
