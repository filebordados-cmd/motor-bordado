import os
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

@app.post("/gerar")
def gerar_matriz(pedido: PedidoBordado):
    texto = pedido.texto.strip()
    if not texto:
        raise HTTPException(status_code=400, detail="Texto vazio")

    pasta_raiz = os.path.dirname(__file__)
    tamanho = pedido.tamanho.upper() if pedido.tamanho.upper() in ["P", "M", "G"] else "M"
    
    pasta_tamanho = os.path.join(pasta_raiz, "fontes", pedido.fonte, tamanho)
    pasta_media = os.path.join(pasta_raiz, "fontes", pedido.fonte, "M")

    escala = 1.0
    if not os.path.exists(pasta_tamanho):
        if os.path.exists(pasta_media):
            pasta_busca = pasta_media
            escala = 0.65 if tamanho == "P" else (1.35 if tamanho == "G" else 1.0)
        else:
            pasta_busca = pasta_raiz
            escala = 0.65 if tamanho == "P" else (1.35 if tamanho == "G" else 1.0)
    else:
        pasta_busca = pasta_tamanho

    padrao_final = pyembroidery.EmbPattern()
    posicao_x_atual = 0.0
    espacamento = pedido.espacamento_mm * 10.0

    letras_encontradas = 0
    for letra in texto:
        if letra == " ":
            posicao_x_atual += 150.0 * escala
            continue

        if letra.isupper():
            possiveis_nomes = [f"M_{letra}.dst", f"M_{letra}.DST", f"{letra}.DST", f"{letra}.dst"]
        else:
            possiveis_nomes = [f"m_{letra}.dst", f"m_{letra}.DST", f"{letra.upper()}{letra.lower()}.DST", f"{letra}.DST", f"{letra}.dst"]

        caminho_letra = None
        for nome in possiveis_nomes:
            caminho_teste = os.path.join(pasta_busca, nome)
            if os.path.exists(caminho_teste):
                caminho_letra = caminho_teste
                break

        if not caminho_letra:
            continue

        padrao_letra = pyembroidery.read(caminho_letra)
        if escala != 1.0:
            padrao_letra.scale(escala, escala)

        min_x, min_y, max_x, max_y = padrao_letra.bounds()
        largura_letra = max_x - min_x

        deslocamento_x = posicao_x_atual - min_x
        padrao_letra.translate(deslocamento_x, 0)

        primeiro_ponto_da_letra = True
        for stitch in padrao_letra.stitches:
            comando = stitch[2]
            x, y = stitch[0], stitch[1]

            # Ignora comandos de fim e cortes de linha (TRIM) no meio da palavra
            if comando in (pyembroidery.END, pyembroidery.TRIM):
                continue

            # Na transição entre letras, transforma salto em ponto direto para a máquina não cortar a linha
            if letras_encontradas > 0 and primeiro_ponto_da_letra:
                padrao_final.add_stitch_absolute(pyembroidery.STITCH, x, y)
                primeiro_ponto_da_letra = False
            else:
                padrao_final.add_stitch_absolute(comando, x, y)
                if comando == pyembroidery.STITCH:
                    primeiro_ponto_da_letra = False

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
        filename=f"{texto.lower()}_{tamanho.lower()}.{extensao}",
        media_type="application/octet-stream"
    )
