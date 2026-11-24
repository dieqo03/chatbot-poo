"""
Interfaz web del chatbot de Objetual Diseño — VERSIÓN ORIENTADA A OBJETOS (POO)
===============================================================================

Capa de presentación: levanta un servidor web y muestra el chat (web/index.html, sin cambios). Toda la
lógica está en `chatbot_poo.py`: este archivo le pasa cada mensaje al Chatbot de ese visitante y convierte
la respuesta en burbujas, tarjetas de producto, botones rápidos y el panel del carrito.

También está escrito en POO:
  · ServidorChat ES la aplicación web (tiene el método __call__ de WSGI) y guarda las conversaciones
    abiertas como atributo (self._sesiones), no en una variable global.
  · Sesion: la conversación de UN visitante (su propio objeto Chatbot, con su propio carrito).
  · Presentador: convierte el texto del chatbot en lo que dibuja la pantalla del chat.
  · Herencia: ManejadorSilencioso hereda de WSGIRequestHandler y redefine log_message() para no llenar
    la consola; ServidorWSGIExclusivo hereda de WSGIServer para que en Windows un puerto ocupado dé error.

Mismas rutas que servidor.py (lo revisa `python probar_servidor.py --archivo servidor_poo.py`):
    GET  /             → la pantalla del chat (web/index.html)
    GET  /salud        → "ok" (Render lo usa para saber que el servicio está vivo)
    POST /api/inicio   → {"sesion": "<id anterior o null>"}: continúa la conversación o crea una nueva
    POST /api/mensaje  → {"sesion": "<id>", "mensaje": "<texto>"}

Uso:
    python servidor_poo.py                  → abre http://localhost:8080 (si está ocupado, prueba 8081, 8082…)
    python servidor_poo.py 9000             → usa otro puerto
    python servidor_poo.py --sin-navegador  → no abre el navegador
En Render (o cualquier servidor que defina la variable PORT) escucha en 0.0.0.0:PORT y no abre navegador.
"""

import json
import os
import sys
import time
import uuid
import webbrowser
from wsgiref import simple_server

from chatbot_poo import (CARPETA, CODIGO_PRIMERA_COMPRA, COSTO_ENVIO, ENVIO_GRATIS_DESDE, PREGUNTA_CANJE,
                         PREGUNTA_REGALO, PREGUNTA_TALLA, TALLAS, Chatbot, ConexionShopify, Texto, Tienda)

# ===========================================================================
# CONFIGURACIÓN (constantes)
# ===========================================================================

CARPETA_WEB = os.path.join(CARPETA, "web")
LARGO_MAXIMO_MENSAJE = 500
PUERTO_INICIAL = 8080
PUERTOS_A_PROBAR = 10        # si el 8080 está ocupado (por ejemplo, otro servidor abierto), prueba 8081…8089
MAXIMO_SESIONES = 300        # si se llena, se borra la que lleva más tiempo sin usarse
SEGUNDOS_SESION = 2 * 60 * 60   # una conversación sin uso por 2 horas se borra

BIENVENIDA = ("¡Hola! Soy el asistente de Objetual Diseño. Puedo recomendarte productos según tu "
              "presupuesto o la temporada, contarte precios y stock, y validar tu descuento "
              "de primera compra. ¿En qué te ayudo?")
DE_VUELTA = "¡Hola de nuevo! Tu carrito sigue guardado. ¿En qué más te ayudo?"

CHIPS_INICIO = ["¿Qué venden?", "Busco un regalo de cumpleaños", "Tengo $40.000 para el invierno",
                "¿Qué me sirve para el verano?", "¿Tienen ofertas?", "Es mi primera compra"]

# Líneas que informan una acción sobre el carrito: no generan tarjetas de producto.
ACCIONES = ("Agregué", "Quité", "Solo quedan", "Vacié")


# ===========================================================================
# CLASES
# ===========================================================================

class ManejadorSilencioso(simple_server.WSGIRequestHandler):
    """Igual que el manejador de wsgiref, pero sin escribir cada petición en la consola (limpia para la demo)."""

    def log_message(self, *argumentos):
        return None


class ServidorWSGIExclusivo(simple_server.WSGIServer):
    """En Windows, Python permite por defecto que DOS servidores usen el mismo puerto y el navegador puede
    terminar hablando con uno antiguo. Con esta clase, un puerto ocupado da error y se prueba el siguiente."""

    allow_reuse_address = False


