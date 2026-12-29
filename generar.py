"""Genera una imagen y un video vertical y los envía por Telegram."""
import glob, io, os, random, subprocess, sys
import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps

FUENTE = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FPS = 30
MARCA = "El Rincón del Postre en Casa"
AGENTE = "RinconDelPostre/1.0"

titulo = os.getenv("TITULO") or "Postres en vasos para sorprender"
frases = [f.strip() for f in (os.getenv("FRASES") or
          "¿Querés preparar postres en vasos?|Recetas paso a paso|"
          "Mousse, tiramisú y cheesecake|Ideas de presentación|"
          "Enlace en la publicación").split("|") if f.strip()][:6]
busqueda = os.getenv("BUSQUEDA") or "dessert glass"


def descargar(direcciones):
    """Descarga las fotos; saltea las que fallen."""
    salida = []
    for url in direcciones:
        try:
            d = requests.get(url, timeout=60, headers={"User-Agent": AGENTE})
            d.raise_for_status()
            salida.append(Image.open(io.BytesIO(d.content)).convert("RGB"))
        except (requests.RequestException, OSError):
            print("Una foto no se pudo descargar.")
        if len(salida) == len(frases):
            break
    return salida


def de_pixabay(clave):
    r = requests.get("https://pixabay.com/api/", timeout=60,
                     params={"key": clave, "q": busqueda[:100], "image_type": "photo",
                             "orientation": "vertical", "safesearch": "true", "per_page": 15})
    r.raise_for_status()
    return [f["largeImageURL"] for f in r.json().get("hits", [])]


def de_openverse():
    """Sin cuenta. Solo fotos de dominio público (cc0, pdm): no exigen atribución."""
    r = requests.get("https://api.openverse.org/v1/images/", timeout=60,
                     headers={"User-Agent": AGENTE},
                     params={"q": busqueda, "license": "cc0,pdm", "category": "photograph",
                             "mature": "false", "page_size": 20})
    r.raise_for_status()
    return [f["url"] for f in r.json().get("results", [])]


def fotos():
    """Primero las fotos propias (carpeta fotos/), después Pixabay y por último Openverse."""
    propias = sorted(glob.glob("fotos/*.[jJpP]*[gG]"))
    if propias:
        print(f"Se usan {len(propias)} fotos propias.")
        return [ImageOps.exif_transpose(Image.open(p)).convert("RGB") for p in propias[:6]]
    clave = os.getenv("PIXABAY_API_KEY")
    try:
        direcciones = de_pixabay(clave) if clave else de_openverse()
    except (requests.RequestException, ValueError):
        # No se imprime el error: la dirección puede contener la clave.
        print("El banco de fotos no respondió.")
        direcciones = []
    random.shuffle(direcciones)
    salida = descargar(direcciones)
    if not salida:
        print("No hay fotos: se usa un fondo liso.")
        return [Image.new("RGB", (1080, 1920), (120, 60, 60))]
    print(f"Fotos descargadas: {len(salida)}")
    return salida


def partir(d, texto, fuente, ancho):
    lineas, actual = [], ""
    for palabra in texto.split():
        prueba = f"{actual} {palabra}".strip()
        if d.textlength(prueba, font=fuente) <= ancho or not actual:
            actual = prueba
        else:
            lineas.append(actual)
            actual = palabra
    return "\n".join(lineas + [actual])


def capa(ancho, alto, texto):
    """Capa transparente con el texto, la marca y la aclaración de la foto."""
    im = Image.new("RGBA", (ancho, alto), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    tam = 78
    while True:
        fuente = ImageFont.truetype(FUENTE, tam)
        bloque = partir(d, texto, fuente, ancho - 160)
        caja = d.multiline_textbbox((0, 0), bloque, font=fuente, spacing=20)
        if (caja[2] <= ancho - 140 and caja[3] <= alto * 0.3) or tam <= 30:
            break
        tam -= 4
    cy = int(alto * 0.66)
    h = caja[3] - caja[1]
    d.rounded_rectangle([40, cy - h // 2 - 50, ancho - 40, cy + h // 2 + 60], 40, fill=(40, 20, 15, 190))
    d.multiline_text((ancho // 2, cy), bloque, font=fuente, fill="white", anchor="mm",
                     align="center", spacing=20)
    chica = ImageFont.truetype(FUENTE, 32)
    for y, t in ((alto - 90, MARCA), (alto - 40, "Foto ilustrativa")):
        d.text((ancho // 2, y), t, font=chica, fill="white", anchor="mm",
               stroke_width=3, stroke_fill="black")
    return im


def imagen(foto):
    base = ImageOps.fit(foto, (1080, 1350)).convert("RGBA")
    Image.alpha_composite(base, capa(1080, 1350, titulo)).convert("RGB").save("imagen.jpg", quality=90)


def video(lista):
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", "1080x1920", "-r", str(FPS), "-i", "-", "-f", "lavfi", "-i",
         "anullsrc=r=44100:cl=stereo", "-shortest", "-c:v", "libx264", "-preset", "veryfast",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", "video.mp4"],
        stdin=subprocess.PIPE)
    total = 3 * FPS
    for i, frase in enumerate(frases):
        grande = ImageOps.fit(lista[i % len(lista)], (1188, 2112))
        texto = capa(1080, 1920, frase)
        for k in range(total):
            z = k / total  # acercamiento suave
            w, h = 1188 - 108 * z, 2112 - 192 * z
            x, y = (1188 - w) / 2, (2112 - h) / 2
            cuadro = grande.resize((1080, 1920), Image.BILINEAR, box=(x, y, x + w, y + h))
            cuadro.paste(texto, (0, 0), texto)
            proc.stdin.write(cuadro.tobytes())
    proc.stdin.close()
    if proc.wait():
        sys.exit("ffmpeg no pudo crear el video")


def enviar(metodo, campo, archivo):
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not (token and chat):
        print(f"Sin datos de Telegram: {archivo} no se envía.")
        return
    try:
        with open(archivo, "rb") as f:
            r = requests.post(f"https://api.telegram.org/bot{token}/{metodo}",
                              data={"chat_id": chat}, files={campo: f}, timeout=300)
    except requests.RequestException:
        # No se imprime el error: la dirección contiene el token.
        sys.exit("No se pudo conectar con Telegram")
    if not r.ok:
        sys.exit(f"Telegram respondió con error {r.status_code}")


if __name__ == "__main__":
    lista = fotos()
    imagen(lista[0])
    video(lista)
    enviar("sendPhoto", "photo", "imagen.jpg")
    enviar("sendVideo", "video", "video.mp4")
    print("Listo.")
