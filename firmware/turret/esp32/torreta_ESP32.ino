#include <ESP32Servo.h>

// ============================================================
//  TORRETA PAN / TILT CON ESP32 WROOM-32D
//  Protocolo Serial: 115200 baudios, 8N1
//
//    "PAN,TILT\n"  -> angulos absolutos. Ejemplo: "90,90\n"
//    "w" / "s"     -> inclinar arriba / abajo (modo manual)
//    "a" / "d"     -> girar izquierda / derecha (modo manual)
//    "c"           -> centrar la torreta (90,90)
//    "i"           -> imprimir la posicion actual
//
//  Los scripts de Python (seg_ros.py y seguir_figura_linea.py)
//  envian "PAN,TILT\n", por eso el firmware acepta ese formato.
// ============================================================

Servo servoPan;   // Motor giro horizontal (Izquierda / Derecha)
Servo servoTilt;  // Motor inclinacion vertical (Arriba / Abajo)

// Pines de senal conectados al ESP32
const int PIN_PAN  = 18;
const int PIN_TILT = 19;

// Limites de seguridad mecanica (los mismos que usan los scripts Python)
const int PAN_MIN  = 10;
const int PAN_MAX  = 170;
const int TILT_MIN = 20;
const int TILT_MAX = 160;

// Posicion inicial centrada
int anguloPan  = 90;
int anguloTilt = 90;

// Grados que avanza por cada pulso de tecla en modo manual
const int paso = 4;

// Acumulador de la linea que llega por el puerto Serie
String linea = "";

// Devuelve true si el texto es un numero entero (admite signo)
bool esEntero(const String &texto) {
  if (texto.length() == 0) return false;
  int i = 0;
  if (texto[0] == '-' || texto[0] == '+') i = 1;
  if (i >= (int)texto.length()) return false;
  for (; i < (int)texto.length(); i++) {
    if (texto[i] < '0' || texto[i] > '9') return false;
  }
  return true;
}

// Mueve ambos servos aplicando los limites de seguridad
void moverA(int pan, int tilt) {
  anguloPan  = constrain(pan, PAN_MIN, PAN_MAX);
  anguloTilt = constrain(tilt, TILT_MIN, TILT_MAX);
  servoPan.write(anguloPan);
  servoTilt.write(anguloTilt);
}

// Interpreta una linea completa recibida por Serial
void procesarLinea(String texto) {
  texto.trim();
  if (texto.length() == 0) return;

  int coma = texto.indexOf(',');

  // --- Formato "PAN,TILT" enviado por Python ---
  if (coma > 0) {
    String partePan  = texto.substring(0, coma);
    String parteTilt = texto.substring(coma + 1);
    partePan.trim();
    parteTilt.trim();

    if (esEntero(partePan) && esEntero(parteTilt)) {
      moverA(partePan.toInt(), parteTilt.toInt());
    }
    return;
  }

  // --- Comandos manuales de una sola letra ---
  if (texto.length() == 1) {
    char tecla = tolower(texto[0]);
    if (tecla == 'w') {
      moverA(anguloPan, anguloTilt + paso);       // ARRIBA
    } else if (tecla == 's') {
      moverA(anguloPan, anguloTilt - paso);       // ABAJO
    } else if (tecla == 'a') {
      moverA(anguloPan + paso, anguloTilt);       // IZQUIERDA
    } else if (tecla == 'd') {
      moverA(anguloPan - paso, anguloTilt);       // DERECHA
    } else if (tecla == 'c') {
      moverA(90, 90);                             // CENTRAR
    } else if (tecla == 'i') {
      Serial.print("Posicion actual: ");
      Serial.print(anguloPan);
      Serial.print(",");
      Serial.println(anguloTilt);
    }
  }
}

void setup() {
  Serial.begin(115200);

  // Asignar pines a los servomotores.
  // Rango 500-2400 us: seguro para SG90 / MG90S.
  servoPan.attach(PIN_PAN, 500, 2400);
  servoTilt.attach(PIN_TILT, 500, 2400);

  // Ubicar la torreta en el centro al encender
  moverA(90, 90);

  Serial.println("Torreta ESP32 lista.");
  Serial.println("Envia \"PAN,TILT\\n\" (ej. 90,90) o usa W/A/S/D/C.");
}

void loop() {
  // Lee todos los bytes disponibles y arma lineas terminadas en \n o \r
  while (Serial.available() > 0) {
    char c = Serial.read();

    if (c == '\n' || c == '\r') {
      if (linea.length() > 0) {
        procesarLinea(linea);
        linea = "";
      }
    } else if (linea.length() < 32) {
      // Limita el tamano para no llenar la memoria con datos basura
      linea += c;
    } else {
      linea = "";
    }
  }
}
