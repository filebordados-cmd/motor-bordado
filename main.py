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
    fonte: str = "fonte_piloto"
    espacamento_mm: float = 2.5
    formato: str = "pes"

@app.post("/gerar")
def gerar_matriz(pedido: PedidoBordado):
    texto = pedido.texto.strip()
    if not texto:
        raise HTTPException(status_code=400, detail="Texto vazio")

    pasta_raiz = os.path.dirname(__file__)
    padrao_final = pyembroidery.EmbPattern()
    posicao_x_atual = 0.0
    espacamento = pedido.espacamento_mm * 10.0

    letras_encontradas = 0
    for letra in texto:
        if letra == " ":
            posicao_x_atual += 150.0
            continue

        # Procura o nome exato do seu arquivo (ex: A.DST para maiúscula ou Aa.DST para minúscula)
        if letra.isupper():
            possiveis_nomes = [f"{letra}.DST", f"{letra}.dst"]
        else:
            possiveis_nomes = [f"{letra.upper()}{letra.lower()}.DST", f"{letra}.DST", f"{letra}.dst"]

        caminho_letra = None
        for nome in possiveis_nomes:
            caminho_teste = os.path.join(pasta_raiz, nome)
            if os.path.exists(caminho_teste):
                caminho_letra = caminho_teste
                break

        if not caminho_letra:
            continue

        padrao_letra = pyembroidery.read(caminho_letra)
        min_x, min_y, max_x, max_y = padrao_letra.bounds()
        largura_letra = max_x - min_x

        deslocamento_x = posicao_x_atual - min_x
        padrao_letra.translate(deslocamento_x, 0)

        # Sem corte de linha: apenas salto/ponto corrido entre letras
        for stitch in padrao_letra.stitches:
            if stitch[2] != pyembroidery.END:
                padrao_final.add_stitch_absolute(stitch[2], stitch[0], stitch[1])

        posicao_x_atual += largura_letra + espacamento
        letras_encontradas += 1

    if letras_encontradas == 0:
        raise HTTPException(status_code=404, detail="Nenhuma letra disponível na fonte piloto")

    padrao_final.add_command(pyembroidery.END)

    extensao = pedido.formato.lower().replace(".", "")
    if extensao not in ["pes", "dst", "jef", "exp", "xxx"]:
        extensao = "pes"

    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=f".{extensao}")
    temp_file.close()

    pyembroidery.write(padrao_final, temp_file.name)

    return FileResponse(
        path=temp_file.name,
        filename=f"{texto.lower()}.{extensao}",
        media_type="application/octet-stream"
    )
