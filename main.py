import os
import io
import json
import math
import tempfile
from typing import Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
import pyembroidery
from PIL import Image, ImageDraw

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Largura-MM", "X-Altura-MM", "X-Total-Pontos"],
)

class PedidoBordado(BaseModel):
    texto: str
    fonte: str = "classica"
    tamanho: str = "M"
    altura_mm: Optional[float] = None
    espacamento_mm: float = 2.5
    formato: str = "pes"
    rotacao: int = 0
    cor_hex: str = "#1E3A8A"

@app.get("/fontes")
def listar_fontes():
    pasta_raiz = os.path.dirname(os.path.abspath(__file__))
    pastas_ignoradas = {".git", "__pycache__", ".github", "venv", "env"}
    lista_fontes = []

    for item in sorted(os.listdir(pasta_raiz)):
        caminho = os.path.join(pasta_raiz, item)
        if os.path.isdir(caminho) and item not in pastas_ignoradas and not item.startswith("."):
            nome_exibicao = item.replace("_", " ").title()
            estilo_visual = "sans"
            apenas_inicial = False

            caminho_info = os.path.join(caminho, "info.json")
            if os.path.exists(caminho_info):
                try:
                    with open(caminho_info, "r", encoding="utf-8") as f:
                        dados = json.load(f)
                        nome_exibicao = dados.get("nome", nome_exibicao)
                        estilo_visual = dados.get("estilo", estilo_visual)
                        apenas_inicial = dados.get("apenas_inicial", False)
                except Exception:
                    pass

            total_arquivos = sum(
                len([arq for arq in files if arq.lower().endswith(".dst")])
                for _, _, files in os.walk(caminho)
            )

            lista_fontes.append({
                "id": item,
                "nome": nome_exibicao,
                "estilo": estilo_visual,
                "apenas_inicial": apenas_inicial,
                "total_caracteres": total_arquivos
            })

    return {"fontes": lista_fontes}

MAPA_ESPECIAIS = {
    "Ç": ["M_cedilha.DST", "M_cedilha.dst", "M_C.DST", "M_C.dst"],
    "ç": ["min_cedilha.DST", "min_cedilha.dst", "min_c.DST", "min_c.dst"],
    "Á": ["M_A_agudo.DST", "M_A_agudo.dst", "M_A.DST", "M_A.dst"],
    "á": ["min_a_agudo.DST", "min_a_agudo.dst", "min_a.DST", "min_a.dst"],
    "É": ["M_E_agudo.DST", "M_E_agudo.dst", "M_E.DST", "M_E.dst"],
    "é": ["min_e_agudo.DST", "min_e_agudo.dst", "min_e.DST", "min_e.dst"],
    "Í": ["M_I_agudo.DST", "M_I_agudo.dst", "M_I.DST", "M_I.dst"],
    "í": ["min_i_agudo.DST", "min_i_agudo.dst", "min_i.DST", "min_i.dst"],
    "Ó": ["M_O_agudo.DST", "M_O_agudo.dst", "M_O.DST", "M_O.dst"],
    "ó": ["min_o_agudo.DST", "min_o_agudo.dst", "min_o.DST", "min_o.dst"],
    "Ú": ["M_U_agudo.DST", "M_U_agudo.dst", "M_U.DST", "M_U.dst"],
    "ú": ["min_u_agudo.DST", "min_u_agudo.dst", "min_u.DST", "min_u.dst"],
    "Ã": ["M_A_til.DST", "M_A_til.dst", "M_A.DST", "M_A.dst"],
    "ã": ["min_a_til.DST", "min_a_til.dst", "min_a.DST", "min_a.dst"],
    "Õ": ["M_O_til.DST", "M_O_til.dst", "M_O.DST", "M_O.dst"],
    "õ": ["min_o_til.DST", "min_o_til.dst", "min_o.DST", "min_o.dst"],
    "Â": ["M_A_circunflexo.DST", "M_A_circunflexo.dst", "M_A.DST", "M_A.dst"],
    "â": ["min_a_circunflexo.DST", "min_a_circunflexo.dst", "min_a.DST", "min_a.dst"],
    "Ê": ["M_E_circunflexo.DST", "M_E_circunflexo.dst", "M_E.DST", "M_E.dst"],
    "ê": ["min_e_circunflexo.DST", "min_e_circunflexo.dst", "min_e.DST", "min_e.dst"],
    "Ô": ["M_O_circunflexo.DST", "M_O_circunflexo.dst", "M_O.DST", "M_O.dst"],
    "ô": ["min_o_circunflexo.DST", "min_o_circunflexo.dst", "min_o.DST", "min_o.dst"],
    "À": ["M_A_crase.DST", "M_A_crase.dst", "M_A.DST", "M_A.dst"],
    "à": ["min_a_crase.DST", "min_a_crase.dst", "min_a.DST", "min_a.dst"],
}

