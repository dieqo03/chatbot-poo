"""
Chatbot de Objetual Diseño — VERSIÓN ORIENTADA A OBJETOS (POO)
==============================================================

Hace EXACTAMENTE lo mismo que el prototipo `chatbot.py` (mismas respuestas, mismo carrito, mismos
descuentos); lo que cambia es CÓMO está escrito: el estado vive en atributos de objetos y la lógica en
los métodos de cada clase. No hay variables globales que cambien.

Diagrama de clases (◆ = "tiene un", ◁ = "hereda de"):

    Tienda ──◆ Catalogo ──◆ Producto ◁── ProductoConTallas ──◆ Variante
       │          └──────◆ Categoria
       │     ◆ RegistroClientes ──◆ Cliente
       │     ◆ ConexionShopify            (token y stock en vivo, opcional)
       │
    Chatbot ──◆ Memoria ──◆ Pendiente     (lo que se recuerda entre mensajes)
       │    ──◆ Carrito ──◆ ItemCarrito
       │    ──◆ Promocion                 (primera compra: BIENVENIDA15 y su canje)
       │    ──◆ EventoRegalo              (cumpleaños / regalos)
       └── crea un Mensaje por cada texto que recibe

Conceptos de POO que se usan:
  · Encapsulamiento: cada objeto guarda su estado en atributos protegidos (self._items, self._memoria…)
    y los demás lo usan a través de sus métodos y propiedades (@property).
  · Composición: el Chatbot TIENE su propia Memoria, Carrito, Promocion y EventoRegalo, y comparte la
    Tienda (catálogo y clientes) con las demás conversaciones.
  · Herencia y polimorfismo: ProductoConTallas hereda de Producto y redefine precio_de(), stock_de(),
    texto_precio(), texto_stock()…: quien los usa no pregunta "¿tiene tamaños?", cada objeto lo sabe.
  · Cadena de responsabilidad: Chatbot.responder() prueba sus reglas EN EL MISMO ORDEN que el prototipo
    y contesta con la primera que aplica.
  · Singleton: Tienda.principal() carga el catálogo y los clientes una sola vez (la tienda es una sola).

Forma pública (la usa pruebas.py):
    bot = crear_chatbot()                                   # objeto nuevo: su propio carrito y memoria
    texto = bot.responder("agrega el plumón gris en king")

Uso:
    python chatbot_poo.py
"""

import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request

# ===========================================================================
# CONFIGURACIÓN (constantes: van en MAYÚSCULAS y nunca se modifican)
# Copiadas tal cual de chatbot.py para que las respuestas sean idénticas.
# ===========================================================================

CARPETA = os.path.dirname(os.path.abspath(__file__))
ARCHIVO_PRODUCTOS = os.path.join(CARPETA, "datos", "productos.json")
ARCHIVO_CLIENTES = os.path.join(CARPETA, "datos", "clientes_prueba.json")
ARCHIVO_CATEGORIAS = os.path.join(CARPETA, "datos", "categorias.json")   # material, cuidados y medidas

URL_POLITICA = "https://qk1nt0-pt.myshopify.com/policies/refund-policy"
URL_CONTACTO = "https://qk1nt0-pt.myshopify.com/pages/contact"

PORCENTAJE_PRIMERA_COMPRA = 15
CODIGO_PRIMERA_COMPRA = "BIENVENIDA15"
URL_TIENDA = "https://qk1nt0-pt.myshopify.com"
PREGUNTA_CANJE = "¿Quieres canjearlo ahora o más tarde?"

# Promoción vigente: envío gratis (descuento automático "Envío gratis desde $30.000" en Shopify, solo Chile)
ENVIO_GRATIS_DESDE = 30000
COSTO_ENVIO = 4000          # tarifa "Estándar" de la tienda para Chile
RAICES_ENVIO = ("envi", "despach", "delivery", "flete")

# Evento cumpleaños: categorías de mejor a peor regalo (las primeras no dependen de la medida de la cama).
PRIORIDAD_REGALO = ["Mantas", "Cojines", "Pieceras", "Plumones", "Cubrecamas", "Sábanas"]
RAZON_REGALO = {
    "Mantas": "sirve en cualquier cama o sillón, así que no necesitas saber la medida de su cama.",
    "Cojines": "decoran cualquier espacio y no dependen del tamaño de la cama.",
    "Pieceras": "dan un toque decorativo y quedan bien en cualquier cama.",
    "Plumones": "es un regalo abrigador y especial (confirma la medida de su cama).",
    "Cubrecamas": "renueva todo el dormitorio (confirma la medida de su cama).",
    "Sábanas": "son un regalo práctico para el día a día (confirma la medida de su cama).",
}
# Formas de pedir un regalo. Raíces: cumpleaños (y errores comunes), regalar, sorpresa, festejar…
RAICES_REGALO = ("cumpl", "complea", "cumpea", "cunpl", "kumpl", "regal", "obsequi", "sorpre", "festej",
                 "celebr", "agasaj", "onomastic", "birthday", "bday", "hbd")
# Frases que piden un regalo sin decir "cumpleaños" ("¿qué le compro?").
FRASES_REGALO = ("que le compro", "que le compramos", "que le regalo", "que le doy", "que le damos",
                 "que le puedo", "que le podemos", "que le podria", "que le llevo", "que le llevamos",
                 "que comprarle", "que darle", "que llevarle", "comprarle algo", "darle algo", "llevarle algo",
                 "un detalle", "un detallito", "un presente", "algo especial para", "su santo", "el santo de",
                 "mi santo")
# Frases que describen los gustos de OTRA persona: inician el evento, o dentro de él son un dato más.
FRASES_GUSTO = ("le gusta", "le gustan", "le encanta", "le encantan", "es fan", "es hincha",
                "su color favorito")
# Para quién es ("para mi mamá") → se usa en el título de la recomendación.
DESTINATARIOS = {"mama": "tu mamá", "papa": "tu papá", "madre": "tu madre", "padre": "tu padre",
                 "hermana": "tu hermana", "hermano": "tu hermano", "abuela": "tu abuela", "abuelo": "tu abuelo",
                 "tia": "tu tía", "tio": "tu tío", "prima": "tu prima", "primo": "tu primo",
                 "amiga": "tu amiga", "amigo": "tu amigo", "polola": "tu polola", "pololo": "tu pololo",
                 "novia": "tu novia", "novio": "tu novio", "pareja": "tu pareja", "esposa": "tu esposa",
                 "esposo": "tu esposo", "hija": "tu hija", "hijo": "tu hijo", "sobrina": "tu sobrina",
                 "sobrino": "tu sobrino", "suegra": "tu suegra", "suegro": "tu suegro", "jefa": "tu jefa",
                 "jefe": "tu jefe", "profe": "tu profe", "companera": "tu compañera",
                 "companero": "tu compañero", "vecina": "tu vecina", "vecino": "tu vecino"}
# Gustos descritos de forma general → colores o diseños de la tienda.
GRUPOS_GUSTOS = {"pastel": ["lavanda", "rosa", "salvia", "crema"], "pastele": ["lavanda", "rosa", "salvia", "crema"],
                 "oscuro": ["negra", "marino", "burdeos", "petroleo", "profundo", "chocolate"],
                 "tierra": ["terracota", "mostaza", "arena", "oliva", "chocolate", "musgo"],
                 "calido": ["terracota", "mostaza", "coral", "naranja"],
                 "neutro": ["blanco", "gris", "beige", "crema", "arena"]}
ETIQUETA_GRUPO = {"pastel": "tonos pastel", "pastele": "tonos pastel", "oscuro": "tonos oscuros",
                  "tierra": "tonos tierra", "calido": "tonos cálidos", "neutro": "tonos neutros"}
PALABRAS_OTRA = {"otra", "otro", "siguiente", "diferente", "distinta", "distinto"}
FRASES_OTRA = ("algo mas", "mas opciones", "no me convence", "no creo que le guste", "no le va a gustar",
               "no me gusta", "no le gusta", "no se si le guste")
PALABRAS_SI_REGALO = {"si", "dale", "ok", "perfecto", "listo", "bueno", "ese", "esa", "quiero", "sirve",
                      "gusta", "encanta", "claro"}
FRASES_SIN_PRESUPUESTO = ("no se", "no tengo idea", "cualquier", "lo que sea", "da igual", "no importa",
                          "no estoy segur", "sorprendeme")
# Respuestas a "¿De qué color?" cuando al cliente le da lo mismo.
FRASES_SIN_COLOR = ("sin preferencia", "cualquier", "cualquiera", "da igual", "da lo mismo", "no importa", "no se",
                    "el que sea", "lo que sea", "ninguno en especial", "ninguno en particular", "me da igual",
                    "todos", "todas", "sorprendeme")
PRESUPUESTO_REFERENCIA = 20000
PREGUNTA_REGALO = "¿Lo agrego al carrito o prefieres otra recomendación?"
UMBRAL_ULTIMAS_UNIDADES = 3

# Tamaños de cama: sábanas, plumones, pieceras y cubrecamas tienen precio y stock POR tamaño
# (campo "tallas" de productos.json). Mantas y cojines no tienen tamaño.
TALLAS = ["1,5 plazas", "2 plazas", "King", "Super King"]
PREGUNTA_TALLA = "¿Para qué tamaño de cama? 1,5 plazas, 2 plazas, King o Super King."
# Formas de decir cada tamaño (texto normalizado, con espacios a los lados), en el orden en que se revisan.
# El tercer valor es una nota cuando el cliente nombra un tamaño que NO vendemos (1 plaza, queen):
# se le asigna el más cercano que sí le sirve (uno que cubra su cama) y se le explica.
FORMAS_TALLA = [("Super King", (" super king ", " superking ", " super kin "), None),
                ("King", (" queen ", " quin ", " 2 plazas y media ", " dos plazas y media ", " 2 5 plaza"),
                 "No tenemos Queen ni 2 plazas y media (160 cm): para esa cama te sirve King (180 × 200 cm)."),
                ("King", (" king ", " kin "), None),
                ("1,5 plazas", (" 1 5 plaza", " 1 5 ", " plaza y media ", " plaza y medio ", " una plaza y media "), None),
                ("1,5 plazas", (" 1 plaza ", " una plaza ", " individual ", " single "),
                 "No tenemos 1 plaza: para una cama de 1 plaza (90 cm) te sirve 1,5 plazas (105 × 200 cm)."),
                ("2 plazas", (" 2 plaza", " dos plaza", " matrimonial "), None)]
MEDIDA_TALLA = {"1,5 plazas": "105 × 200 cm", "2 plazas": "150 × 200 cm", "King": "180 × 200 cm",
                "Super King": "200 × 200 cm"}