class Sesion:
    """La conversación de UN visitante: su propio Chatbot (y por lo tanto su propio carrito y memoria)."""

    def __init__(self, bot):
        self.bot = bot
        self.ultimo_uso = time.time()

    def usar(self):
        self.ultimo_uso = time.time()

    def vencida(self, ahora):
        return ahora - self.ultimo_uso > SEGUNDOS_SESION

    def reiniciar(self, bot):
        """El visitante se despidió y volvió a escribir: empieza una conversación nueva."""
        self.bot = bot


class Presentador:
    """Convierte la respuesta de texto del chatbot en lo que dibuja la pantalla del chat:
    burbuja (líneas de texto), tarjetas de producto, botones rápidos (chips) y el panel del carrito."""

    def __init__(self, catalogo):
        # Del nombre más largo al más corto, para que un nombre corto no "gane" dentro de uno largo
        self._productos_por_nombre = sorted(catalogo.productos, key=lambda p: -len(p.nombre))

    @staticmethod
    def tarjeta(producto, talla):
        """Tarjeta del producto con el precio y el stock del tamaño de cama del cliente
        (o "desde $X" y el stock total si todavía no se sabe el tamaño)."""
        return {"nombre": producto.nombre, "precio": producto.texto_precio(talla),
                "categoria": producto.categoria, "stock": producto.stock_de(talla),
                "estado_stock": producto.texto_stock(talla), "imagen": producto.imagen,
                "url": producto.url}

    def productos_en(self, linea):
        """Productos cuyo nombre aparece en la línea, en orden de aparición."""
        encontrados = []                 # pares (posición, producto)
        restante = linea
        for producto in self._productos_por_nombre:
            posicion = restante.find(producto.nombre)
            if posicion != -1:
                encontrados.append((posicion, producto))
                restante = restante.replace(producto.nombre, "·" * len(producto.nombre))
        return [producto for _, producto in sorted(encontrados, key=lambda par: par[0])]

    def preparar(self, texto, talla):
        """Separa la respuesta en líneas de burbuja y tarjetas de producto."""
        burbuja, tarjetas, vistos = [], [], set()
        en_carrito = False
        for linea in texto.split("\n"):
            if linea.startswith("Tu carrito:"):
                en_carrito = True
            if linea.startswith("Para llegar al envío gratis"):
                en_carrito = False                         # la sugerencia sí lleva tarjeta con "Agregar"
            if linea.strip().startswith("Ver en la tienda:"):
                continue                                   # la tarjeta ya tiene el enlace
            if linea.startswith('Escribe "agrega la sugerencia"'):
                continue                                   # hay un botón rápido para eso
            nombrados = [] if en_carrito or linea.startswith(ACCIONES) else self.productos_en(linea)
            for producto in nombrados:
                if producto.handle not in vistos:
                    vistos.add(producto.handle)
                    tarjetas.append(self.tarjeta(producto, talla))
            if nombrados:
                es_vineta = linea.strip().startswith("•")
                es_cabecera = (linea.startswith(nombrados[0].nombre)
                               and (" — $" in linea or " — desde $" in linea))
                if es_vineta or es_cabecera:
                    continue                               # la línea queda representada por la tarjeta
            burbuja.append(linea)
        return burbuja, tarjetas

    @staticmethod
    def chips_para(texto, tarjetas, bot):
        """Botones de respuesta rápida según el contexto de la conversación."""
        memoria, promocion = bot.memoria, bot.promocion
        if PREGUNTA_REGALO in texto:
            return ["Agrégalo", "Otra recomendación", "Le gusta el azul", "Ver mi carrito"]
        if PREGUNTA_TALLA in texto:
            return list(TALLAS)
        if texto.endswith("¿Lo agrego igual o prefieres otra recomendación?"):
            return ["Agrégalo igual", "Otra recomendación", "Ver mi carrito"]
        if texto.endswith("¿Lo agrego al carrito?"):
            return ["Sí, agrégalo", "No, gracias", "Ver mi carrito"]
        if "Este enlace lleva tu carrito al pago" in texto:
            return ["Ver mi carrito", "¿Qué medios de pago aceptan?", "Vaciar carrito"]
        if "aún no hay nada que pagar" in texto:
            return ["¿Qué venden?", "Tengo $30.000", "Busco un regalo de cumpleaños"]
        if texto.startswith("En Objetual Diseño vendemos"):
            return ["¿Qué plumones tienen?", "¿Qué cojines tienen?", "¿Qué me recomiendas?", "¿Tienen ofertas?"]
        if "Para recomendarte algo a tu medida" in texto:
            return ["Tengo $30.000", "Para el invierno", "Busco un regalo de cumpleaños"]
        if texto.startswith("Promociones vigentes"):
            return ["mi correo es cliente.nuevo@prueba.cl", "¿Qué venden?", "¿Cuánto cuesta el envío?"]
        if texto.startswith("No vendemos"):
            return ["¿Qué cojines tienen?", "¿Qué venden?", "¿Qué me recomiendas?"]
        if texto.startswith("Tamaños de cama"):
            return ["Mi cama es de 140", "2 plazas", "King", "Super King"]
        if texto.startswith(("Material de", "Cuidados de lavado", "Medidas de")):
            return ["¿De qué material es?", "¿Cómo se lava?", "¿Cuánto mide?", "Agrégalo"]
        if "¿Qué te gustaría regalar?" in texto:
            return ["Una manta", "Unos cojines", "Un plumón", "Una manta, tengo $20.000", "No sé"]
        if "¿De qué color?" in texto:
            return ["Azul", "Verde", "Tonos pastel", "Sin preferencia"]
        if "¿Cuánto quieres gastar?" in texto:
            return ["Tengo $10.000", "Tengo $20.000", "Tengo $30.000", "No sé"]
        if "otra opción de regalo" in texto or texto.startswith("Ya te mostré todas"):
            return ["Otra recomendación", "Tengo $30.000", "Ver mi carrito"]
        if PREGUNTA_CANJE in texto:
            return ["Canjear ahora", "Más tarde"]
        if texto.startswith("¡Listo!"):
            return ["Ver mi carrito", "Tengo $40.000 para el invierno", "¿Qué cojines tienen?"]
        if "te lo guardo" in texto:
            return ["Tengo $40.000 para el invierno", "¿Qué cojines tienen?", "Ver mi carrito"]
        if "Escríbeme tu correo" in texto:
            return ["mi correo es cliente.nuevo@prueba.cl", "mi correo es cliente.frecuente@prueba.cl"]
        if "te recomiendo:" in texto and "Total:" in texto:
            otra = "¿Y para el invierno?" if memoria.temporada == "verano" else "¿Y para el verano?"
            chips = ["Agrega la sugerencia", otra, "Ver mi carrito"]
            return chips if promocion.correo else chips + ["Es mi primera compra"]
        if texto.startswith("Para ") and "te recomiendo:" in texto:
            return ["Tengo $30.000", "Tengo $50.000"]
        if "Ver en la tienda:" in texto and memoria.ultimo_producto is not None:
            categoria = memoria.ultimo_producto.categoria.lower()
            return ["Agrégalo", "¿Qué " + categoria + " tienen?", "Ver mi carrito"]
        if "Tu carrito:" in texto:
            if promocion.descuento:
                return ["Ir a pagar", "Canjear descuento", "Ver mi carrito", "Vaciar carrito"]
            if promocion.correo:
                return ["Ir a pagar", "Ver mi carrito", "Vaciar carrito"]
            return ["Ir a pagar", "Es mi primera compra", "Ver mi carrito", "Vaciar carrito"]
        if tarjetas:
            return ["Ver mi carrito", "Tengo $40.000 para el invierno"]
        return list(CHIPS_INICIO)

    @staticmethod
    def carrito_para(bot):
        """Panel del carrito. Cada producto lleva su variante_id: con eso la tienda lo copia a su carrito real."""
        carrito, porcentaje = bot.carrito, bot.promocion.descuento
        items = [{"nombre": item.nombre, "cantidad": item.cantidad, "precio": Texto.pesos(item.subtotal),
                  "imagen": item.producto.imagen, "variante_id": item.variante_id}
                 for item in carrito.items]
        subtotal, descuento, total = carrito.totales(porcentaje)
        if total >= ENVIO_GRATIS_DESDE:
            envio = "Gratis"
        else:
            envio = (Texto.pesos(COSTO_ENVIO) + " · faltan " + Texto.pesos(ENVIO_GRATIS_DESDE - total)
                     + " para envío gratis")
        return {"items": items, "unidades": carrito.unidades, "subtotal": Texto.pesos(subtotal),
                "descuento_pct": porcentaje, "descuento": Texto.pesos(descuento),
                "total": Texto.pesos(total), "codigo": CODIGO_PRIMERA_COMPRA if porcentaje else "", "envio": envio}


