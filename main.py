import os
import math
import tempfile
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
import pyembroidery

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

class PedidoBordado(BaseModel):
    texto: str
    fonte: str = "classica"
    tamanho: str = "M"
    espacamento_mm: float = 2.5
    formato: str = "pes"

def encontrar_arquivo_letra(pasta_base, possiveis_nomes):
    for root, dirs, files in os.walk(pasta_base):
        for nome in possiveis_nomes:
            if nome in files:
                return os.path.join(root, nome)
    return None

def distancia(x1, y1, x2, y2):
    return math.hypot(x2 - x1, y2 - y1)

@app.post("/gerar")
def gerar_matriz(pedido: PedidoBordado):
    texto = pedido.texto.strip()
    if not texto:
        raise HTTPException(status_code=400, detail="Texto vazio")

    pasta_raiz = os.path.dirname(__file__)
    tamanho = pedido.tamanho.upper() if pedido.tamanho.upper() in ["P", "M", "G"] else "M"
    
    pasta_fonte = os.path.join(pasta_raiz, pedido.fonte)
    pasta_busca = pasta_fonte if os.path.exists(pasta_fonte) else pasta_raiz

    escala = 0.65 if tamanho == "P" else (1.35 if tamanho == "G" else 1.0)

    padrao_final = pyembroidery.EmbPattern()
    posicao_x_atual = 0.0
    espacamento = pedido.espacamento_mm * 10.0

    # Letras minúsculas com descendente (perninha abaixo da linha de base)
    letras_descendentes = set("gjpqyç")

    letras_encontradas = 0
    ultimo_x = None
    ultimo_y = None

    for letra in texto:
        if letra == " ":
            posicao_x_atual += 150.0 * escala
            continue

        if letra.isupper():
            possiveis_nomes = [f"M_{letra}.DST", f"M_{letra}.dst", f"{letra}.DST", f"{letra}.dst"]
        else:
            possiveis_nomes = [f"min_{letra}.DST", f"min_{letra}.dst", f"m_{letra}.DST", f"m_{letra}.dst"]

        caminho_letra = encontrar_arquivo_letra(pasta_busca, possiveis_nomes)
        if not caminho_letra:
            continue

        padrao_letra = pyembroidery.read(caminho_letra)
        if escala != 1.0:
            padrao_letra.scale(escala, escala)

        min_x, min_y, max_x, max_y = padrao_letra.bounds()
        largura_letra = max_x - min_x
        altura_letra = max_y - min_y

        # Auto-nivelamento pela base: apoia o fundo (max_y no pyembroidery) exatamente em Y=0
        deslocamento_x = posicao_x_atual - min_x
        deslocamento_y = -max_y

        # Se for letra com descendente (g, j, p, q, y, ç), desce 28% da altura abaixo da linha
        if letra in letras_descendentes:
            deslocamento_y += altura_letra * 0.28

        padrao_letra.translate(deslocamento_x, deslocamento_y)

        pontos_letra = [
            (s[0], s[1], s[2]) for s in padrao_letra.stitches
            if s[2] not in (pyembroidery.END, pyembroidery.TRIM)
        ]

        if not pontos_letra:
            continue

        # Conector de Menor Distância (Closest Join)
        if letras_encontradas > 0 and ultimo_x is not None:
            melhor_indice = 0
            menor_dist = float("inf")
            for idx, (px, py, cmd) in enumerate(pontos_letra):
                if cmd == pyembroidery.STITCH:
                    d = distancia(ultimo_x, ultimo_y, px, py)
                    if d < menor_dist:
                        menor_dist = d
                        melhor_indice = idx

            alvo_x, alvo_y, _ = pontos_letra[melhor_indice]
            padrao_final.add_stitch_absolute(pyembroidery.STITCH, alvo_x, alvo_y)

            if melhor_indice > 0:
                caminho_ida = pontos_letra[:melhor_indice]
                for px, py, _ in reversed(caminho_ida[::3]):
                    padrao_final.add_stitch_absolute(pyembroidery.STITCH, px, py)

        for idx, (px, py, cmd) in enumerate(pontos_letra):
            if letras_encontradas > 0 and idx == 0:
                padrao_final.add_stitch_absolute(pyembroidery.STITCH, px, py)
            else:
                padrao_final.add_stitch_absolute(cmd, px, py)
            ultimo_x, ultimo_y = px, py

        posicao_x_atual += largura_letra + espacamento
        letras_encontradas += 1

    if letras_encontradas == 0:
        raise HTTPException(status_code=404, detail="Nenhuma letra disponível nesta fonte")

    padrao_final.add_command(pyembroidery.END)

    extensao = pedido.formato.lower().replace(".", "")
    if extensao not in ["pes", "dst", "jef", "exp", "xxx"]:
        extensao = "pes"

    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=f".{extensao}")
    temp_file.close()

    pyembroidery.write(padrao_final, temp_file.name)

    return FileResponse(
        path=temp_file.name,
        filename=f"{texto}_{tamanho.lower()}.{extensao}",
        media_type="application/octet-stream"
    )
