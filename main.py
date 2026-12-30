import os
import math
import tempfile
from typing import Optional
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
    fonte: str = "classica"  # classica, cursiva, gotica, infantil, decorativa_floral
    tamanho: str = "M"
    altura_mm: Optional[float] = None  # Altura personalizada em mm (12 a 90 mm)
    espacamento_mm: float = 2.5
    formato: str = "pes"
    rotacao: int = 0  # Rotação da escrita: 0 (Horizontal) ou 90 (Vertical)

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

    # Se for Inicial Decorativa Floral, utiliza apenas a primeira letra em maiúsculo
    if pedido.fonte == "decorativa_floral":
        texto = texto[0].upper()

    pasta_raiz = os.path.dirname(__file__)
    pasta_fonte = os.path.join(pasta_raiz, pedido.fonte)
    pasta_busca = pasta_fonte if os.path.exists(pasta_fonte) else pasta_raiz

    # Define a altura alvo em milímetros (com trava de segurança entre 12 mm e 90 mm)
    if pedido.altura_mm is not None:
        altura_alvo_mm = max(12.0, min(90.0, float(pedido.altura_mm)))
    else:
        mapa_tamanhos = {"P": 20.0, "M": 35.0, "G": 55.0}
        altura_alvo_mm = mapa_tamanhos.get(pedido.tamanho.upper(), 35.0)

    # Seleciona subpasta P, M ou G se existir na fonte, ou calcula a escala proporcional pela letra base
    perfil = "P" if altura_alvo_mm <= 25.0 else ("G" if altura_alvo_mm >= 46.0 else "M")
    pasta_perfil = os.path.join(pasta_busca, perfil)
    if os.path.exists(pasta_perfil):
        pasta_busca = pasta_perfil

    # Descobre a altura nativa da fonte para calcular a escala exata até altura_alvo_mm
    altura_nativa_mm = 20.0  # Padrão base de referência
    for ref in ["M_A.DST", "M_A.dst", "M_S.DST", "M_S.dst", "M_O.DST", "M_O.dst"]:
        arq_ref = encontrar_arquivo_letra(pasta_busca, [ref])
        if arq_ref:
            padrao_ref = pyembroidery.read(arq_ref)
            _, r_min_y, _, r_max_y = padrao_ref.bounds()
            alt_calc = (r_max_y - r_min_y) / 10.0
            if alt_calc > 2.0:
                altura_nativa_mm = alt_calc
            break

    escala = altura_alvo_mm / altura_nativa_mm

    padrao_final = pyembroidery.EmbPattern()
    posicao_x_atual = 0.0
    espacamento = pedido.espacamento_mm * 10.0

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
        if abs(escala - 1.0) > 0.01:
            padrao_letra.scale(escala, escala)

        min_x, min_y, max_x, max_y = padrao_letra.bounds()
        largura_letra = max_x - min_x
        altura_letra = max_y - min_y

        deslocamento_x = posicao_x_atual - min_x
        deslocamento_y = -max_y

        if letra in letras_descendentes:
            deslocamento_y += altura_letra * 0.28

        padrao_letra.translate(deslocamento_x, deslocamento_y)

        pontos_letra = [
            (s[0], s[1], s[2]) for s in padrao_letra.stitches
            if s[2] not in (pyembroidery.END, pyembroidery.TRIM)
        ]

        if not pontos_letra:
            continue

        inicio_x, inicio_y, _ = pontos_letra[0]
        fim_x, fim_y, _ = pontos_letra[-1]
        eh_ciclo_fechado = distancia(inicio_x, inicio_y, fim_x, fim_y) < 15.0

        if letras_encontradas > 0 and ultimo_x is not None and eh_ciclo_fechado:
            melhor_indice = 0
            menor_dist = float("inf")
            for idx, (px, py, cmd) in enumerate(pontos_letra):
                if cmd == pyembroidery.STITCH:
                    d = distancia(ultimo_x, ultimo_y, px, py)
                    if d < menor_dist:
                        menor_dist = d
                        melhor_indice = idx
            pontos_letra = pontos_letra[melhor_indice:] + pontos_letra[:melhor_indice]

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

    if pedido.rotacao == 90:
        padrao_final.rotate(90)

    extensao = pedido.formato.lower().replace(".", "")
    if extensao not in ["pes", "dst", "jef", "exp", "xxx"]:
        extensao = "pes"

    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=f".{extensao}")
    temp_file.close()

    pyembroidery.write(padrao_final, temp_file.name)

    sufixo_rot = "_90" if pedido.rotacao == 90 else ""
    alt_int = int(round(altura_alvo_mm))
    return FileResponse(
        path=temp_file.name,
        filename=f"{texto}_{alt_int}mm{sufixo_rot}.{extensao}",
        media_type="application/octet-stream"
    )