class ServidorChat:
    """La aplicación web. Guarda una Sesion (un Chatbot) por visitante: cada uno con su propio carrito,
    sin mezclarse (computador, celular y profesor a la vez). La Tienda (catálogo y clientes) es compartida."""

    def __init__(self, tienda=None):
        self._tienda = tienda if tienda is not None else Tienda.principal()
        self._presentador = Presentador(self._tienda.catalogo)
        self._sesiones = {}                  # id de sesión → Sesion

    # --- Conversaciones separadas por visitante ---

    def _nuevo_chatbot(self):
        return Chatbot(self._tienda)

    def _limpiar_sesiones(self):
        """Borra las conversaciones vencidas y, si siguen siendo demasiadas, la que lleva más tiempo sin usarse."""
        ahora = time.time()
        for id_sesion in [i for i, sesion in self._sesiones.items() if sesion.vencida(ahora)]:
            del self._sesiones[id_sesion]
        while len(self._sesiones) >= MAXIMO_SESIONES:
            mas_antigua = min(self._sesiones, key=lambda i: self._sesiones[i].ultimo_uso)
            del self._sesiones[mas_antigua]

    def _crear_sesion(self):
        self._limpiar_sesiones()
        id_sesion = uuid.uuid4().hex
        self._sesiones[id_sesion] = Sesion(self._nuevo_chatbot())
        return id_sesion

    def _usar_sesion(self, id_sesion):
        """La conversación de este visitante. Si no existe (por ejemplo, porque el servidor se reinició),
        crea una nueva. Devuelve el id que quedó en uso."""
        if id_sesion in self._sesiones:
            self._sesiones[id_sesion].usar()
            return id_sesion
        return self._crear_sesion()

    # --- Rutas ---

    def iniciar_conversacion(self, id_previo):
        """Si el visitante ya tenía una conversación abierta (por ejemplo, cambió de página en la tienda y la
        ventana flotante se recargó), la continúa; si no, crea una nueva."""
        if id_previo in self._sesiones:
            self._usar_sesion(id_previo)
            bot = self._sesiones[id_previo].bot
            if bot.activo:
                return {"sesion": id_previo, "continuada": True, "burbuja": [DE_VUELTA], "tarjetas": [],
                        "chips": list(CHIPS_INICIO), "carrito": self._presentador.carrito_para(bot)}
        id_sesion = self._crear_sesion()
        return {"sesion": id_sesion, "continuada": False, "burbuja": [BIENVENIDA], "tarjetas": [],
                "chips": list(CHIPS_INICIO), "carrito": self._presentador.carrito_para(self._sesiones[id_sesion].bot)}

    def procesar(self, id_sesion, mensaje):
        id_sesion = self._usar_sesion(id_sesion)
        sesion = self._sesiones[id_sesion]
        if not sesion.bot.activo:            # si se despidió, empieza una conversación nueva
            sesion.reiniciar(self._nuevo_chatbot())
        bot = sesion.bot
        texto = bot.responder(mensaje)
        burbuja, tarjetas = self._presentador.preparar(texto, bot.memoria.talla)
        return {"sesion": id_sesion, "burbuja": burbuja, "tarjetas": tarjetas,
                "chips": self._presentador.chips_para(texto, tarjetas, bot),
                "carrito": self._presentador.carrito_para(bot)}

    @staticmethod
    def _leer_json(entorno):
        """Lee el cuerpo de la petición. Devuelve el diccionario, o None si no es JSON válido."""
        try:
            largo = int(entorno.get("CONTENT_LENGTH") or 0)
            cuerpo = entorno["wsgi.input"].read(largo)
            if not cuerpo:
                return {}
            datos = json.loads(cuerpo)
        except ValueError:
            return None
        return datos if isinstance(datos, dict) else None

    @staticmethod
    def _id_sesion(datos):
        sesion = datos.get("sesion")
        return "" if sesion is None else str(sesion)[:64]

    @staticmethod
    def _mensaje(datos):
        return str(datos["mensaje"])[:LARGO_MAXIMO_MENSAJE] if "mensaje" in datos else ""

    def _responder_api(self, ruta, entorno):
        datos = self._leer_json(entorno)
        if datos is None:
            return "400 Bad Request", {"error": "JSON invalido"}
        if ruta == "/api/inicio":
            return "200 OK", self.iniciar_conversacion(self._id_sesion(datos))
        return "200 OK", self.procesar(self._id_sesion(datos), self._mensaje(datos))

    def __call__(self, entorno, responder_http):
        """Aplicación WSGI: recibe cada petición del navegador y devuelve la respuesta."""
        metodo, ruta = entorno["REQUEST_METHOD"], entorno["PATH_INFO"]
        codigo, tipo = "200 OK", "application/json; charset=utf-8"
        if metodo == "GET" and ruta == "/salud":
            cuerpo = "ok".encode("utf-8")            # Render (y un "despertador") revisan que esté funcionando
            tipo = "text/plain; charset=utf-8"
        elif metodo == "GET" and ruta in ("/", "/index.html"):
            with open(os.path.join(CARPETA_WEB, "index.html"), "rb") as archivo:
                cuerpo = archivo.read()
            tipo = "text/html; charset=utf-8"
        elif metodo == "POST" and ruta in ("/api/inicio", "/api/mensaje"):
            codigo, respuesta = self._responder_api(ruta, entorno)
            cuerpo = json.dumps(respuesta, ensure_ascii=False).encode("utf-8")
        else:
            codigo, cuerpo, tipo = "404 Not Found", "No encontrado".encode("utf-8"), "text/plain; charset=utf-8"
        responder_http(codigo, [("Content-Type", tipo), ("Content-Length", str(len(cuerpo))),
                                ("Cache-Control", "no-store")])
        return [cuerpo]

    # --- Poner el servidor a escuchar ---

    @staticmethod
    def _informar_conexion():
        if ConexionShopify.credenciales() is not None:
            print("Conexión con Shopify: ACTIVADA (clientes y stock en vivo).")
        else:
            print("Conexión con Shopify: sin credenciales (uso clientes de prueba y el stock de productos.json).")

    def escuchar_en_render(self, puerto):
        """En Render: escucha en 0.0.0.0 y en el puerto que indica la variable PORT."""
        servidor = simple_server.make_server("0.0.0.0", puerto, self, handler_class=ManejadorSilencioso)
        print("Chatbot de Objetual Diseño (versión orientada a objetos) escuchando en 0.0.0.0:" + str(puerto))
        self._informar_conexion()
        servidor.serve_forever()

    def _abrir(self, puerto_inicial):
        """Abre el servidor en el primer puerto libre desde `puerto_inicial`. Devuelve (servidor, puerto)
        o (None, None) si todos están ocupados."""
        clase = ServidorWSGIExclusivo if os.name == "nt" else simple_server.WSGIServer
        for puerto in range(puerto_inicial, puerto_inicial + PUERTOS_A_PROBAR):
            try:
                return simple_server.make_server("127.0.0.1", puerto, self, server_class=clase,
                                                 handler_class=ManejadorSilencioso), puerto
            except OSError:
                print("El puerto " + str(puerto) + " está ocupado (¿otro servidor abierto?). Pruebo el siguiente.")
        return None, None

    def escuchar_en_local(self, argumentos):
        """En tu computador: http://localhost:8080 (o el siguiente puerto libre) y abre el navegador."""
        puertos = [int(a) for a in argumentos if a.isdigit()]
        servidor, puerto = self._abrir(puertos[0] if puertos else PUERTO_INICIAL)
        if servidor is None:
            print("No encontré un puerto libre. Cierra los otros servidores (Ctrl + C) y vuelve a intentarlo.")
            return
        url = "http://localhost:" + str(puerto)
        print("Chatbot de Objetual Diseño (versión orientada a objetos) funcionando en " + url)
        self._informar_conexion()
        print("Presiona Ctrl + C para detenerlo.")
        if "--sin-navegador" not in argumentos:
            webbrowser.open(url)        # el servidor ya escucha: el navegador espera hasta que atienda
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            print("\nServidor detenido.")


# ===========================================================================
# PROGRAMA PRINCIPAL
# ===========================================================================

def main():
    servidor = ServidorChat()
    if os.environ.get("PORT", "").isdigit():
        servidor.escuchar_en_render(int(os.environ["PORT"]))
    else:
        servidor.escuchar_en_local(sys.argv[1:])


if __name__ == "__main__":
    main()
