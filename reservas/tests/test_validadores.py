import json

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from reservas.core.middleware import LimiteTamanoComprobanteMiddleware
from reservas.core.validadores import (
    TAMANO_MAXIMO_COMPROBANTE,
    normalizar_telefono_internacional,
    validar_comprobante,
)


class TelefonoInternacionalTest(SimpleTestCase):
    def test_normaliza_formato_internacional_con_separadores(self):
        self.assertEqual(
            normalizar_telefono_internacional("+54 9 (11) 2233-4455"),
            "+5491122334455",
        )

    def test_permite_telefono_vacio_opcional(self):
        self.assertEqual(normalizar_telefono_internacional("  "), "")

    def test_rechaza_numero_local_o_formato_internacional_invalido(self):
        for telefono in ("1122334455", "+0 11 2233 4455", "+1234567", "+1" + "2" * 15):
            with self.subTest(telefono=telefono), self.assertRaises(ValidationError):
                normalizar_telefono_internacional(telefono)


class ValidadoresComprobanteTest(SimpleTestCase):
    def test_acepta_firmas_pdf_jpg_jpeg_y_png(self):
        casos = (
            ("comprobante.pdf", b"%PDF-1.7"),
            ("comprobante.jpg", b"\xff\xd8\xff"),
            ("comprobante.jpeg", b"\xff\xd8\xff"),
            ("comprobante.png", b"\x89PNG\r\n\x1a\n"),
        )

        for nombre, contenido in casos:
            with self.subTest(nombre=nombre):
                archivo = SimpleUploadedFile(nombre, contenido)
                self.assertEqual(validar_comprobante(archivo), nombre)

    def test_rechaza_extension_no_permitida(self):
        archivo = SimpleUploadedFile("comprobante.gif", b"GIF89a")

        with self.assertRaises(ValidationError):
            validar_comprobante(archivo)

    def test_rechaza_firma_que_no_coincide_con_extension(self):
        casos = (
            ("comprobante.pdf", b"\x89PNG\r\n\x1a\n"),
            ("comprobante.jpeg", b"\x89PNG\r\n\x1a\n"),
        )
        for nombre, contenido in casos:
            with self.subTest(nombre=nombre):
                archivo = SimpleUploadedFile(nombre, contenido)

                with self.assertRaises(ValidationError):
                    validar_comprobante(archivo)

    def test_rechaza_archivos_vacios_y_mayores_a_10_mb(self):
        archivos = (
            SimpleUploadedFile("vacio.pdf", b""),
            SimpleUploadedFile(
                "grande.pdf",
                b"%PDF-" + b"x" * TAMANO_MAXIMO_COMPROBANTE,
            ),
        )

        for archivo in archivos:
            with self.subTest(nombre=archivo.name), self.assertRaises(ValidationError):
                validar_comprobante(archivo)


@override_settings(MAX_COMPROBANTE_REQUEST_BYTES=1024)
class LimiteTamanoComprobanteMiddlewareTest(SimpleTestCase):
    def test_rechaza_cuerpo_sobredimensionado_antes_de_procesar_la_vista(self):
        request = RequestFactory().post(
            "/api/publico/turnos/codigo/comprobante/",
            data=b"archivo",
            content_type="application/octet-stream",
        )
        request.META["CONTENT_LENGTH"] = "1025"
        middleware = LimiteTamanoComprobanteMiddleware(
            lambda request: HttpResponse("La vista no debe ejecutarse.")
        )

        respuesta = middleware(request)

        self.assertEqual(respuesta.status_code, 413)
        self.assertEqual(
            json.loads(respuesta.content)["error"]["code"],
            "file_too_large",
        )

    def test_deja_pasar_cuerpo_dentro_del_limite(self):
        request = RequestFactory().post(
            "/api/publico/turnos/codigo/comprobante/",
            data=b"archivo",
            content_type="application/octet-stream",
        )
        request.META["CONTENT_LENGTH"] = "1024"
        middleware = LimiteTamanoComprobanteMiddleware(
            lambda request: HttpResponse("ok")
        )

        respuesta = middleware(request)

        self.assertEqual(respuesta.status_code, 200)