# "cama de 140": el tamaño más chico cuyo ancho cubre la cama
ANCHO_TALLA = [(105, "1,5 plazas"), (150, "2 plazas"), (180, "King"), (200, "Super King")]
FRASES_REEMPLAZO = (" en vez de ", " en lugar de ")
NUMEROS_PALABRA = {"uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5}

# Orden en que se "viste" una cama: se usa para armar sugerencias.
ORDEN_CATEGORIAS = ["Sábanas", "Plumones", "Cubrecamas", "Mantas", "Cojines", "Pieceras"]

# Palabras (ya normalizadas y en singular) que identifican cada categoría.
PALABRAS_CATEGORIA = {
    "Sábanas": {"sabana"},
    "Plumones": {"plumon", "edredon", "cobertor", "duvet", "acolchado", "nordico"},
    "Cubrecamas": {"cubrecama", "colcha", "quilt"},
    "Mantas": {"manta", "frazada", "cobija", "plaid"},
    "Cojines": {"cojin", "almohadon"},
    "Pieceras": {"piecera"},
}

# --- Interacciones generales -------------------------------------------------------
# Despedidas además de "chao / adiós / salir"
PALABRAS_DESPEDIDA = {"salir", "adio", "chao", "chau", "bye"}
FRASES_DESPEDIDA = ("hasta luego", "hasta pronto", "hasta la proxima", "nos vemos", "eso seria todo", "eso es todo",
                    "seria todo", "nada mas", "no necesito nada mas", "me retiro", "me voy")
# Qué vende la tienda
FRASES_CATALOGO = ("que venden", "que productos", "que tienen", "que ofrecen", "que hay", "que cosas venden",
                   "que articulos", "que tipo de producto", "que tipos de producto", "que puedo comprar", "que se vende",
                   "ver productos", "ver todo", "todos los productos", "mostrar productos", "muestrame los productos",
                   "muestrame todo", "que hay en la tienda", "que venden aqui")
RAICES_RECOMENDAR = ("recomi", "recomend", "sugier", "sugerenc", "aconsej")
RAICES_DESTACADOS = ("destacad", "popular", "vendid", "favorit")
FRASES_DESTACADOS = ("lo mas vendido", "mas vendidos", "lo mejor", "los mejores", "lo mas pedido")
PALABRAS_OFERTA = {"oferta", "rebaja", "liquidacion", "sale", "promo", "black", "cyber"}
# Productos que la tienda NO vende (palabra ya en singular → cómo se nombra)
NO_VENDEMOS = {"almohada": "almohadas", "toalla": "toallas", "colchon": "colchones", "cortina": "cortinas",
               "alfombra": "alfombras", "pijama": "pijamas", "protectore": "protectores de colchón",
               "protector": "protectores de colchón", "cubrecolchon": "cubrecolchones", "mantele": "manteles",
               "mantel": "manteles", "bata": "batas"}
# Comprar y pagar
PALABRAS_PAGAR = {"pagar", "pago", "checkout", "finalizar", "comprar", "compro"}
FRASES_PAGAR = ("ir a pagar", "quiero pagar", "como pago", "como compro", "como comprar", "como hago la compra",
                "como puedo comprar", "finalizar compra", "finalizar la compra", "terminar la compra", "terminar compra",
                "cerrar la compra", "proceder al pago", "pasar a pagar", "realizar el pago", "hacer el pago",
                "listo para pagar", "quiero comprar")
PALABRAS_MEDIO_PAGO = {"tarjeta", "transferencia", "debito", "credito", "webpay", "efectivo", "cuota", "paypal",
                       "mercadopago"}
MEDIOS_PAGO = ("El pago se hace en el checkout seguro de la tienda (Shopify): ahí ingresas tu dirección de envío y "
               "eliges el medio de pago disponible. El chatbot no recibe ni guarda datos de tarjetas.")
# Editar el carrito
RAICES_QUITAR = ("quit", "elimin", "borr", "saca")
FRASES_VACIAR = ("empezar de nuevo", "limpiar el carrito", "limpia el carrito", "borrar todo", "borra todo")
RAICES_CAMBIAR = ("cambi", "modific", "actualiz")
FRASES_CAMBIAR_CANTIDAD = ("en vez de", "en lugar de", "solo quiero", "quiero solo", "mejor")
# Material, cuidados y medidas
PALABRAS_MATERIAL = {"material", "tela", "algodon", "poliester", "microfibra", "composicion", "hilo", "relleno",
                     "fabricado", "fabricada", "textura"}
FRASES_MATERIAL = ("de que esta hecho", "de que esta hecha", "de que estan hechos", "de que estan hechas", "de que son")
PALABRAS_LAVADO = {"lava", "lavar", "lavarlo", "lavarla", "lavarlos", "lavarlas", "lavarse", "lavan", "lavo", "laven",
                   "cuidado", "cuidar", "cuida", "planchar", "plancha", "secadora", "secar", "blanqueador", "cloro",
                   "mantencion"}
PALABRAS_MEDIDA = {"medida", "mide", "miden", "dimension", "dimensione", "largo", "ancho", "cm", "centimetro", "tamano"}

# QUÉ productos sirven en cada temporada lo deciden las ETIQUETAS de Shopify
# (temporada-invierno, temporada-otono, ...), guardadas en el campo "temporadas"
# de productos.json.
# Esta tabla solo define el ORDEN en que se recorren las categorías al armar
# una sugerencia (primero lo más útil para la estación). Las categorías sin
# productos etiquetados para esa temporada simplemente se saltan.
PRIORIDAD_TEMPORADA = {
    "invierno": ["Plumones", "Mantas", "Sábanas", "Pieceras", "Cojines", "Cubrecamas"],
    "otono": ["Mantas", "Plumones", "Sábanas", "Cubrecamas", "Pieceras", "Cojines"],
    "primavera": ["Cubrecamas", "Sábanas", "Pieceras", "Cojines", "Mantas", "Plumones"],
    "verano": ["Cubrecamas", "Sábanas", "Pieceras", "Cojines", "Mantas", "Plumones"],
}
NOMBRE_TEMPORADA = {"invierno": "invierno", "otono": "otoño", "primavera": "primavera", "verano": "verano"}
PALABRAS_TEMPORADA = {
    "invierno": "invierno", "frio": "invierno", "helada": "invierno",
    "otono": "otono",
    "primavera": "primavera",
    "verano": "verano", "calor": "verano", "caluroso": "verano",
}

# Palabras sin valor para identificar un producto.
PALABRAS_VACIAS = {"de", "del", "la", "el", "los", "las", "y", "a", "color", "juego",
                   "estilo", "con", "en", "para", "un", "una", "que", "me", "mi", "tu"}

# Sinónimos que se unifican antes de comparar.
SINONIMOS = {"azules": "azul", "grises": "gris", "marrones": "chocolate", "negro": "negra", "morado": "purpura", "morada": "purpura",
             "burdeo": "burdeos", "cafe": "chocolate", "marron": "chocolate",
             "rosado": "rosa", "rosada": "rosa", "blanca": "blanco",
             "amarillo": "mostaza", "amarilla": "mostaza", "celeste": "azul", "rojo": "burdeos", "roja": "burdeos"}

# --- Conexión con Shopify (opcional) ------------------------------------------------
# El token se pide con el "client credentials grant" (app del Dev Dashboard de Shopify) y dura 24 horas.
# El stock en vivo se consulta como máximo una vez por minuto. Sin credenciales (o si falla) se usan
# datos/productos.json y datos/clientes_prueba.json.
VERSION_API = "2026-10"
SEGUNDOS_ENTRE_CONSULTAS_STOCK = 60
CONSULTA_CLIENTE = (
    "query($correo: String!, $q: String!) { "
    "customerByIdentifier(identifier: {emailAddress: $correo}) { numberOfOrders } "
    "orders(first: 1, query: $q) { nodes { id } } }"
)
CONSULTA_STOCK = (
    "query($despues: String) { productVariants(first: 250, after: $despues, "
    "query: \"product_status:active\") { nodes { legacyResourceId inventoryQuantity } "
    "pageInfo { hasNextPage endCursor } } }"
)

# --- Textos fijos de las respuestas -------------------------------------------------
AYUDA = (
    "Puedo ayudarte con:\n"
    "  • Consultar un producto: \"¿cuánto cuesta el plumón coral?\", \"plumón gris en King\"\n"
    "  • Buscar: \"¿qué cojines tienen?\", \"algo azul bajo $12.000\"\n"
    "  • Recomendar por presupuesto: \"tengo $40.000\"\n"
    "  • Recomendar por temporada: \"¿qué me sirve para el invierno?\"\n"
    "  • Regalo de cumpleaños: \"busco un regalo de cumpleaños, le gusta el azul\"\n"
    "  • Envío: \"¿cuánto cuesta el envío?\" (gratis desde $30.000)\n"
    "  • Promoción de primera compra: \"mi correo es nombre@correo.cl\", \"canjear descuento\"\n"
    "  • Carrito: \"agrégalo\", \"agrega la sugerencia\", \"quita la manta\", \"cambia el plumón a King\",\n"
    "    \"deja 2 mantas\", \"vacía el carrito\", \"¿cuánto llevo?\"\n"
    "  • Comprar: \"ir a pagar\", \"¿qué medios de pago aceptan?\"\n"
    "  • La tienda: \"¿qué venden?\", \"¿qué me recomiendas?\", \"¿tienen ofertas?\"\n"
    "  • Material y cuidados: \"¿de qué material es el plumón?\", \"¿cómo se lava la manta?\", \"¿cuánto mide?\"\n"
    "  • Tamaño de cama: \"mi cama es de 140\", \"King\", \"queen\"\n"
    "Escribe \"salir\" para terminar."
)

GARANTIA = (
    "Si tu producto llegó con una falla de fabricación (costuras abiertas, roturas, manchas o "
    "decoloración de origen, medidas distintas a las informadas o relleno mal distribuido), "
    "tienes garantía legal de 6 meses desde que lo recibiste. Puedes elegir cambio, reparación "
    "o devolución del dinero.\n"
    "Cómo hacerlo:\n"
    f"  • Escríbenos en Contacto ({URL_CONTACTO}) con tu número de pedido y fotos de la falla.\n"
    "  • Te respondemos en 3 días hábiles.\n"
    "  • Si es una falla de fabricación, nosotros pagamos el envío del producto y del reemplazo.\n"
    f"Política completa: {URL_POLITICA}"
)

RETRACTO = (
    "Si cambiaste de opinión, tienes 10 días desde que recibiste tu pedido para devolverlo sin dar "
    "explicaciones. El producto debe estar sin daños y con su envase en buen estado.\n"
    "  • El envío de la devolución es de cargo del cliente.\n"
    "  • Te devolvemos el dinero en 5 días hábiles desde que recibimos el producto.\n"
    "Si el producto tiene una falla de fabricación, usa la garantía: ahí nosotros pagamos el envío.\n"
    f"Política completa: {URL_POLITICA}"
)

# Raíces de palabras (texto ya normalizado) para detectar estos temas.
RAICES_FALLA = ("falla", "defect", "rot", "costura", "descos", "mancha", "danad", "malo", "mala",
                "decolor", "destenid", "garantia")
RAICES_RETRACTO = ("devol", "devuelv", "retract", "arrepent", "reembols", "cambio", "cambiar")

FUERA_DE_TEMA = ("Solo puedo ayudarte con los productos de Objetual Diseño: "
                 "precios, stock, recomendaciones, promociones y tu carrito. "
                 "Escribe \"ayuda\" para ver ejemplos.")

GUIA_TALLAS = ["Tamaños de cama (sábanas, plumones, pieceras y cubrecamas):",
               "  • 1,5 plazas: 105 × 200 cm (cama de 1 o 1,5 plazas)",
               "  • 2 plazas: 150 × 200 cm (cama de 2 plazas o matrimonial)",
               "  • King: 180 × 200 cm (cama King, Queen o 2 plazas y media)",
               "  • Super King: 200 × 200 cm",
               "Mantas: 130 × 170 cm · Cojines: 45 × 45 cm.",
               "Si me dices el ancho de tu cama (por ejemplo, \"mi cama es de 140\"), te digo cuál te sirve."]

PREGUNTA_SOBRE_PRESUPUESTO = "¿Lo agrego igual o prefieres otra recomendación?"


# ===========================================================================
# ETAPA 2 · PRODUCTOS: texto, mensaje, productos, catálogo y datos de la tienda
# ===========================================================================

class Texto:
    """Herramientas de texto. No guardan estado (por eso son @staticmethod): reciben un texto y devuelven otro."""

    @staticmethod
    def quitar_tildes(texto):
        descompuesto = unicodedata.normalize("NFD", texto)
        return "".join(c for c in descompuesto if unicodedata.category(c) != "Mn")

    @staticmethod
    def a_singular(palabra):
        """Reduce plurales simples: cojines→cojin, sabanas→sabana, negras→negra."""
        if palabra in ("gris", "denim", "mas", "tres", "lucas"):
            return palabra
        if palabra.endswith("nes") and len(palabra) > 5:
            return palabra[:-2]
        if palabra.endswith("s") and len(palabra) > 4:
            return palabra[:-1]
        return palabra

    @staticmethod
    def normalizar(texto):
        """'¿Tienen SÁBANAS negras?' → 'tienen sabanas negras'."""
        texto = Texto.quitar_tildes(texto.lower())
        texto = re.sub(r"[^a-z0-9ñ ]+", " ", texto.replace("ñ", "n"))
        return re.sub(r"\s+", " ", texto).strip()

    @staticmethod
    def palabras_clave(texto_normalizado):
        """Convierte un texto normalizado en un conjunto de palabras comparables."""
        resultado = set()
        for palabra in texto_normalizado.split():
            palabra = SINONIMOS.get(palabra, palabra)
            palabra = Texto.a_singular(palabra)
            palabra = SINONIMOS.get(palabra, palabra)
            if palabra not in PALABRAS_VACIAS:
                resultado.add(palabra)
        return resultado

    @staticmethod
    def tiene_frase(texto_normalizado, frases):
        """Busca frases completas (no pedazos de palabra: "es fan" no calza con "es fantástico")."""
        return any(f" {frase} " in f" {texto_normalizado} " for frase in frases)

    @staticmethod
    def empieza_con(claves, prefijos):
        return any(palabra.startswith(prefijo) for palabra in claves for prefijo in prefijos)

    @staticmethod
    def pesos(monto):
        """21990 → '$21.990'."""
        return "$" + f"{monto:,}".replace(",", ".")


class Mensaje:
    """Lo que escribió el cliente, interpretado UNA sola vez: el texto normalizado (sin el correo), sus
    palabras clave y los datos que trae (monto, correo, tamaño de cama, temporada, categoría, destinatario).
    Los demás objetos solo le preguntan: mensaje.monto, mensaje.talla, mensaje.cantidad()…"""

    def __init__(self, original):
        self.original = original
        self.texto = Texto.normalizar(self.sin_correo(original))   # el correo se lee aparte
        self.claves = Texto.palabras_clave(self.texto)
        self.correo = self.extraer_correo(original)
        self.monto = self.extraer_monto(original)
        # "en vez de King, 2 plazas" → 2 plazas. La nota explica un tamaño que no vendemos (queen, 1 plaza…)
        self.talla, self.nota_talla = self.buscar_talla(self.quitar_reemplazo(self.texto))
        self.temporada = self.extraer_temporada(self.texto)
        self.categoria = self.extraer_categoria(self.claves)
        self.destinatario = self.extraer_destinatario(self.texto)

    def esta_vacio(self):
        return not Texto.normalizar(self.original)

    def tiene_frase(self, frases):
        return Texto.tiene_frase(self.texto, frases)

    def empieza_con(self, prefijos):
        return Texto.empieza_con(self.claves, prefijos)

    def cantidad_explicita(self):
        """Número que el cliente escribió ("2", "tres") o None si no dijo ninguno."""
        for palabra in self.quitar_talla(self.quitar_reemplazo(self.texto)).split():
            if palabra.isdigit() and 0 < int(palabra) < 100:
                return int(palabra)
            if palabra in NUMEROS_PALABRA:
                return NUMEROS_PALABRA[palabra]
        return None

    def cantidad(self):
        """La cantidad pedida; si no dijo ninguna, 1."""
        cantidad = self.cantidad_explicita()
        return cantidad if cantidad is not None else 1

    def tipos_de_ficha(self):
        """Qué pregunta sobre el producto: material, cuidados y/o medidas (puede ser más de una)."""
        tipos = []
        if self.claves & PALABRAS_MATERIAL or self.tiene_frase(FRASES_MATERIAL):
            tipos.append("material")
        if self.claves & PALABRAS_LAVADO or self.empieza_con(("lavad",)):
            tipos.append("cuidados")
        if (self.claves & PALABRAS_MEDIDA or "cuanto mide" in self.texto) and self.ancho_de_cama(self.texto) is None:
            tipos.append("medidas")
        return tipos

    # --- Extracción de datos: reglas que no dependen de un mensaje en particular (@staticmethod) ---

    @staticmethod
    def a_entero(numero_texto):
        return int(numero_texto.replace(".", "").replace(" ", ""))

    @staticmethod
    def extraer_monto(texto):
        """Reconoce '$40.000', '40000', '40 lucas', '40 mil', '40k'. Devuelve int o None."""
        t = texto.lower()
        m = re.search(r"(\d+)\s*(lucas?|mil|k)\b", t)
        if m:
            return int(m.group(1)) * 1000
        m = re.search(r"\$\s*(\d{1,3}(?:\.\d{3})+|\d+)", t)
        if m:
            return Mensaje.a_entero(m.group(1))
        m = re.search(r"\b(\d{1,3}(?:\.\d{3})+|\d{4,})\b", t)
        if m:
            return Mensaje.a_entero(m.group(1))
        return None

    @staticmethod
    def extraer_correo(texto):
        m = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", texto.lower())
        return m.group(0) if m else None

    @staticmethod
    def sin_correo(texto):
        """Quita los correos del mensaje para que sus palabras no se confundan con intenciones
        (por ejemplo, "canje" dentro de "cliente.canjeado@prueba.cl")."""
        return re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", " ", texto)

    @staticmethod
    def ancho_de_cama(texto_normalizado):
        """'cama de 140' o '140 cm' → 140. Solo números de 70 a 230 y solo si se habla de cama o cm."""
        palabras = texto_normalizado.split()
        if "cama" not in palabras and "cm" not in palabras:
            return None
        for palabra in palabras:
            if palabra.isdigit() and 70 <= int(palabra) <= 230:
                return int(palabra)
        return None

    @staticmethod
    def buscar_talla(texto_normalizado):
        """Devuelve (tamaño, nota). La nota explica cuando el cliente pidió un tamaño que no vendemos."""
        texto = f" {texto_normalizado} "
        for talla, formas, nota in FORMAS_TALLA:
            for forma in formas:
                if forma in texto:
                    return talla, nota
        ancho = Mensaje.ancho_de_cama(texto_normalizado)
        if ancho is not None:
            for limite, talla in ANCHO_TALLA:
                if ancho <= limite:
                    return talla, f"Para una cama de {ancho} cm te sirve {talla} ({MEDIDA_TALLA[talla]})."
            return "Super King", f"Para una cama de {ancho} cm te sirve nuestro tamaño más grande: Super King (200 × 200 cm)."
        return None, None

    @staticmethod
    def quitar_reemplazo(texto_normalizado):
        """'en vez de King quiero 2 plazas' → 'quiero 2 plazas': borra lo que el cliente está reemplazando
        (un tamaño o un número), para no confundirlo con lo nuevo que pide."""
        texto = f" {texto_normalizado} "
        for frase in FRASES_REEMPLAZO:
            posicion = texto.find(frase)
            if posicion == -1:
                continue
            resto = texto[posicion + len(frase) - 1:]
            borrado = False
            for _, formas, _ in FORMAS_TALLA:
                for forma in formas:
                    if not borrado and resto.startswith(forma):
                        texto = texto[:posicion] + " " + resto[len(forma):]
                        borrado = True
            palabras = resto.split()
            if not borrado and palabras and (palabras[0].isdigit() or palabras[0] in NUMEROS_PALABRA):
                texto = texto[:posicion] + " " + " ".join(palabras[1:]) + " "
        return " ".join(texto.split())

    @staticmethod
    def quitar_talla(texto_normalizado):
        """Borra el tamaño del texto, para que el "2" de "2 plazas" o el "90" de "cama de 90" no se lean
        como cantidad."""
        texto = f" {texto_normalizado} "
        for _, formas, _ in FORMAS_TALLA:
            for forma in formas:
                texto = texto.replace(forma, " ")
        palabras = texto.split()
        if Mensaje.ancho_de_cama(texto_normalizado) is not None:
            palabras = [p for p in palabras if not (p.isdigit() and 70 <= int(p) <= 230)]
        return " ".join(palabras)

    @staticmethod
    def extraer_temporada(texto_normalizado):
        """Primera temporada mencionada en el mensaje, en el orden en que aparece."""
        for palabra in texto_normalizado.split():
            palabra = Texto.a_singular(SINONIMOS.get(palabra, palabra))
            if palabra in PALABRAS_TEMPORADA:
                return PALABRAS_TEMPORADA[palabra]
        return None

    @staticmethod
    def extraer_categoria(claves):
        for categoria in ORDEN_CATEGORIAS:
            if claves & PALABRAS_CATEGORIA[categoria]:
                return categoria
        return None

    @staticmethod
    def extraer_destinatario(texto_normalizado):
        """'para mi mamá' → 'tu mamá'. Solo cuenta si va después de "mi"."""
        palabras = texto_normalizado.split()
        for i in range(1, len(palabras)):
            if palabras[i - 1] == "mi" and palabras[i] in DESTINATARIOS:
                return DESTINATARIOS[palabras[i]]
        return None


class Variante:
    """Un tamaño de cama de un producto: su medida, precio, stock e ID de variante en Shopify."""

    def __init__(self, datos):
        self.talla = datos["talla"]
        self.medida = datos["medida"]
        self.precio = datos["precio"]
        self.stock = datos["stock"]
        self.variante_id = datos["variante_id"]

    def tiene_stock(self):
        return self.stock > 0

    def actualizar_stock(self, stock_en_vivo):
        """Una variante que ya no aparece en Shopify (borrada o en borrador) queda en 0: no se puede comprar."""
        self.stock = stock_en_vivo.get(self.variante_id, 0)


class Producto:
    """Producto SIN tamaños de cama (mantas y cojines): un solo precio, un solo stock y una sola variante.

    Regla general (polimorfismo): precio_de(talla), stock_de(talla)… funcionan para CUALQUIER producto.
    Este no tiene variantes, así que siempre usa su precio y su stock; ProductoConTallas redefine
    variante() y los textos para usar los de cada tamaño."""

    def __init__(self, datos):
        self.nombre = datos["nombre"]
        self.handle = datos["handle"]
        self.categoria = datos["categoria"]
        self.precio = datos["precio"]                # con tamaños: el precio "desde" (el más barato)
        self.stock = datos["stock"]                  # con tamaños: el stock total
        self.descripcion = datos["descripcion"]
        self.url = datos["url"]
        self.temporadas = list(datos["temporadas"])
        self.imagen = datos.get("imagen", "")
        self.variante_id = datos["variante_id"]
        self.destacado = datos.get("destacado", False)
        self.nombre_normalizado = Texto.normalizar(self.nombre)
        self.claves = Texto.palabras_clave(self.nombre_normalizado)

    @staticmethod
    def desde_datos(datos):
        """Fábrica: crea la clase que corresponde según si el producto tiene tamaños de cama."""
        if datos.get("tallas"):
            return ProductoConTallas(datos)
        return Producto(datos)

    @property
    def tiene_tallas(self):
        return False

    @property
    def variantes(self):
        return ()

    def variante(self, talla):
        """Datos del tamaño pedido; un producto sin tamaños no tiene variantes."""
        return None

    def talla_para(self, talla):
        """Los productos sin tamaños (mantas, cojines) nunca guardan tamaño."""
        return None

    def precio_de(self, talla=None):
        v = self.variante(talla)
        return v.precio if v else self.precio

    def stock_de(self, talla=None):
        v = self.variante(talla)
        return v.stock if v else self.stock

    def variante_id_de(self, talla=None):
        v = self.variante(talla)
        return v.variante_id if v else self.variante_id

    def nombre_item(self, talla=None):
        """'Plumón Color Gris (King)' o solo el nombre si no tiene tamaño elegido."""
        talla = self.talla_para(talla)
        return f"{self.nombre} ({talla})" if talla else self.nombre

    def texto_precio(self, talla=None):
        return Texto.pesos(self.precio_de(talla))

    def texto_stock(self, talla=None):
        stock = self.stock_de(talla)
        if stock == 0:
            return "agotado"
        if stock == 1:
            return "¡última unidad!"
        if stock <= UMBRAL_ULTIMAS_UNIDADES:
            return f"¡últimas {stock} unidades!"
        return f"{stock} disponibles"

    def orden_precio(self, talla=None):
        """Criterio de orden común: precio ascendente; empate → nombre normalizado (a-z)."""
        return self.precio_de(talla), self.nombre_normalizado

    def lineas_tallas(self):
        return []

    def lineas_detalle(self, talla=None):
        """Ficha del producto: título, precio, stock, descripción y enlace."""
        return [f"{self._titulo(talla)} — {Texto.pesos(self.precio_de(talla))} — {self.texto_stock(talla)}",
                f"  {self.descripcion}",
                f"  Ver en la tienda: {self.url}"]

    def _titulo(self, talla):
        return self.nombre

    def es_de_temporada(self, temporada):
        return temporada in self.temporadas

    def tiene_todos(self, gustos):
        return all(g in self.claves for g in gustos)

    def tiene_alguno(self, gustos):
        return any(g in self.claves for g in gustos)

    def actualizar_stock(self, stock_en_vivo):
        self.stock = stock_en_vivo.get(self.variante_id, 0)


class ProductoConTallas(Producto):
    """Producto CON tamaños de cama (sábanas, plumones, pieceras y cubrecamas): precio y stock POR tamaño.
    Si se conoce el tamaño usa el de ESE tamaño; si no, el precio "desde" (el más barato) y el stock total."""

    def __init__(self, datos):
        super().__init__(datos)
        self._variantes = [Variante(v) for v in datos["tallas"]]

    @property
    def tiene_tallas(self):
        return True

    @property
    def variantes(self):
        return tuple(self._variantes)

    def variante(self, talla):
        for v in self._variantes:
            if v.talla == talla:
                return v
        return None

    def talla_para(self, talla):
        return talla

    def texto_precio(self, talla=None):
        """'$21.990' para un tamaño conocido; 'desde $14.990' si aún no se sabe el tamaño."""
        if not talla:
            return "desde " + Texto.pesos(self.precio)
        return super().texto_precio(talla)

    def texto_stock(self, talla=None):
        if not talla:                                   # sin tamaño elegido: cuántos tamaños tienen stock
            con_stock = len([v for v in self._variantes if v.tiene_stock()])
            if con_stock == 0:
                return "agotado"
            if con_stock == len(self._variantes):
                return "disponible en todos los tamaños"
            return f"disponible en {con_stock} de {len(self._variantes)} tamaños"
        return super().texto_stock(talla)

    def lineas_tallas(self):
        """Una línea por tamaño con su precio y su stock (así se ve qué tamaño está agotado)."""
        return [f"  • {v.talla} ({v.medida}) — {Texto.pesos(v.precio)} — {self.texto_stock(v.talla)}"
                for v in self._variantes]

    def lineas_detalle(self, talla=None):
        """Sin tamaño: la tabla de tamaños con el stock de cada uno. Con tamaño: la ficha de ese tamaño."""
        if not talla:
            lineas = [f"{self.nombre} — {self.texto_precio(None)}",
                      f"  {self.descripcion}",
                      f"  Ver en la tienda: {self.url}",
                      "  Tamaños:"]
            lineas.extend("  " + linea for linea in self.lineas_tallas())
            return lineas
        return super().lineas_detalle(talla)

    def _titulo(self, talla):
        return f"{self.nombre} ({talla}, {self.variante(talla).medida})"

    def actualizar_stock(self, stock_en_vivo):
        for v in self._variantes:
            v.actualizar_stock(stock_en_vivo)
        self.stock = sum(v.stock for v in self._variantes)


class Categoria:
    """Una categoría de la tienda con sus textos de material, cuidados y medidas (de categorias.json)."""

    def __init__(self, nombre, datos):
        self.nombre = nombre
        self.coleccion = datos.get("coleccion", "")
        self.material = datos["material"]
        self.cuidados = datos["cuidados"]
        self.medidas = datos["medidas"]

    def texto(self, tipo):
        """Texto de 'material' o de 'cuidados'."""
        return self.material if tipo == "material" else self.cuidados

    def detalle_catalogo(self):
        """Lo que se muestra entre paréntesis en "¿qué venden?"."""
        return f"{self.medidas.split(' (')[0]}" if self.medidas else "4 tamaños de cama"

    def lineas_ficha(self, tipo, titulo, talla):
        """Una respuesta de material ("material"), cuidados ("cuidados") o medidas ("medidas")."""
        if tipo == "material":
            return [f"Material de {titulo}: {self.material}"]
        if tipo == "cuidados":
            return [f"Cuidados de lavado de {titulo}: {self.cuidados}"]
        if self.medidas:
            return [f"Medidas de {titulo}: {self.medidas}."]
        if talla:
            return [f"Medidas de {titulo} en {talla}: {MEDIDA_TALLA[talla]}."]
        return [f"Medidas de {titulo}:"] + [f"  • {t}: {MEDIDA_TALLA[t]}" for t in TALLAS]


class ConexionShopify:
    """Conexión (opcional) con la API de Shopify: clientes y stock en vivo. Guarda el token y la hora de la
    próxima consulta de stock como ATRIBUTOS (en chatbot.py eran diccionarios globales: _TOKEN y _STOCK)."""

    def __init__(self):
        self._token = None
        self._token_vence = 0.0
        self._proxima_consulta_stock = 0.0
        self.fuente_stock = "productos.json"

    @staticmethod
    def credenciales():
        """Lee las credenciales desde variables de entorno (nunca escribirlas en el código)."""
        tienda = os.environ.get("SHOPIFY_TIENDA")          # ej: qk1nt0-pt.myshopify.com
        cliente_id = os.environ.get("SHOPIFY_CLIENT_ID")
        secreto = os.environ.get("SHOPIFY_CLIENT_SECRET")
        if tienda and cliente_id and secreto:
            return tienda, cliente_id, secreto
        return None

    def _obtener_token(self, tienda, cliente_id, secreto):
        """Intercambia client_id + client_secret por un token de acceso (válido 24 h) y lo recuerda."""
        if self._token and time.time() < self._token_vence - 60:
            return self._token
        cuerpo = urllib.parse.urlencode({"grant_type": "client_credentials",
                                         "client_id": cliente_id,
                                         "client_secret": secreto}).encode("utf-8")
        peticion = urllib.request.Request(
            f"https://{tienda}/admin/oauth/access_token", data=cuerpo,
            headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
        with urllib.request.urlopen(peticion, timeout=10) as respuesta:
            datos = json.load(respuesta)
        self._token = datos["access_token"]
        self._token_vence = time.time() + int(datos.get("expires_in", 3600))
        return self._token

    @staticmethod
    def _graphql(tienda, token, consulta):
        peticion = urllib.request.Request(
            f"https://{tienda}/admin/api/{VERSION_API}/graphql.json",
            data=json.dumps(consulta).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Shopify-Access-Token": token})
        with urllib.request.urlopen(peticion, timeout=10) as respuesta:
            return json.load(respuesta)

    def consultar_cliente(self, correo):
        """
        Consulta en vivo a Shopify, en UNA petición:
          1. cuántos pedidos tiene el cliente (búsqueda EXACTA por correo; si no existe → 0 pedidos);
          2. si ya tiene algún pedido con el código BIENVENIDA15 (el código es de un solo uso).
        Devuelve (pedidos, uso_codigo) o None si no hay credenciales o si la consulta falla.
        """
        credenciales = self.credenciales()
        if not credenciales:
            return None
        tienda, cliente_id, secreto = credenciales
        consulta = {
            "query": CONSULTA_CLIENTE,
            "variables": {"correo": correo,
                          "q": f'email:"{correo}" discount_code:{CODIGO_PRIMERA_COMPRA}'},
        }
        try:
            token = self._obtener_token(tienda, cliente_id, secreto)
            datos = self._graphql(tienda, token, consulta)
            cliente = datos["data"]["customerByIdentifier"]
            pedidos = int(cliente["numberOfOrders"]) if cliente else 0
            return pedidos, len(datos["data"]["orders"]["nodes"]) > 0
        except Exception as error:
            print(f"[aviso] No se pudo consultar Shopify ({error}); uso los clientes de prueba.")
            return None

    def _consultar_stock(self):
        """{id de variante: stock} de todas las variantes de productos activos, o None si no hay
        credenciales o la consulta falla. Recorre todas las páginas de resultados."""
        credenciales = self.credenciales()
        if not credenciales:
            return None
        tienda, cliente_id, secreto = credenciales
        try:
            token = self._obtener_token(tienda, cliente_id, secreto)
            stock, despues = {}, None
            while True:
                datos = self._graphql(tienda, token, {"query": CONSULTA_STOCK, "variables": {"despues": despues}})
                if datos.get("errors"):
                    raise RuntimeError(datos["errors"][0].get("message", "error de GraphQL"))
                conexion = datos["data"]["productVariants"]
                for nodo in conexion["nodes"]:
                    if nodo["inventoryQuantity"] is not None:      # None: Shopify no controla su stock
                        stock[str(nodo["legacyResourceId"])] = int(nodo["inventoryQuantity"])
                if not conexion["pageInfo"]["hasNextPage"]:
                    return stock
                despues = conexion["pageInfo"]["endCursor"]
        except Exception as error:
            print(f"[aviso] No se pudo leer el stock en vivo ({error}); uso el stock de productos.json.")
            return None

    def stock_en_vivo(self):
        """El stock actual de Shopify si pasó un minuto desde la última consulta; si no (o si falla), None."""
        if time.time() < self._proxima_consulta_stock:
            return None
        self._proxima_consulta_stock = time.time() + SEGUNDOS_ENTRE_CONSULTAS_STOCK
        stock = self._consultar_stock()
        if stock is not None:
            self.fuente_stock = "shopify"
        return stock


class Catalogo:
    """Los productos y las categorías de la tienda: buscar, filtrar, sugerir y describir."""

    def __init__(self, conexion):
        self._conexion = conexion
        with open(ARCHIVO_PRODUCTOS, encoding="utf-8") as archivo:
            self._productos = [Producto.desde_datos(datos) for datos in json.load(archivo)]
        with open(ARCHIVO_CATEGORIAS, encoding="utf-8") as archivo:
            self._categorias = {nombre: Categoria(nombre, datos) for nombre, datos in json.load(archivo).items()}
        # Palabras que nombran una categoría y vocabulario "distintivo" (colores y diseños de los productos)
        self._palabras_de_categoria = set().union(*PALABRAS_CATEGORIA.values())
        self._vocabulario = set().union(*(p.claves for p in self._productos)) - self._palabras_de_categoria

    @property
    def productos(self):
        return tuple(self._productos)

    def actualizar_stock(self):
        """Copia en los productos el stock actual de Shopify (por tamaño), si corresponde consultarlo."""
        en_vivo = self._conexion.stock_en_vivo()
        if en_vivo is None:
            return
        for producto in self._productos:
            producto.actualizar_stock(en_vivo)

    def buscar(self, mensaje):
        """
        Busca el producto que mejor coincide con las palabras del mensaje.
        Devuelve (producto, candidatos): producto si hay uno claro; si hay empate,
        producto=None y candidatos=lista de empatados.
        """
        distintivas = mensaje.claves - self._palabras_de_categoria
        mejor_puntaje = 0
        candidatos = []
        for producto in self._productos:
            puntaje = len(distintivas & producto.claves)
            if puntaje > mejor_puntaje:
                mejor_puntaje, candidatos = puntaje, [producto]
            elif puntaje == mejor_puntaje and puntaje > 0:
                candidatos.append(producto)
        if mejor_puntaje == 0:
            return None, []
        if mensaje.categoria:
            de_la_categoria = [p for p in candidatos if p.categoria == mensaje.categoria]
            if de_la_categoria:
                candidatos = de_la_categoria
        if len(candidatos) == 1:
            return candidatos[0], candidatos
        return None, candidatos

    def disponibles(self, categoria, temporada=None, talla=None):
        """Productos con stock (en el tamaño indicado) de una categoría y temporada, del más barato al más caro."""
        lista = [p for p in self._productos
                 if p.categoria == categoria and p.stock_de(talla) > 0
                 and (temporada is None or p.es_de_temporada(temporada))]
        return sorted(lista, key=lambda p: p.orden_precio(talla))

    def armar_sugerencia(self, presupuesto, temporada, talla):
        """
        REGLA: recorre las categorías en orden de prioridad (el de la temporada, o el orden general) y
        agrega el producto MÁS BARATO con stock en el tamaño de cama del cliente —y etiquetado para la
        temporada, si hay una— de cada categoría, siempre que quepa en lo que queda del presupuesto.
        Máximo un producto por categoría.
        """
        categorias = PRIORIDAD_TEMPORADA[temporada] if temporada else ORDEN_CATEGORIAS
        restante = presupuesto
        sugerencia = []
        for categoria in categorias:
            opciones = self.disponibles(categoria, temporada, talla)
            if opciones and opciones[0].precio_de(talla) <= restante:
                sugerencia.append(opciones[0])
                restante -= opciones[0].precio_de(talla)
        return sugerencia

    def buscar_sustituto(self, producto, talla):
        """
        REGLA DEL SUSTITUTO: entre los productos de la MISMA categoría que tienen stock en el MISMO
        tamaño de cama, el de precio más parecido (empate: por nombre).
        """
        opciones = [p for p in self._productos
                    if p.categoria == producto.categoria and p is not producto and p.stock_de(talla) > 0]
        if not opciones:
            return None
        referencia = producto.precio_de(talla)
        return sorted(opciones, key=lambda p: (abs(p.precio_de(talla) - referencia), p.nombre_normalizado))[0]

    def preferencias(self, mensaje):
        """Colores o diseños del mensaje, en orden. Devuelve (gustos, etiquetas): gustos son palabras de la
        tienda para buscar; etiquetas son lo que se le muestra al cliente ("tonos pastel")."""
        gustos, etiquetas = [], []
        for palabra in mensaje.texto.split():
            palabra = SINONIMOS.get(Texto.a_singular(SINONIMOS.get(palabra, palabra)),
                                    Texto.a_singular(SINONIMOS.get(palabra, palabra)))
            if palabra in GRUPOS_GUSTOS:
                gustos.extend(GRUPOS_GUSTOS[palabra])
                etiquetas.append(ETIQUETA_GRUPO[palabra])
            elif palabra in self._vocabulario:
                gustos.append(palabra)
                etiquetas.append(palabra)
        return gustos, etiquetas

    # --- Textos de respuesta sobre el catálogo ---

    @staticmethod
    def texto_ambiguo(candidatos, talla=None):
        lineas = ["Encontré varios productos, ¿cuál de estos?"]
        for p in sorted(candidatos, key=lambda p: p.orden_precio(talla))[:6]:
            lineas.append(f"  • {p.nombre} — {p.texto_precio(talla)}")
        return "\n".join(lineas)

    def texto_busqueda(self, mensaje, monto_maximo, talla=None):
        """Búsqueda por categoría, color y/o precio máximo."""
        colores = mensaje.claves & self._vocabulario
        resultado = []
        for p in self._productos:
            if mensaje.categoria and p.categoria != mensaje.categoria:
                continue
            if colores and not (colores & p.claves):
                continue
            if monto_maximo is not None and p.precio_de(talla) > monto_maximo:
                continue
            resultado.append(p)
        if not resultado:
            return "No encontré productos con esas características. Escribe \"ayuda\" para ver ejemplos."
        resultado.sort(key=lambda p: p.orden_precio(talla))
        en = f" (precios en {talla})" if talla and any(p.tiene_tallas for p in resultado) else ""
        lineas = [f"Encontré {len(resultado)} producto(s){en}:"]
        for p in resultado[:8]:
            lineas.append(f"  • {p.nombre} — {p.texto_precio(talla)} — {p.texto_stock(talla)}")
        if len(resultado) > 8:
            lineas.append(f"  ... y {len(resultado) - 8} más.")
        return "\n".join(lineas)

    def texto_temporada(self, temporada, talla=None):
        lineas = [f"Para {NOMBRE_TEMPORADA[temporada]} te recomiendo:"]
        for categoria in PRIORIDAD_TEMPORADA[temporada]:
            opciones = self.disponibles(categoria, temporada, talla)[:2]
            if opciones:
                nombres = ", ".join(f"{p.nombre} ({p.texto_precio(talla)})" for p in opciones)
                lineas.append(f"  • {categoria}: {nombres}")
        lineas.append("Si me dices tu presupuesto, te armo un carrito.")
        return "\n".join(lineas)

    def texto_catalogo(self):
        """"¿Qué venden?": las 6 categorías con cuántos productos hay y desde qué precio."""
        lineas = ["En Objetual Diseño vendemos ropa de cama y decoración para el hogar:"]
        for nombre in ORDEN_CATEGORIAS:
            de_la_categoria = [p for p in self._productos if p.categoria == nombre]
            desde = min(p.precio for p in de_la_categoria)
            detalle = self._categorias[nombre].detalle_catalogo()
            lineas.append(f"  • {nombre}: {len(de_la_categoria)} productos, desde {Texto.pesos(desde)} ({detalle})")
        lineas.append("Puedes preguntarme, por ejemplo: \"¿qué plumones tienen?\", \"tengo $30.000\" o \"busco un regalo\".")
        return "\n".join(lineas)

    def lineas_destacados(self, talla):
        """Productos destacados de la tienda (colección "Productos destacados") que tienen stock."""
        return [f"  • {p.nombre} — {p.texto_precio(talla)} — {p.texto_stock(talla)}"
                for p in self._productos if p.destacado and p.stock_de(talla) > 0]

    def texto_destacados(self, talla):
        return "\n".join(["No tengo datos de ventas, pero estos son los productos destacados de la tienda:"]
                         + self.lineas_destacados(talla)
                         + ["¿Te interesa alguno? Escribe su nombre y te muestro el detalle."])

    def texto_recomendacion(self, talla):
        """"¿Qué me recomiendas?" sin más datos: pide uno y mientras muestra los destacados."""
        return "\n".join(["Con gusto. Para recomendarte algo a tu medida, dime una de estas cosas:",
                          "  • tu presupuesto: \"tengo $30.000\"",
                          "  • la temporada: \"para el invierno\"",
                          "  • si es un regalo: \"busco un regalo de cumpleaños\"",
                          "Mientras, estos son los productos destacados de la tienda:"]
                         + self.lineas_destacados(talla))

    def texto_ficha(self, tipos, producto, categoria, talla):
        """Material / cuidados / medidas de un producto o categoría; si no nombró ninguno, de toda la tienda."""
        if categoria is None:
            lineas = []
            for tipo in tipos:
                if tipo == "medidas":
                    lineas.extend(GUIA_TALLAS)
                else:
                    lineas.append("Material de nuestros productos:" if tipo == "material" else "Cuidados de lavado:")
                    for nombre in ORDEN_CATEGORIAS:
                        lineas.append(f"  • {nombre}: {self._categorias[nombre].texto(tipo)}")
            return "\n".join(lineas)
        titulo = producto.nombre if producto else categoria.lower()
        lineas = []
        for tipo in tipos:
            lineas.extend(self._categorias[categoria].lineas_ficha(tipo, titulo, talla))
        return "\n".join(lineas)


class Cliente:
    """Un cliente identificado por su correo: cuántos pedidos tiene y si ya usó el código de primera compra."""

    def __init__(self, correo, pedidos=0, uso_codigo=False, fuente="prueba", nombre=""):
        self.correo = correo
        self.pedidos = pedidos
        self.uso_codigo = uso_codigo
        self.fuente = fuente                     # "shopify" (en vivo) o "prueba" (clientes_prueba.json)
        self.nombre = nombre

    @staticmethod
    def desde_datos(datos):
        return Cliente(datos["correo"], datos["pedidos"], datos.get("uso_codigo", False), "prueba",
                       datos.get("nombre", ""))

    def es_primera_compra(self):
        return self.pedidos == 0

    def ya_uso_el_codigo(self):
        """El código es de un solo uso: no tiene pedidos, pero ya lo canjeó."""
        return self.pedidos == 0 and self.uso_codigo


class RegistroClientes:
    """Busca clientes por correo: primero en Shopify (si hay credenciales) y si no en clientes_prueba.json.
    Un correo desconocido cuenta como cliente nuevo (0 pedidos, código sin usar)."""

    def __init__(self, conexion):
        self._conexion = conexion
        with open(ARCHIVO_CLIENTES, encoding="utf-8") as archivo:
            self._clientes = [Cliente.desde_datos(datos) for datos in json.load(archivo)]

    def buscar(self, correo):
        en_vivo = self._conexion.consultar_cliente(correo)
        if en_vivo is not None:
            return Cliente(correo, en_vivo[0], en_vivo[1], "shopify")
        for cliente in self._clientes:
            if cliente.correo == correo:
                return cliente
        return Cliente(correo)


# ===========================================================================
# ETAPA 3 · CARRITO: agregar, quitar, cambiar tamaño y cantidad, totales, descuento y envío
# ===========================================================================

class ItemCarrito:
    """Una línea del carrito: un producto, en un tamaño (o ninguno), y cuántas unidades."""

    def __init__(self, producto, talla, cantidad):
        self.producto = producto
        self.talla = talla
        self.cantidad = cantidad

    def es_de(self, producto, talla):
        return self.producto is producto and self.talla == talla

    @property
    def nombre(self):
        return self.producto.nombre_item(self.talla)

    @property
    def subtotal(self):
        return self.producto.precio_de(self.talla) * self.cantidad

    @property
    def variante_id(self):
        """ID de la variante en Shopify (la del tamaño elegido): con esto la tienda copia el producto."""
        return self.producto.variante_id_de(self.talla)

    def linea(self):
        return f"  • {self.cantidad} × {self.nombre} ... {Texto.pesos(self.subtotal)}"


class Carrito:
    """El carrito de UNA conversación. Su lista de ítems es privada (self._items): solo cambia a través
    de sus métodos (agregar, quitar, restar, fijar_cantidad, cambiar_talla, vaciar)."""

    def __init__(self, catalogo):
        self._catalogo = catalogo            # para sugerir qué agregar y llegar al envío gratis
        self._items = []

    @property
    def items(self):
        return tuple(self._items)

    def esta_vacio(self):
        return not self._items

    @property
    def unidades(self):
        return sum(item.cantidad for item in self._items)

    @property
    def subtotal(self):
        return sum(item.subtotal for item in self._items)

    @staticmethod
    def calcular_descuento(subtotal, porcentaje):
        """Igual que Shopify: el porcentaje se calcula sobre el TOTAL del carrito y se TRUNCA
        (se quitan los decimales hacia abajo): 15% de $9.990 = $1.498,5 → $1.498."""
        return subtotal * porcentaje // 100

    def totales(self, porcentaje):
        """Subtotal, descuento (truncado, como Shopify) y total."""
        subtotal = self.subtotal
        descuento = self.calcular_descuento(subtotal, porcentaje)
        return subtotal, descuento, subtotal - descuento

    def cantidad_de(self, producto, talla):
        for item in self._items:
            if item.es_de(producto, talla):
                return item.cantidad
        return 0

    def productos_de_categoria(self, categoria):
        return [item.producto for item in self._items if item.producto.categoria == categoria]

    # --- Cambios en el carrito ---

    def agregar(self, producto, talla, cantidad):
        """Agrega respetando el stock DEL TAMAÑO (quien llama ya revisó que ese tamaño no esté agotado)."""
        stock = producto.stock_de(talla)
        ya_tiene = self.cantidad_de(producto, talla)
        if ya_tiene + cantidad > stock:
            if ya_tiene == 0:
                return f"Solo quedan {stock} unidades de {producto.nombre_item(talla)}."
            return (f"Solo quedan {stock} unidades de {producto.nombre_item(talla)} "
                    f"y ya tienes {ya_tiene} en el carrito.")
        for item in self._items:
            if item.es_de(producto, talla):
                item.cantidad += cantidad
                break
        else:
            self._items.append(ItemCarrito(producto, talla, cantidad))
        return f"Agregué {cantidad} × {producto.nombre_item(talla)} al carrito."

    def quitar(self, item):
        self._items.remove(item)

    def restar(self, item, cantidad):
        """"Quita 1 manta" con 3 en el carrito → quedan 2."""
        item.cantidad -= cantidad

    def fijar_cantidad(self, item, cantidad):
        item.cantidad = cantidad

    def cambiar_talla(self, item, talla_nueva):
        """Mueve el ítem a otro tamaño (quien llama ya revisó el stock de ese tamaño)."""
        self._items.remove(item)
        return self.agregar(item.producto, talla_nueva, item.cantidad)

    def vaciar(self):
        self._items.clear()

    # --- Resumen, envío y enlaces de pago ---

    def resumen(self, porcentaje, talla):
        """"¿Cuánto llevo?": las líneas del carrito, el subtotal, el descuento, el total y el envío."""
        if not self._items:
            return "Tu carrito está vacío."
        lineas = ["Tu carrito:"] + [item.linea() for item in self._items]
        subtotal, descuento, total = self.totales(porcentaje)
        lineas.append(f"  Subtotal: {Texto.pesos(subtotal)}")
        if porcentaje:
            lineas.append(f"  Descuento primera compra ({porcentaje}%): -{Texto.pesos(descuento)}")
            lineas.append(f"  Total: {Texto.pesos(total)}  (usa el código {CODIGO_PRIMERA_COMPRA} al pagar)")
        else:
            lineas.append(f"  Total: {Texto.pesos(total)}")
        lineas.extend(self._lineas_envio(porcentaje, talla, subtotal, total))
        return "\n".join(lineas)

    def _lineas_envio(self, porcentaje, talla, subtotal, total):
        """Envío gratis desde $30.000 (sobre el total a pagar, ya con descuento)."""
        if total >= ENVIO_GRATIS_DESDE:
            return [f"  Envío: gratis (compras desde {Texto.pesos(ENVIO_GRATIS_DESDE)})"]
        if porcentaje and subtotal >= ENVIO_GRATIS_DESDE:
            # El código bajó el total de $30.000: se explica por qué igual conviene usarlo
            con_codigo = total + COSTO_ENVIO
            lineas = [f"  Envío: {Texto.pesos(COSTO_ENVIO)} (con el descuento tu total bajó de "
                      f"{Texto.pesos(ENVIO_GRATIS_DESDE)})",
                      f"Ojo: con tu código pagas {Texto.pesos(con_codigo)} ({Texto.pesos(total)} + "
                      f"{Texto.pesos(COSTO_ENVIO)} de envío). "
                      f"Sin el código pagarías {Texto.pesos(subtotal)} con envío gratis"
                      + (", así que igual te conviene usarlo." if con_codigo < subtotal else ".")]
            necesario = self.subtotal_para_envio_gratis(porcentaje)
            lineas.append(f"Si agregas {Texto.pesos(necesario - subtotal)} más en productos, también tienes envío gratis.")
        else:
            lineas = [f"  Envío: {Texto.pesos(COSTO_ENVIO)} · te faltan {Texto.pesos(ENVIO_GRATIS_DESDE - total)} "
                      f"para el envío gratis (desde {Texto.pesos(ENVIO_GRATIS_DESDE)})"]
        sugerido = self._sugerencia_envio(porcentaje, talla, subtotal)
        if sugerido:
            lineas.append(f"Para llegar al envío gratis te sugiero: {sugerido.nombre_item(talla)} "
                          f"a {sugerido.texto_precio(talla)}.")
        return lineas

    def _sugerencia_envio(self, porcentaje, talla, subtotal):
        """REGLA: el producto más barato con stock disponible (en el tamaño de cama del cliente) que,
        sumado al carrito, hace que el TOTAL (con descuento) llegue al envío gratis. Empate → nombre."""
        candidatos = []
        for p in self._catalogo.productos:
            nuevo = subtotal + p.precio_de(talla)
            libre = p.stock_de(talla) - self.cantidad_de(p, p.talla_para(talla))
            if libre > 0 and nuevo - self.calcular_descuento(nuevo, porcentaje) >= ENVIO_GRATIS_DESDE:
                candidatos.append(p)
        return min(candidatos, key=lambda p: p.orden_precio(talla)) if candidatos else None

    @staticmethod
    def subtotal_para_envio_gratis(porcentaje):
        """Menor subtotal que, después del descuento (truncado), llega al envío gratis.
        Con 15%: $35.293 → $35.293 − $5.293 = $30.000 (5.293,95 truncado)."""
        subtotal = (ENVIO_GRATIS_DESDE * 100 + (100 - porcentaje) - 1) // (100 - porcentaje)
        while (subtotal - 1) - Carrito.calcular_descuento(subtotal - 1, porcentaje) >= ENVIO_GRATIS_DESDE:
            subtotal -= 1
        return subtotal

    def enlace_pago(self, con_codigo):
        """Enlace de Shopify que lleva el carrito del chat al pago (cada producto con la variante de su tamaño)."""
        partes = ",".join(f"{item.variante_id}:{item.cantidad}" for item in self._items)
        return f"{URL_TIENDA}/cart/{partes}" + (f"?discount={CODIGO_PRIMERA_COMPRA}" if con_codigo else "")

    def enlace_canje(self):
        """Enlace de Shopify que aplica el código. Con productos, lleva el carrito completo al pago."""
        if not self._items:
            return f"{URL_TIENDA}/discount/{CODIGO_PRIMERA_COMPRA}"
        return self.enlace_pago(True)


# ===========================================================================
# ETAPA 4 · CONVERSACIÓN: memoria, promoción, regalos y el Chatbot que decide qué contestar
# ===========================================================================

class Pendiente:
    """Una pregunta del chatbot que espera respuesta: "¿para qué tamaño?", "¿lo agrego al carrito?"
    (sustituto) o "¿lo agrego igual?" (regalo que se pasa del presupuesto)."""

    def __init__(self, accion, producto=None, talla=None, cantidad=1, final="", limite=None):
        self.accion = accion                 # "sugerencia", "agregar", "sustituto" o "confirmar"
        self.producto = producto
        self.talla = talla
        self.cantidad = cantidad
        self.final = final                   # texto que se agrega al final de la respuesta
        self.limite = limite                 # presupuesto del regalo: avisa si el tamaño se pasa

    def es_sugerencia(self):
        return self.accion == "sugerencia"


class Memoria:
    """Lo que el chatbot recuerda de UNA conversación entre un mensaje y otro."""

    def __init__(self):
        self.presupuesto = None
        self.temporada = None
        self.talla = None                    # tamaño de cama: se pregunta una vez y se recuerda
        self.sugerencia = []                 # último carrito sugerido ("agrega la sugerencia")
        self.ultimo_producto = None          # para "agrégalo", "quítalo", "¿cómo se lava?"
        self.activo = True                   # False cuando el cliente se despide
        self.pendiente_talla = None          # qué hacer cuando conteste "¿para qué tamaño?"
        self.sustituto_pendiente = None      # sustituto ofrecido, esperando el "sí"
        self.confirmar_compra = None         # regalo que se pasa del presupuesto, esperando confirmación

    def tomar_pendientes(self):
        """Devuelve las preguntas que esperaban respuesta y las borra: solo valen para ESTE mensaje."""
        pendientes = (self.pendiente_talla, self.sustituto_pendiente, self.confirmar_compra)
        self.pendiente_talla = self.sustituto_pendiente = self.confirmar_compra = None
        return pendientes


class Promocion:
    """La promoción de primera compra (15% con BIENVENIDA15) en UNA conversación: validar el correo,
    canjear el código ahora o más tarde y recordarlo al despedirse."""

    def __init__(self):
        self._correo = None
        self._descuento = 0                  # porcentaje: 15 si es su primera compra, si no 0
        self._fuente_validacion = None       # "shopify" (en vivo) o "prueba"
        self._codigo_usado = False
        self._canjeado = False
        self._esperando_canje = False        # se preguntó "¿ahora o más tarde?"

    @property
    def correo(self):
        return self._correo

    @property
    def descuento(self):
        return self._descuento

    @property
    def codigo(self):
        return CODIGO_PRIMERA_COMPRA if self._descuento else ""

    def validar(self, cliente):
        """Primera compra → 15%; ya usó el código o ya tiene pedidos → no aplica."""
        self._correo = cliente.correo
        self._fuente_validacion = cliente.fuente
        self._codigo_usado = cliente.ya_uso_el_codigo()
        if self._codigo_usado:
            self._descuento = 0
            return self._texto_codigo_usado()
        if cliente.es_primera_compra():
            self._descuento = PORCENTAJE_PRIMERA_COMPRA
            mensaje = (f"¡Bienvenido/a! Como es tu primera compra tienes {PORCENTAJE_PRIMERA_COMPRA}% "
                       f"de descuento (código {CODIGO_PRIMERA_COMPRA}).")
            if cliente.fuente == "shopify":
                mensaje += " Lo verifiqué con tu historial en la tienda."
            return mensaje
        self._descuento = 0
        return (f"Gracias por volver. Ya tienes {cliente.pedidos} pedido(s), así que la promoción "
                "de primera compra no aplica.")

    @staticmethod
    def _texto_codigo_usado():
        return (f"Ya usaste el código {CODIGO_PRIMERA_COMPRA} en una compra anterior. Es de un solo uso por cliente, "
                "así que no aplica de nuevo.")

    def preguntar_canje(self):
        self._esperando_canje = True
        return PREGUNTA_CANJE

    def tomar_esperando_canje(self):
        """¿Se había preguntado "¿ahora o más tarde?"? La pregunta vale solo para este mensaje."""
        esperando = self._esperando_canje
        self._esperando_canje = False
        return esperando

    def olvidar_espera(self):
        self._esperando_canje = False

    def marcar_canjeado(self):
        self._canjeado = True

    def canjear(self, carrito):
        """Entrega el enlace de Shopify con el código ya aplicado (con el carrito, si tiene productos)."""
        if not self._correo:
            return ("Para canjear el descuento de primera compra primero valido tu correo. "
                    "Escríbeme, por ejemplo: \"mi correo es nombre@correo.cl\".")
        if self._codigo_usado:
            return self._texto_codigo_usado()
        if not self._descuento:
            return (f"Tu correo {self._correo} ya tiene pedidos, así que el código "
                    f"{CODIGO_PRIMERA_COMPRA} no aplica.")
        self._canjeado = True
        if not carrito.esta_vacio():
            lineas = [f"¡Listo! Este enlace lleva tu carrito al pago con el código {CODIGO_PRIMERA_COMPRA} ya aplicado:",
                      f"  {carrito.enlace_canje()}"]
        else:
            lineas = [f"¡Listo! Tu carrito del chat está vacío. Abre este enlace y el código "
                      f"{CODIGO_PRIMERA_COMPRA} quedará activado en la tienda; se descuenta al pagar:",
                      f"  {carrito.enlace_canje()}"]
        lineas.append(f"Al pagar usa el mismo correo ({self._correo}): el código es para clientes sin pedidos "
                      "y se puede usar una sola vez.")
        return "\n".join(lineas)

    def mas_tarde(self):
        return (f"Perfecto, te lo guardo. Tu código es {CODIGO_PRIMERA_COMPRA}: escríbelo al pagar o "
                "escríbeme \"canjear descuento\" cuando quieras y te doy el enlace.")

    def ofertas(self):
        lineas = ["Promociones vigentes en Objetual Diseño:",
                  f"  • {PORCENTAJE_PRIMERA_COMPRA}% de descuento en tu primera compra con el código {CODIGO_PRIMERA_COMPRA}.",
                  f"  • Envío gratis en compras desde {Texto.pesos(ENVIO_GRATIS_DESDE)} dentro de Chile (se aplica solo al pagar)."]
        if not self._correo:
            lineas.append("Para validar el descuento de primera compra, escríbeme tu correo: \"mi correo es nombre@correo.cl\".")
        elif self._descuento:
            lineas.append(f"Tu correo {self._correo} ya tiene el {self._descuento}% de descuento.")
        else:
            lineas.append(f"Con tu correo {self._correo} el descuento de primera compra no aplica, pero sí el envío gratis.")
        return "\n".join(lineas)

    def aviso_primera_compra(self):
        """"Es mi primera compra": si el correo ya está validado lo recuerda; si no, lo pide."""
        if self._correo:
            aviso = (f"Tu correo {self._correo} ya está validado: "
                     + (f"tienes {self._descuento}% de descuento." if self._descuento
                        else "la promoción de primera compra no aplica."))
            if self._descuento:
                aviso += " " + self.preguntar_canje()
            return aviso
        return (f"Si es tu primera compra tienes {PORCENTAJE_PRIMERA_COMPRA}% de descuento. "
                "Escríbeme tu correo para validarlo, por ejemplo: \"mi correo es nombre@correo.cl\".")

    def despedida(self):
        if self._descuento and not self._canjeado:
            return (f"¡Gracias por visitar Objetual Diseño! Recuerda que tienes {self._descuento}% "
                    f"de descuento en tu primera compra con el código {CODIGO_PRIMERA_COMPRA}. Hasta pronto.")
        return "¡Gracias por visitar Objetual Diseño! Hasta pronto."


class EventoRegalo:
    """Evento cumpleaños / regalo de UNA conversación. Reúne QUÉ regalar, el COLOR y el PRESUPUESTO, y
    recomienda UN regalo a la vez ("otra" muestra el siguiente)."""

    def __init__(self, catalogo, memoria):
        self._catalogo = catalogo
        self._memoria = memoria              # el presupuesto y el tamaño de cama son de la conversación
        self._esperando = False              # se mostró un regalo: "¿lo agrego o prefieres otra?"
        self._pide_presupuesto = False       # se preguntó "¿cuánto quieres gastar?"
        self._pide_color = False             # se preguntó "¿de qué color?"
        self._color_listo = False            # el color ya se respondió (o no tiene preferencia)
        self._opciones = []
        self._posicion = 0
        self._gustos = []
        self._etiquetas = []
        self._categoria = None
        self._desc = ""
        self._alcanza = True
        self._para = None                    # "tu mamá"
        self._temporada = None
        self._talla = None                   # tamaño con el que se armó la lista de opciones

    # --- Estado del evento ---

    def tomar_espera(self):
        """Devuelve (esperando, pide_presupuesto, pide_color) y los borra: valen solo para este mensaje."""
        espera = (self._esperando, self._pide_presupuesto, self._pide_color)
        self.cancelar_espera()
        return espera

    def cancelar_espera(self):
        self._esperando = self._pide_presupuesto = self._pide_color = False

    @property
    def alcanza(self):
        return self._alcanza

    @property
    def opcion_actual(self):
        return self._opciones[self._posicion]

    def hay_opciones(self):
        return bool(self._opciones)

    def anotar_contexto(self, mensaje):
        """Dentro del evento, "para el verano" o "es para mi mamá" son datos del regalo."""
        if mensaje.temporada:
            self._temporada = mensaje.temporada
        if mensaje.destinatario:
            self._para = mensaje.destinatario

    def guardar_gustos(self, gustos, etiquetas, categoria):
        self._gustos, self._etiquetas, self._categoria = gustos, etiquetas, categoria

    @staticmethod
    def es_pedido(mensaje, en_evento):
        """Detecta las distintas formas de pedir un regalo."""
        if mensaje.empieza_con(("agreg", "anad", "quit", "elimin", "borr", "saca", "vaci")):
            return False                                   # es una acción sobre el carrito
        if mensaje.empieza_con(RAICES_REGALO) or mensaje.tiene_frase(FRASES_REGALO):
            return True
        if mensaje.destinatario is not None and mensaje.tiene_frase(["para"]):
            return True                                    # "es para mi papá"
        return not en_evento and mensaje.tiene_frase(FRASES_GUSTO)   # dentro del evento es un dato más

    # --- Reunir los datos: qué, color y presupuesto ---

    def iniciar(self, mensaje, en_evento):
        """"Quiero regalar algo para un cumpleaños, le gusta el azul": anota todo lo que trae el mensaje."""
        self._para = mensaje.destinatario or self._para
        if not en_evento:
            self._color_listo = False                      # pedido nuevo: el color se vuelve a preguntar
        gustos, etiquetas = self._catalogo.preferencias(mensaje)
        if gustos or mensaje.categoria or not en_evento:  # dentro del evento se conservan los gustos anteriores
            self.guardar_gustos(gustos, etiquetas, mensaje.categoria)
        if mensaje.temporada or not en_evento:            # "regalo para el verano" → solo productos de verano
            self._temporada = mensaje.temporada
        if gustos:
            self._color_listo = True
        if mensaje.monto is not None:
            self._memoria.presupuesto = mensaje.monto
        return self.siguiente_paso(self.inicio(False))

    def responder_color(self, mensaje, gustos, etiquetas):
        """Respuesta a "¿De qué color?". Devuelve None si el mensaje no trae nada para el regalo."""
        if mensaje.monto is not None:
            self._memoria.presupuesto = mensaje.monto
        if mensaje.categoria:
            self._categoria = mensaje.categoria
        if gustos:
            self.guardar_gustos(gustos, etiquetas, self._categoria)
            self._color_listo = True
        elif mensaje.tiene_frase(FRASES_SIN_COLOR):
            self._color_listo = True
        if gustos or mensaje.monto is not None or mensaje.categoria or self._color_listo:
            return self.siguiente_paso(self.inicio(True))
        return None

    def sin_presupuesto(self, categoria, gustos, etiquetas):
        """"No sé cuánto gastar": se usa un presupuesto de referencia."""
        self._memoria.presupuesto = PRESUPUESTO_REFERENCIA
        if gustos or categoria:
            self.guardar_gustos(gustos, etiquetas, categoria)
        if gustos:
            self._color_listo = True
        return self.siguiente_paso(f"Sin problema: te muestro regalos de hasta {Texto.pesos(PRESUPUESTO_REFERENCIA)} "
                                   "(dime otro monto cuando quieras).")

    def actualizar_datos(self, mensaje, gustos, etiquetas, pide_presupuesto):
        """Nuevo presupuesto, color o tipo de producto en medio del evento."""
        if mensaje.monto is not None:
            self._memoria.presupuesto = mensaje.monto
        if gustos or mensaje.categoria:
            self.guardar_gustos(gustos, etiquetas, mensaje.categoria)
        if gustos:
            self._color_listo = True
        if pide_presupuesto:                               # aún reuniendo datos: qué, color y presupuesto
            return self.siguiente_paso(self.inicio(True))
        return self.recomendar()

    def siguiente_paso(self, inicio):
        """REGLA del evento: primero QUÉ regalar, luego el COLOR (si eligió un tipo de producto) y luego el
        PRESUPUESTO. Cuando tiene lo necesario, recomienda."""
        if self._categoria and not self._gustos and not self._color_listo:
            return self._pedir_color(inicio)
        if self._memoria.presupuesto is None:
            return self._pedir_presupuesto(inicio)
        return self.recomendar()

    def inicio(self, seguimiento):
        """Primera frase: saluda al empezar el evento; si responde a una pregunta anterior, no saluda de nuevo."""
        if seguimiento:
            return "Perfecto."
        para = f" para {self._para}" if self._para else ""
        return f"Con gusto te ayudo a elegir un regalo{para}."

    def _pedir_presupuesto(self, inicio):
        self._pide_presupuesto = True
        gustos = self.descripcion_gustos(self._categoria, self._etiquetas) + self._texto_temporada()
        if gustos:                                   # ya dijo qué quiere regalar: solo falta el presupuesto
            return (f"{inicio} Anotado: busco algo{gustos}. ¿Cuánto quieres gastar? "
                    "Por ejemplo: \"tengo $20.000\" o \"hasta $15.000\". Si no lo sabes, dime \"no sé\".")
        return (f"{inicio} Para recomendarte algo adecuado, cuéntame dos cosas:\n"
                "  • ¿Qué te gustaría regalar? Por ejemplo, una manta, unos cojines o un plumón.\n"
                "  • ¿Cuánto quieres gastar?\n"
                "Por ejemplo: \"una manta, tengo $20.000\". Si no lo sabes, dime \"no sé\" y te muestro opciones.")

    def _pedir_color(self, inicio):
        """Ya dijo QUÉ regalar (una categoría) pero no el color: se pregunta antes de recomendar."""
        self._pide_color = True
        return (f"{inicio} Anotado: busco {self._categoria.lower()}{self._texto_temporada()}. "
                "¿De qué color? Por ejemplo: azul, verde o tonos pastel. "
                "Si no tienes preferencia, dime \"sin preferencia\".")

    # --- Recomendar ---

    def recomendar(self):
        """Arma la lista de regalos con stock que caben en el presupuesto (y le gustan) y muestra el primero.
        Si lo que le gusta no cabe, lo explica y ofrece otras opciones."""
        presupuesto, categoria, gustos = self._memoria.presupuesto, self._categoria, self._gustos
        temporada, temp, talla = self._temporada, self._texto_temporada(), self._memoria.talla
        self._talla = talla                          # tamaño con el que se armó la lista de regalos
        # Solo productos con stock (en el tamaño de cama, si ya se sabe): nunca se recomienda algo agotado
        con_stock = [p for p in self._catalogo.productos
                     if p.stock_de(talla) > 0 and (not temporada or p.es_de_temporada(temporada))]
        de_la_categoria = [p for p in con_stock if not categoria or p.categoria == categoria]
        coinciden = [p for p in de_la_categoria if p.tiene_todos(gustos)]
        if not coinciden:                            # ningún producto tiene TODOS los gustos → basta uno
            coinciden = [p for p in de_la_categoria if p.tiene_alguno(gustos)]
        if not gustos:
            coinciden = de_la_categoria
        desc = self.descripcion_gustos(categoria, self._etiquetas)
        dentro = [p for p in coinciden if p.precio_de(talla) <= presupuesto]
        todos_dentro = [p for p in con_stock if p.precio_de(talla) <= presupuesto]
        aviso = []
        self._posicion = 0
        self._alcanza = True
        if not dentro and todos_dentro:
            # Lo que le gusta no cabe (o no hay), pero sí hay otros regalos dentro del presupuesto
            if coinciden:
                barato = min(coinciden, key=lambda p: p.orden_precio(talla))
                aviso.append(f"No tengo regalos{desc}{temp} hasta {Texto.pesos(presupuesto)}: lo más barato{desc} es "
                             f"{barato.nombre} ({barato.texto_precio(talla)}).")
            else:
                agotados = [p for p in self._catalogo.productos
                            if p.stock_de(talla) == 0 and (not categoria or p.categoria == categoria)
                            and gustos and p.tiene_todos(gustos)]
                lo_pedido = (categoria.lower() + self.descripcion_gustos(None, self._etiquetas)
                             if categoria else "productos" + desc)
                aviso.append(f"{agotados[0].nombre} está agotado." if agotados
                             else f"No tengo {lo_pedido}{temp} con stock.")
            # Si eligió un tipo de producto, primero se ofrecen otros colores de ESE tipo
            misma_categoria = ([p for p in de_la_categoria if p.precio_de(talla) <= presupuesto]
                               if categoria and gustos else [])
            if misma_categoria:
                aviso.append(f"Te muestro {categoria.lower()} de otros colores dentro de tu presupuesto.")
                desc, dentro = f" de {categoria.lower()}", misma_categoria
            else:
                aviso.append("Te muestro otras opciones dentro de tu presupuesto.")
                desc, dentro = "", todos_dentro
        if dentro:
            self._opciones = self.ordenar(dentro, talla)
        else:
            # No alcanza para nada: se muestra el más barato (de lo que le gusta, si existe)
            if not coinciden:
                desc, coinciden = "", con_stock
            self._opciones = [min(coinciden, key=lambda p: p.orden_precio(talla))]
            self._alcanza = False
            aviso.append(f"Con {Texto.pesos(presupuesto)} no alcanza para un regalo{desc}{temp}. "
                         f"Sin embargo, el producto más barato{desc}{temp} es este:")
        self._desc = desc
        return self._mostrar(aviso)

    def siguiente(self):
        """"Otra": la siguiente opción de la lista (o se recalcula si el cliente eligió un tamaño de cama)."""
        if self._memoria.talla != self._talla:
            # El cliente eligió un tamaño después de armar la lista: se recalcula con los precios de ese tamaño
            return (f"Anotado: cama {self._memoria.talla}. Te muestro los regalos con los precios de ese tamaño.\n"
                    + self.recomendar())
        if self._posicion + 1 >= len(self._opciones):
            return (f"Ya te mostré todas las opciones que tengo{self._desc}{self._texto_temporada()} hasta "
                    f"{Texto.pesos(self._memoria.presupuesto)}. Puedes darme otro presupuesto o contarme "
                    "otro color o diseño que le guste.")
        self._posicion += 1
        return self._mostrar([])

    def _mostrar(self, aviso):
        producto = self._opciones[self._posicion]
        self._memoria.ultimo_producto = producto
        self._esperando = True
        lineas = list(aviso)
        if self._alcanza:
            titulo = f"Regalo para {self._para}" if self._para else "Regalo de cumpleaños"
            lineas.append(f"{titulo} · opción {self._posicion + 1} de {len(self._opciones)} "
                          f"(hasta {Texto.pesos(self._memoria.presupuesto)}{self._desc}{self._texto_temporada()}):")
        talla = self._memoria.talla
        lineas.append(f"{producto.nombre_item(talla)} — {producto.texto_precio(talla)} — {producto.texto_stock(talla)}")
        lineas.append(f"  {producto.descripcion}")
        lineas.append(f"  Ver en la tienda: {producto.url}")
        lineas.append(f"  Buen regalo porque {RAZON_REGALO[producto.categoria]}")
        if not self._alcanza:
            lineas.append(f"  Te faltarían {Texto.pesos(producto.precio_de(talla) - self._memoria.presupuesto)}.")
        lineas.append(PREGUNTA_REGALO)
        return "\n".join(lineas)

    def _texto_temporada(self):
        """' para verano' si el regalo es para una temporada; si no, vacío."""
        return f" para {NOMBRE_TEMPORADA[self._temporada]}" if self._temporada else ""

    @staticmethod
    def descripcion_gustos(categoria, gustos):
        texto = f" de {categoria.lower()}" if categoria else ""
        return texto + (" en " + " ".join(gustos) if gustos else "")

    @staticmethod
    def ordenar(lista, talla=None):
        """REGLA: por categoría (en PRIORIDAD_REGALO) el más caro que cabe primero (empate: nombre),
        y se intercalan las categorías: 1° de cada una, luego 2° de cada una, etc."""
        grupos = {c: sorted([p for p in lista if p.categoria == c],
                            key=lambda p: (-p.precio_de(talla), p.nombre_normalizado)) for c in PRIORIDAD_REGALO}
        largo = max(len(g) for g in grupos.values())
        return [grupos[c][r] for r in range(largo) for c in PRIORIDAD_REGALO if r < len(grupos[c])]


class Chatbot:
    """Una conversación con un cliente. Interpreta cada mensaje y arma la respuesta usando a sus objetos:
    la Tienda (compartida) y su propia Memoria, Carrito, Promocion y EventoRegalo."""

    def __init__(self, tienda):
        self._catalogo = tienda.catalogo                # compartidos con las demás conversaciones
        self._clientes = tienda.clientes
        self._memoria = Memoria()                       # propios de esta conversación
        self._carrito = Carrito(self._catalogo)
        self._promocion = Promocion()
        self._regalo = EventoRegalo(self._catalogo, self._memoria)

    # --- Lo que el servidor puede consultar ---

    @property
    def activo(self):
        return self._memoria.activo

    @property
    def memoria(self):
        return self._memoria

    @property
    def carrito(self):
        return self._carrito

    @property
    def promocion(self):
        return self._promocion

    # --- Interfaz pública ---

    def responder(self, mensaje):
        """Procesa un mensaje y devuelve el texto de la respuesta. Si el cliente nombró un tamaño que no
        vendemos (1 plaza, queen, "cama de 140"), antepone la nota que explica qué tamaño le sirve."""
        msj = Mensaje(mensaje)
        respuesta = self._responder_mensaje(msj)
        if msj.nota_talla:
            return msj.nota_talla + "\n" + respuesta
        return respuesta

    def _responder_mensaje(self, msj):
        """Las mismas reglas de chatbot.py, en el MISMO ORDEN: contesta la primera que aplica."""
        if msj.esta_vacio():
            return "No entendí tu mensaje. Escribe \"ayuda\" para ver ejemplos."
        self._catalogo.actualizar_stock()                # stock en vivo (si hay credenciales)
        respuesta = self._responder_despedida_o_ayuda(msj)
        if respuesta is not None:
            return respuesta
        if msj.talla:                                     # el tamaño de cama se recuerda toda la conversación
            self._memoria.talla = msj.talla
        pendiente, sustituto, confirmar = self._memoria.tomar_pendientes()
        respuesta = self._primera_respuesta(
            lambda: self._responder_talla_pendiente(msj, pendiente),
            lambda: self._responder_sustituto(msj, sustituto),
            lambda: self._responder_confirmacion(msj, confirmar),
            lambda: self._responder_canje(msj))
        if respuesta is not None:
            return respuesta
        esperando, pide_presupuesto, pide_color = self._regalo.tomar_espera()
        en_evento = esperando or pide_presupuesto or pide_color
        es_regalo = EventoRegalo.es_pedido(msj, en_evento)
        respuesta = self._primera_respuesta(
            lambda: None if es_regalo else self._responder_regalo_en_curso(msj, esperando, pide_presupuesto,
                                                                           pide_color),
            lambda: self._responder_promocion(msj),
            lambda: self._responder_politicas(msj),
            lambda: self._regalo.iniciar(msj, en_evento) if es_regalo else None)
        if respuesta is not None:
            return respuesta
        producto, candidatos = self._catalogo.buscar(msj)
        return self._primera_respuesta(
            lambda: self._responder_tienda(msj, producto),
            lambda: self._responder_editar_carrito(msj, producto),
            lambda: self._responder_quitar(msj, producto),
            lambda: self._responder_agregar(msj, producto, candidatos),
            lambda: self._responder_ver_carrito(msj),
            lambda: self._responder_ficha(msj, producto),
            lambda: self._responder_presupuesto_o_temporada(msj),
            lambda: self._responder_consulta(msj, producto, candidatos),
            lambda: self._responder_conversacion(msj))

    @staticmethod
    def _primera_respuesta(*reglas):
        """Cadena de responsabilidad: prueba las reglas EN ORDEN y devuelve la primera respuesta (no None)."""
        for regla in reglas:
            respuesta = regla()
            if respuesta is not None:
                return respuesta
        return None

    # --- Reglas, en el orden en que se prueban ---

    def _responder_despedida_o_ayuda(self, msj):
        if msj.claves & PALABRAS_DESPEDIDA or msj.tiene_frase(FRASES_DESPEDIDA):
            self._memoria.activo = False
            return self._promocion.despedida()
        if (msj.claves & {"ayuda", "menu"} or "que puede" in msj.texto) and not msj.empieza_con(RAICES_REGALO):
            return AYUDA                                 # "¿me ayudas con un regalo?" sigue al evento cumpleaños
        return None

    def _responder_talla_pendiente(self, msj, pendiente):
        """Respuesta a "¿Para qué tamaño de cama?": se termina lo que quedó pendiente."""
        if not (pendiente and msj.talla):
            return None
        self._promocion.olvidar_espera()
        self._regalo.cancelar_espera()
        if pendiente.es_sugerencia():
            if msj.monto is not None:
                self._memoria.presupuesto = msj.monto
            return self._responder_sugerencia()
        return self._pedir_o_agregar(pendiente.producto, msj.talla, pendiente.cantidad, pendiente.final,
                                     pendiente.limite)

    def _responder_sustituto(self, msj, sustituto):
        """Respuesta a "¿Lo agrego al carrito?" después de ofrecer un sustituto."""
        if not sustituto or msj.correo:
            return None
        nombrado, _ = self._catalogo.buscar(msj)
        acepta = msj.claves & PALABRAS_SI_REGALO or msj.empieza_con(("agreg", "anad"))
        if acepta and "no" not in msj.claves and nombrado in (None, sustituto.producto):
            return self._pedir_o_agregar(sustituto.producto, sustituto.talla, sustituto.cantidad)
        if "no" in msj.claves and nombrado is None:
            return "Está bien, no lo agrego. ¿Te ayudo con otro producto?"
        return None

    def _responder_confirmacion(self, msj, confirmar):
        """Respuesta a "¿Lo agrego igual o prefieres otra recomendación?" (el tamaño se pasaba del presupuesto)."""
        if not confirmar or msj.correo:
            return None
        if msj.talla and msj.talla != confirmar.talla:      # eligió otro tamaño: se vuelve a revisar
            return self._pedir_o_agregar(confirmar.producto, msj.talla, confirmar.cantidad, confirmar.final,
                                         self._memoria.presupuesto)
        if msj.claves & PALABRAS_OTRA or msj.tiene_frase(FRASES_OTRA):
            return self._regalo.siguiente()
        acepta = msj.claves & PALABRAS_SI_REGALO or msj.empieza_con(("agreg", "anad")) or "igual" in msj.claves
        if acepta and "no" not in msj.claves:
            return self._pedir_o_agregar(confirmar.producto, confirmar.talla, confirmar.cantidad, confirmar.final)
        if "no" in msj.claves:
            return "Está bien, no lo agrego. Escribe \"otra\" si quieres otra recomendación."
        return None

    def _responder_canje(self, msj):
        """Canje del descuento: respuesta a "¿ahora o más tarde?" o pedido directo."""
        esperando = self._promocion.tomar_esperando_canje()   # cualquier otra respuesta sigue el flujo normal
        if msj.empieza_con(("canje",)) or (esperando and "ahora" in msj.claves):
            return self._promocion.canjear(self._carrito)
        if esperando and msj.claves & {"tarde", "luego", "despue", "no"}:
            return self._promocion.mas_tarde()
        if esperando and msj.claves & {"si", "ya", "dale", "ok"}:
            return self._promocion.canjear(self._carrito)
        return None

    def _responder_regalo_en_curso(self, msj, esperando, pide_presupuesto, pide_color):
        """Evento cumpleaños ya empezado: respuestas a "¿lo agrego o prefieres otra?", al color y al presupuesto."""
        regalo = self._regalo
        gustos, etiquetas = self._catalogo.preferencias(msj)
        datos_nuevos = msj.monto is not None or gustos or msj.categoria or msj.temporada
        if esperando or pide_presupuesto or pide_color:
            regalo.anotar_contexto(msj)
        if pide_color:                                      # respuesta a "¿De qué color?"
            respuesta = regalo.responder_color(msj, gustos, etiquetas)
            if respuesta is not None:
                return respuesta
        if regalo.hay_opciones() and not datos_nuevos and (
                msj.claves & PALABRAS_OTRA or (esperando and msj.tiene_frase(FRASES_OTRA))):
            return regalo.siguiente()
        if pide_presupuesto and msj.monto is None and msj.tiene_frase(FRASES_SIN_PRESUPUESTO):
            return regalo.sin_presupuesto(msj.categoria, gustos, etiquetas)
        if esperando and "no" not in msj.claves and (msj.claves & PALABRAS_SI_REGALO or msj.empieza_con(("agreg", "anad"))
                                                    or "me lo llevo" in msj.texto or "me la llevo" in msj.texto):
            producto_nombrado, _ = self._catalogo.buscar(msj)
            actual = regalo.opcion_actual
            if producto_nombrado is actual or (producto_nombrado is None and not datos_nuevos):
                limite = self._memoria.presupuesto if regalo.alcanza else None
                return self._pedir_o_agregar(actual, msj.talla, msj.cantidad(),
                                             "\nSi quieres otra opción de regalo, escribe \"otra\".", limite)
        if esperando and "no" in msj.claves and not datos_nuevos:
            return "Está bien, no lo agrego. Escribe \"otra\" si quieres otra recomendación."
        if esperando and msj.talla and not datos_nuevos:   # "su cama es King" → precios de ese tamaño
            return (f"Anotado: cama {msj.talla}. Te muestro los regalos con los precios de ese tamaño.\n"
                    + regalo.recomendar())
        if (esperando or pide_presupuesto) and datos_nuevos:
            return regalo.actualizar_datos(msj, gustos, etiquetas, pide_presupuesto)
        return None

    def _responder_promocion(self, msj):
        """Promoción de primera compra: el mensaje trae un correo, pide ofertas o pregunta por el descuento."""
        if msj.correo:
            return self._responder_correo(msj.correo)
        if msj.claves & PALABRAS_OFERTA and "primera compra" not in msj.texto:
            return self._promocion.ofertas()
        if "primera compra" in msj.texto or msj.claves & {"descuento", "promocion", "cupon"}:
            aviso = self._promocion.aviso_primera_compra()
            if msj.monto is not None:
                self._memoria.presupuesto = msj.monto
                self._memoria.temporada = msj.temporada or self._memoria.temporada
                sugerencia = self._responder_sugerencia()
                if self._memoria.pendiente_talla:          # la pregunta del tamaño va al final
                    return aviso + "\n" + sugerencia
                return sugerencia + "\n" + aviso
            return aviso
        return None

    def _responder_correo(self, correo):
        mensaje = self._promocion.validar(self._clientes.buscar(correo))
        if not self._carrito.esta_vacio():
            mensaje += "\n" + self._resumen_carrito()
        if self._promocion.descuento:
            mensaje += "\n" + self._promocion.preguntar_canje()
        return mensaje

    def _responder_politicas(self, msj):
        """Garantía por fallas, derecho a retracto y envío ("¿cuánto cuesta el envío?")."""
        if msj.empieza_con(RAICES_FALLA):
            return GARANTIA
        if msj.empieza_con(RAICES_RETRACTO) or "no me gusto" in msj.texto:
            return RETRACTO
        if msj.empieza_con(RAICES_ENVIO):
            texto_envio = (f"El envío dentro de Chile cuesta {Texto.pesos(COSTO_ENVIO)} y es GRATIS en compras desde "
                           f"{Texto.pesos(ENVIO_GRATIS_DESDE)}. Se aplica solo al pagar, no necesitas código.")
            if not self._carrito.esta_vacio():
                return texto_envio + "\n" + self._resumen_carrito()
            return texto_envio
        return None

    def _responder_tienda(self, msj, producto):
        """Productos que la tienda no vende, medios de pago e "ir a pagar"."""
        no_vendido = [NO_VENDEMOS[c] for c in msj.claves if c in NO_VENDEMOS]
        if no_vendido and not producto and not msj.categoria:
            return (f"No vendemos {no_vendido[0]}. En Objetual Diseño tenemos sábanas, plumones, cubrecamas, mantas, "
                    "cojines y pieceras. ¿Te muestro alguno? Por ejemplo: \"¿qué cojines tienen?\".")
        if msj.claves & PALABRAS_MEDIO_PAGO or (msj.claves & {"pago", "pagar"}
                                                and msj.claves & {"medio", "forma", "metodo", "tipo"}):
            return MEDIOS_PAGO + ("\nCuando quieras, escribe \"ir a pagar\" y te doy el enlace."
                                  if not self._carrito.esta_vacio() else "")
        if (msj.claves & PALABRAS_PAGAR or msj.tiene_frase(FRASES_PAGAR)) and not producto and not msj.categoria:
            return self._responder_pagar()
        return None

    def _responder_pagar(self):
        """"Quiero pagar": entrega el enlace que lleva el carrito del chat al checkout de la tienda."""
        if self._carrito.esta_vacio():
            return ("Tu carrito está vacío, así que aún no hay nada que pagar. Para comprar:\n"
                    "  1. Pídeme un producto (\"¿qué plumones tienen?\") o una recomendación (\"tengo $30.000\").\n"
                    "  2. Agrégalo al carrito (\"agrégalo\").\n"
                    "  3. Escribe \"ir a pagar\" y te doy el enlace al pago.")
        con_codigo = self._promocion.descuento > 0
        lineas = [self._resumen_carrito(),
                  "Este enlace lleva tu carrito al pago en la tienda"
                  + (f", con el código {CODIGO_PRIMERA_COMPRA} ya aplicado:" if con_codigo else ":"),
                  f"  {self._carrito.enlace_pago(con_codigo)}",
                  "Ahí ingresas tu dirección de envío y eliges el medio de pago."]
        if con_codigo:
            self._promocion.marcar_canjeado()
            lineas.append(f"Usa el mismo correo ({self._promocion.correo}) para que el descuento se aplique.")
        elif not self._promocion.correo:
            lineas.append(f"Si es tu primera compra, antes escríbeme tu correo y te doy {PORCENTAJE_PRIMERA_COMPRA}% "
                          "de descuento.")
        return "\n".join(lineas)

    def _responder_editar_carrito(self, msj, producto):
        """Vaciar el carrito, o cambiar el tamaño o la cantidad de algo que ya está en él."""
        if (msj.empieza_con(("vaci",)) or msj.tiene_frase(FRASES_VACIAR)
                or (msj.empieza_con(RAICES_QUITAR) and msj.claves & {"todo", "toda", "carrito"})):
            self._carrito.vaciar()
            return "Vacié tu carrito."
        cambia = (msj.empieza_con(RAICES_CAMBIAR) or msj.claves & {"mejor", "prefiero", "pasalo", "pasala"}
                  or msj.tiene_frase(("en vez de", "en lugar de")))
        if msj.talla and cambia and not self._carrito.esta_vacio() and not msj.empieza_con(("agreg", "anad")):
            item, ambiguos = self._item_objetivo(producto, msj.categoria, True)
            if item:
                return self._cambiar_talla_item(item, msj.talla)
            if ambiguos:
                return Catalogo.texto_ambiguo([i.producto for i in ambiguos], self._memoria.talla)
        nueva_cantidad = msj.cantidad_explicita()
        if (nueva_cantidad and not self._carrito.esta_vacio() and not msj.talla
                and (msj.empieza_con(RAICES_CAMBIAR + ("dej", "pon")) or msj.tiene_frase(FRASES_CAMBIAR_CANTIDAD))
                and not msj.empieza_con(("agreg", "anad") + RAICES_QUITAR)):
            item, ambiguos = self._item_objetivo(producto, msj.categoria, False)
            if item:
                return self._fijar_cantidad(item, nueva_cantidad)
            if ambiguos:
                return Catalogo.texto_ambiguo([i.producto for i in ambiguos], self._memoria.talla)
        return None

    def _responder_quitar(self, msj, producto):
        """"Quita la manta", "quita 1 manta", "quita el plumón en King"."""
        if not msj.empieza_con(RAICES_QUITAR):
            return None
        objetivo = producto
        if not objetivo and msj.categoria:
            de_la_categoria = self._carrito.productos_de_categoria(msj.categoria)
            if len(de_la_categoria) == 1:
                objetivo = de_la_categoria[0]
            elif len(de_la_categoria) > 1:
                return Catalogo.texto_ambiguo(de_la_categoria, self._memoria.talla)
        if not objetivo and not msj.categoria:
            objetivo = self._memoria.ultimo_producto
        for item in self._carrito.items:
            if item.producto is objetivo and (msj.talla is None or item.talla in (None, msj.talla)):
                quitar = msj.cantidad_explicita()
                if quitar and quitar < item.cantidad:      # "quita 1 manta" con 3 en el carrito → quedan 2
                    self._carrito.restar(item, quitar)
                    quedan = "Te queda 1" if item.cantidad == 1 else f"Te quedan {item.cantidad}"
                    return (f"Quité {quitar} × {objetivo.nombre_item(item.talla)}. {quedan}.\n"
                            + self._resumen_carrito())
                self._carrito.quitar(item)
                return f"Quité {objetivo.nombre_item(item.talla)} del carrito.\n" + self._resumen_carrito()
        return "Ese producto no está en tu carrito."

    def _responder_agregar(self, msj, producto, candidatos):
        """"Agrégalo", "agrega la sugerencia", "agrega 2 mantas", "me lo llevo"."""
        if not (msj.empieza_con(("agreg", "anad")) or "me lo llevo" in msj.texto or "me la llevo" in msj.texto
                or (msj.claves & {"comprar", "compro"} and (producto or msj.categoria))):
            return None
        talla = self._memoria.talla
        if not producto and msj.claves & {"sugerencia", "recomendacion", "todo"} and self._memoria.sugerencia:
            mensajes = [self._agregar_al_carrito(p, self._memoria.talla, 1) for p in self._memoria.sugerencia]
            return "\n".join(mensajes) + "\n" + self._resumen_carrito()
        if not producto and candidatos:
            return Catalogo.texto_ambiguo(candidatos, talla)
        if not producto and msj.categoria:
            return Catalogo.texto_ambiguo(self._catalogo.disponibles(msj.categoria, None, talla), talla)
        objetivo = producto or self._memoria.ultimo_producto
        if not objetivo:
            return "¿Qué producto quieres agregar?"
        return self._pedir_o_agregar(objetivo, talla, msj.cantidad())

    def _responder_ver_carrito(self, msj):
        if "carrito" in msj.claves or "cuanto llevo" in msj.texto or msj.claves & {"total", "resumen"}:
            return self._resumen_carrito()
        return None

    def _responder_ficha(self, msj, producto):
        """Material, cuidados de lavado y medidas ("¿de qué material es el plumón?", "¿cómo se lava la manta?")."""
        tipos = msj.tipos_de_ficha()
        if not tipos:
            return None
        if producto:
            self._memoria.ultimo_producto = producto
        ultimo = self._memoria.ultimo_producto
        categoria_ficha = producto.categoria if producto else msj.categoria or (ultimo.categoria if ultimo else None)
        if "tamano" in msj.claves and not producto and not msj.categoria:
            categoria_ficha = None                   # "¿qué tamaño me conviene?" → guía para elegir
        return self._catalogo.texto_ficha(tipos, producto or (None if msj.categoria else ultimo),
                                          categoria_ficha, msj.talla)

    def _responder_presupuesto_o_temporada(self, msj):
        """Búsqueda con precio máximo ("bajo $10.000"), presupuesto y temporada (se recuerdan entre mensajes)."""
        monto, temporada = msj.monto, msj.temporada
        if monto is not None and re.search(r"\b(bajo|menos de|hasta|menor|maximo)\b", msj.texto):
            return self._catalogo.texto_busqueda(msj, monto, self._memoria.talla)
        if monto is not None or msj.claves & {"presupuesto", "plata", "dinero"}:
            if monto is not None:
                self._memoria.presupuesto = monto
            if temporada:
                self._memoria.temporada = temporada
            if self._memoria.presupuesto is None:
                return "¿Cuál es tu presupuesto? Por ejemplo: \"tengo $30.000\"."
            return self._responder_sugerencia()
        if temporada:
            self._memoria.temporada = temporada
            if self._memoria.presupuesto is not None:
                return self._responder_sugerencia()
            return self._catalogo.texto_temporada(temporada, self._memoria.talla)
        return None

    def _responder_consulta(self, msj, producto, candidatos):
        """Un producto puntual, una búsqueda por categoría o color, destacados, recomendaciones o el catálogo."""
        talla = self._memoria.talla
        if producto:
            return self._responder_producto(producto, talla)
        if msj.categoria or candidatos:
            return self._catalogo.texto_busqueda(msj, None, talla)
        if msj.empieza_con(RAICES_DESTACADOS) or msj.tiene_frase(FRASES_DESTACADOS):
            return self._catalogo.texto_destacados(talla)
        if msj.empieza_con(RAICES_RECOMENDAR):
            return self._catalogo.texto_recomendacion(talla)
        if msj.tiene_frase(FRASES_CATALOGO) or msj.claves & {"catalogo", "categoria"}:
            return self._catalogo.texto_catalogo()
        return None

    def _responder_conversacion(self, msj):
        """Solo dijo el tamaño ("es King"), saludó, agradeció… o habló de otra cosa."""
        if msj.talla:
            anotado = f"Anotado: tu cama es {msj.talla}. Desde ahora te muestro precios y stock de ese tamaño."
            if self._memoria.presupuesto is not None and self._memoria.sugerencia:
                return anotado + "\n" + self._responder_sugerencia()
            ultimo = self._memoria.ultimo_producto
            if ultimo and ultimo.tiene_tallas:
                return anotado + "\n" + self._responder_producto(ultimo, msj.talla)
            return anotado
        if msj.claves & {"hola", "buena", "bueno", "saludo"}:
            return "¡Hola! Soy el asistente de Objetual Diseño. " + AYUDA
        if msj.claves & {"gracia"}:
            return "¡De nada! ¿Te ayudo con algo más?"
        return FUERA_DE_TEMA

    # --- Acciones que usan varias reglas ---

    def _responder_producto(self, producto, talla):
        """Ficha del producto; si no hay stock en ese tamaño, recomienda un sustituto con stock."""
        self._memoria.ultimo_producto = producto
        talla = producto.talla_para(talla)
        lineas = producto.lineas_detalle(talla)
        if producto.stock_de(talla) == 0:
            sustituto = self._catalogo.buscar_sustituto(producto, talla)
            en = f" en {talla}" if talla else ""
            todos = " en todos sus tamaños" if producto.tiene_tallas and not talla else ""
            if sustituto:
                self._memoria.ultimo_producto = sustituto
                lineas.append(f"  Está agotado{todos}. Como alternativa{en} te recomiendo "
                              f"{sustituto.nombre_item(talla)}: {sustituto.texto_precio(talla)}, "
                              f"{sustituto.texto_stock(talla)}.")
        elif producto.tiene_tallas and not talla:
            lineas.append("  " + PREGUNTA_TALLA)
        return "\n".join(lineas)

    def _responder_sugerencia(self):
        """Arma el carrito sugerido. Necesita el tamaño de cama: si aún no se sabe, lo pregunta
        y deja anotado que, apenas llegue, debe armar la sugerencia."""
        presupuesto, temporada, talla = self._memoria.presupuesto, self._memoria.temporada, self._memoria.talla
        para = f" para {NOMBRE_TEMPORADA[temporada]}" if temporada else ""
        if talla is None:
            self._memoria.pendiente_talla = Pendiente("sugerencia")
            return (f"Anotado: {Texto.pesos(presupuesto)}{para}. Las sábanas, plumones, pieceras y cubrecamas cambian "
                    f"de precio según el tamaño de la cama.\n{PREGUNTA_TALLA}")
        sugerencia = self._catalogo.armar_sugerencia(presupuesto, temporada, talla)
        self._memoria.sugerencia = sugerencia
        if not sugerencia:
            return f"Con {Texto.pesos(presupuesto)}{para} no alcanza para ningún producto con stock en {talla}."
        total = sum(p.precio_de(talla) for p in sugerencia)
        lineas = [f"Con {Texto.pesos(presupuesto)}{para} (cama {talla}) te recomiendo:"]
        for p in sugerencia:
            lineas.append(f"  • {p.categoria}: {p.nombre_item(talla)} ... {Texto.pesos(p.precio_de(talla))}")
        lineas.append(f"  Total: {Texto.pesos(total)}  (te sobran {Texto.pesos(presupuesto - total)})")
        lineas.append("Escribe \"agrega la sugerencia\" para pasarla a tu carrito.")
        return "\n".join(lineas)

    def _pedir_o_agregar(self, producto, talla, cantidad, final="", limite=None):
        """
        Agrega un producto al carrito revisando su ESTADO antes:
          1. Si tiene tamaños y no se sabe cuál → muestra el stock de cada tamaño y pregunta.
          2. Si ese tamaño no tiene stock → ofrece el sustituto (misma categoría, mismo tamaño).
          3. Si viene de un regalo (`limite` = presupuesto) y ese tamaño se pasa → avisa antes de agregar.
          4. Si hay stock → lo agrega y muestra el carrito.
        """
        talla = talla or self._memoria.talla
        self._memoria.ultimo_producto = producto
        if producto.tiene_tallas and not talla and producto.stock == 0:
            return self._ofrecer_sustituto(producto, None, cantidad)      # agotado en todos los tamaños
        if producto.tiene_tallas and not talla:
            self._memoria.pendiente_talla = Pendiente("agregar", producto, None, cantidad, final, limite)
            return "\n".join([f"{producto.nombre} viene en {len(producto.variantes)} tamaños:"]
                             + producto.lineas_tallas() + [PREGUNTA_TALLA])
        if limite is not None and producto.stock_de(talla) > 0 and producto.precio_de(talla) * cantidad > limite:
            return self._avisar_sobre_presupuesto(producto, talla, cantidad, limite, final)
        mensaje = self._agregar_al_carrito(producto, talla, cantidad)
        if self._memoria.sustituto_pendiente:
            return mensaje                                 # se ofreció un sustituto y se espera el "sí"
        return mensaje + "\n" + self._resumen_carrito() + final

    def _agregar_al_carrito(self, producto, talla, cantidad):
        """Agrega respetando el stock DEL TAMAÑO. Si ese tamaño está agotado, ofrece un sustituto."""
        talla = producto.talla_para(talla)
        if producto.stock_de(talla) == 0:
            return self._ofrecer_sustituto(producto, talla, cantidad)
        return self._carrito.agregar(producto, talla, cantidad)

    def _ofrecer_sustituto(self, producto, talla, cantidad):
        """El producto (en ese tamaño) no tiene stock: se ofrece el sustituto y se espera el "sí"."""
        talla = producto.talla_para(talla)
        en = f" en {talla}" if talla else ""
        todos = " en todos sus tamaños" if producto.tiene_tallas and not talla else ""
        sustituto = self._catalogo.buscar_sustituto(producto, talla)
        if not sustituto:
            return f"Lo siento, {producto.nombre}{en} está agotado{todos} y no tengo otro producto parecido con stock."
        self._memoria.ultimo_producto = sustituto
        self._memoria.sustituto_pendiente = Pendiente("sustituto", sustituto, talla, cantidad)
        return (f"Lo siento, {producto.nombre}{en} está agotado{todos}. Para no ofrecerte algo que no puedes comprar, "
                f"busqué en {producto.categoria.lower()}{en} con stock y el más parecido es "
                f"{sustituto.nombre_item(talla)}: {sustituto.texto_precio(talla)}, {sustituto.texto_stock(talla)}.\n"
                "¿Lo agrego al carrito?")

    def _avisar_sobre_presupuesto(self, producto, talla, cantidad, limite, final):
        """El tamaño elegido deja el regalo por encima del presupuesto: se avisa ANTES de agregarlo,
        se muestran los tamaños que sí caben y se espera la respuesta del cliente."""
        costo = producto.precio_de(talla) * cantidad
        self._memoria.confirmar_compra = Pendiente("confirmar", producto, talla, cantidad, final)
        lineas = [f"En {talla}, {producto.nombre} cuesta {Texto.pesos(costo)}: {Texto.pesos(costo - limite)} más que "
                  f"tu presupuesto de {Texto.pesos(limite)}."]
        caben = [f"{v.talla} ({Texto.pesos(v.precio * cantidad)})" for v in producto.variantes
                 if v.tiene_stock() and v.precio * cantidad <= limite]
        if caben:
            lineas.append("Dentro de tu presupuesto está en: " + ", ".join(caben) + ".")
        lineas.append(PREGUNTA_SOBRE_PRESUPUESTO)
        return "\n".join(lineas)

    def _item_objetivo(self, producto, categoria, solo_con_tallas):
        """Qué ítem del carrito quiere cambiar el cliente: el producto que nombró, el de la categoría que nombró,
        el último que se mencionó o, si hay uno solo, ese. Devuelve (ítem, ambiguos)."""
        items = [i for i in self._carrito.items if not solo_con_tallas or i.producto.tiene_tallas]
        if producto is not None:
            items = [i for i in items if i.producto is producto]
        elif categoria is not None:
            items = [i for i in items if i.producto.categoria == categoria]
        elif len(items) > 1:
            del_ultimo = [i for i in items if i.producto is self._memoria.ultimo_producto]
            items = del_ultimo or items
        if len(items) == 1:
            return items[0], []
        return None, items

    def _cambiar_talla_item(self, item, talla_nueva):
        """"Cambia el plumón a King": mueve el ítem al nuevo tamaño, revisando el stock de ese tamaño."""
        producto, talla_vieja, cantidad = item.producto, item.talla, item.cantidad
        if talla_vieja == talla_nueva:
            return (f"{producto.nombre_item(talla_nueva)} ya está en tu carrito en ese tamaño.\n"
                    + self._resumen_carrito())
        otro = self._carrito.cantidad_de(producto, talla_nueva)
        if producto.stock_de(talla_nueva) == 0:
            return self._ofrecer_sustituto(producto, talla_nueva, cantidad)
        if otro + cantidad > producto.stock_de(talla_nueva):
            return f"Solo quedan {producto.stock_de(talla_nueva)} unidades de {producto.nombre_item(talla_nueva)}."
        self._carrito.cambiar_talla(item, talla_nueva)
        self._memoria.ultimo_producto = producto
        return f"Cambié {producto.nombre} de {talla_vieja} a {talla_nueva}.\n" + self._resumen_carrito()

    def _fijar_cantidad(self, item, cantidad):
        """"Deja 2 mantas" / "quiero 3 en vez de 1": cambia la cantidad del ítem, revisando el stock."""
        producto, talla = item.producto, item.talla
        if cantidad > producto.stock_de(talla):
            return f"Solo quedan {producto.stock_de(talla)} unidades de {producto.nombre_item(talla)}."
        self._carrito.fijar_cantidad(item, cantidad)
        self._memoria.ultimo_producto = producto
        return f"Listo: ahora tienes {cantidad} × {producto.nombre_item(talla)}.\n" + self._resumen_carrito()

    def _resumen_carrito(self):
        return self._carrito.resumen(self._promocion.descuento, self._memoria.talla)


class Tienda:
    """La tienda es UNA sola: su catálogo, sus clientes y la conexión con Shopify se cargan UNA vez y los
    comparten todas las conversaciones (patrón Singleton). Lo propio de cada conversación (carrito,
    memoria, promoción y regalo) vive en su propio objeto Chatbot."""

    _principal = None

    def __init__(self):
        self.conexion = ConexionShopify()
        self.catalogo = Catalogo(self.conexion)
        self.clientes = RegistroClientes(self.conexion)

    @classmethod
    def principal(cls):
        if cls._principal is None:
            cls._principal = cls()
        return cls._principal


# ===========================================================================
# PROGRAMA PRINCIPAL
# ===========================================================================

def crear_chatbot(tienda=None):
    """Una conversación nueva: un objeto Chatbot nuevo, con su propio carrito y memoria (lo usa pruebas.py)."""
    return Chatbot(tienda if tienda is not None else Tienda.principal())


def main():
    bot = crear_chatbot()
    print("🛏️  Hola, soy el asistente de Objetual Diseño. ¿En qué te ayudo?")
    print("   (escribe \"ayuda\" para ver ejemplos o \"salir\" para terminar)\n")
    while bot.activo:
        try:
            mensaje = input("> ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        print(bot.responder(mensaje))
        print()


if __name__ == "__main__":
    main()
