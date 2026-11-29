import unittest

from web.core.torreta import (
    CONFIRMAR_SALTO,
    ControlTorreta,
    FiltroCentro,
    PASO_MAX,
    VISTOS_MIN,
    _limitar,
)


class FiltroCentroTests(unittest.TestCase):
    def test_requiere_varias_muestras_para_adquirir_objetivo(self):
        filtro = FiltroCentro()

        for _ in range(VISTOS_MIN - 1):
            self.assertIsNone(filtro.actualizar(80, 120))
        self.assertEqual(filtro.actualizar(81, 121), (81.0, 121.0))

    def test_suaviza_pequenas_variaciones(self):
        filtro = FiltroCentro()
        for _ in range(3):
            centro = filtro.actualizar(100, 100)

        filtrado = filtro.actualizar(120, 100)

        self.assertIsNotNone(filtrado)
        self.assertGreater(filtrado[0], centro[0])
        self.assertLess(filtrado[0], 120)

    def test_rechaza_salto_hasta_confirmar_nueva_posicion(self):
        filtro = FiltroCentro()
        for _ in range(VISTOS_MIN):
            centro = filtro.actualizar(70, 100)

        for i in range(CONFIRMAR_SALTO - 1):
            self.assertIsNone(filtro.actualizar(230 + 2 * i, 100))
        nuevo_centro = filtro.actualizar(231, 99)

        self.assertIsNotNone(nuevo_centro)
        self.assertGreater(nuevo_centro[0], centro[0] + 100)

    def test_perdida_requiere_nueva_adquisicion_estable(self):
        filtro = FiltroCentro()
        for _ in range(VISTOS_MIN):
            filtro.actualizar(100, 100)

        filtro.reiniciar()

        for _ in range(VISTOS_MIN - 1):
            self.assertIsNone(filtro.actualizar(220, 100))
        self.assertEqual(filtro.actualizar(221, 100), (221.0, 100.0))

    def test_alternar_dos_rostros_no_mueve_el_centro_aceptado(self):
        filtro = FiltroCentro()
        for _ in range(3):
            centro = filtro.actualizar(70, 100)

        for x in (230, 72, 232, 68, 228, 71):
            centro_filtrado = filtro.actualizar(x, 100)
            if centro_filtrado is not None:
                self.assertLess(abs(centro_filtrado[0] - centro[0]), 10)

        self.assertLess(abs(filtro.x - centro[0]), 1)
        self.assertEqual(filtro.y, centro[1])


class LimiteVelocidadTests(unittest.TestCase):
    def test_correccion_por_ciclo_limitada_en_ambos_sentidos(self):
        self.assertEqual(_limitar(100), PASO_MAX)
        self.assertEqual(_limitar(-100), -PASO_MAX)
        self.assertEqual(_limitar(0.2), 0.2)


class EventosFalsos:
    def __init__(self):
        self.lista = []

    def agregar(self, texto, tipo):
        self.lista.append((texto, tipo))


class SerieFalsa:
    def __init__(self):
        self.cerrada = False

    def close(self):
        self.cerrada = True


class ConexionTorretaTests(unittest.TestCase):
    def test_puerto_desaparecido_fuerza_reconexion(self):
        eventos = EventosFalsos()
        torreta = ControlTorreta(eventos)
        serie = SerieFalsa()
        torreta._serie = serie
        torreta.conectada = True
        torreta.puerto = "/dev/ttyUSB-inexistente"

        torreta._revisar_conexion()

        self.assertFalse(torreta.conectada)
        self.assertIsNone(torreta.puerto)
        self.assertIsNone(torreta._serie)
        self.assertTrue(serie.cerrada)
        self.assertTrue(eventos.lista)

    def test_fallo_de_escritura_cierra_el_puerto(self):
        eventos = EventosFalsos()
        torreta = ControlTorreta(eventos)
        serie = SerieFalsa()
        torreta._serie = serie
        torreta.conectada = True
        torreta.puerto = "/dev/null"
        torreta._fallo_serie = True

        torreta._revisar_conexion()

        self.assertFalse(torreta.conectada)
        self.assertIsNone(torreta.puerto)
        self.assertTrue(serie.cerrada)


if __name__ == "__main__":
    unittest.main()