def encontrar_arquivo_letra(pasta_base, possiveis_nomes):
    for root, dirs, files in os.walk(pasta_base):
        for nome in possiveis_nomes:
            if nome in files:
                return os.path.join(root, nome)
    return None

def distancia(x1, y1, x2, y2):
    return math.hypot(x2 - x1, y2 - y1)

def montar_padrao_bordado(pedido: PedidoBordado):
    texto = pedido.texto.strip()
    if not texto:
        raise HTTPException(status_code=400, detail="Texto vazio")

    pasta_raiz = os.path.dirname(os.path.abspath(__file__))
    pasta_fonte = os.path.join(pasta_raiz, pedido.fonte)
    pasta_busca = pasta_fonte if os.path.exists(pasta_fonte) else pasta_raiz

    caminho_info = os.path.join(pasta_fonte, "info.json")
    if os.path.exists(caminho_info):
        try:
            with open(caminho_info, "r", encoding="utf-8") as f:
                if json.load(f).get("apenas_inicial", False):
                    texto = texto[0].upper()
        except Exception:
            pass

    if pedido.altura_mm is not None:
        altura_alvo_mm = max(12.0, min(90.0, float(pedido.altura_mm)))
    else:
        mapa_tamanhos = {"P": 20.0, "M": 35.0, "G": 55.0}
        altura_alvo_mm = mapa_tamanhos.get(pedido.tamanho.upper(), 35.0)

    perfil = "P" if altura_alvo_mm <= 25.0 else ("G" if altura_alvo_mm >= 46.0 else "M")
    pasta_perfil = os.path.join(pasta_busca, perfil)
    if os.path.exists(pasta_perfil):
        pasta_busca = pasta_perfil

    altura_nativa_mm = 20.0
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

    letras_descendentes = set("gjpqyçÇ")

    letras_encontradas = 0
    ultimo_x = None
    ultimo_y = None

    for letra in texto:
        if letra == " ":
            posicao_x_atual += 150.0 * escala
            continue

        if letra in MAPA_ESPECIAIS:
            possiveis_nomes = MAPA_ESPECIAIS[letra]
        elif letra.isdigit():
            possiveis_nomes = [f"num_{letra}.DST", f"num_{letra}.dst", f"{letra}.DST", f"{letra}.dst"]
        elif letra.isupper():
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
            deslocamento_y += altura_letra * 0.22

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

    return padrao_final, texto, altura_alvo_mm

def hex_para_rgb(cor_hex: str):
    cor = cor_hex.lstrip("#")
    if len(cor) != 6:
        return (30, 58, 138)
    try:
        return tuple(int(cor[i:i+2], 16) for i in (0, 2, 4))
    except ValueError:
        return (30, 58, 138)

@app.post("/preview")
def gerar_preview_png(pedido: PedidoBordado):
    padrao_final, _, _ = montar_padrao_bordado(pedido)
    min_x, min_y, max_x, max_y = padrao_final.bounds()

    largura_mm = round((max_x - min_x) / 10.0, 1)
    altura_mm = round((max_y - min_y) / 10.0, 1)

    # Escala de renderização: 10 pixels por milímetro para alta nitidez
    px_por_unidade = 1.0  # 1 unidade pyembroidery = 0,1 mm = 1 pixel
    margem = 16
    img_w = max(40, int((max_x - min_x) * px_por_unidade) + margem * 2)
    img_h = max(40, int((max_y - min_y) * px_por_unidade) + margem * 2)

    img = Image.new("RGBA", (img_w, img_h), (0, 0, 0, 0))
