#include <Arduino.h>
#include "esp_camera.h"
#include <WiFi.h>

// ===========================
// Select camera model in board_config.h
// ===========================
#include "board_config.h"

// ===========================
// Enter your WiFi credentials
// ===========================
// Ojo: el nombre real de la red termina en un espacio
const char *ssid = "YOUR_WIFI_SSID";
const char *password = "YOUR_WIFI_PASSWORD";

void startCameraServer();
void setupLedFlash();

// Muestra el motivo de cada desconexión WiFi (ayuda a diagnosticar)
void eventoWiFi(WiFiEvent_t evento, WiFiEventInfo_t info) {
  if (evento == ARDUINO_EVENT_WIFI_STA_DISCONNECTED) {
    uint8_t motivo = info.wifi_sta_disconnected.reason;
    Serial.printf("\n[WiFi] Desconectado, motivo %u", motivo);
    if (motivo == WIFI_REASON_NO_AP_FOUND) {
      Serial.print(" (no encuentra la red)");
    } else if (motivo == WIFI_REASON_AUTH_FAIL || motivo == WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT ||
               motivo == WIFI_REASON_HANDSHAKE_TIMEOUT) {
      Serial.print(" (contrasena incorrecta o seguridad incompatible)");
    } else if (motivo == WIFI_REASON_BEACON_TIMEOUT || motivo == WIFI_REASON_ASSOC_FAIL) {
      Serial.print(" (senal debil o perdida)");
    }
    Serial.println();
  }
}

// Escanea las redes visibles para comprobar si la cámara ve la red y con qué señal
void escanearRedes() {
  Serial.println("Redes visibles desde la camara:");
  int n = WiFi.scanNetworks();
  for (int i = 0; i < n; i++) {
    Serial.printf("  %-28s canal %2d  RSSI %4d dBm%s\n", WiFi.SSID(i).c_str(), WiFi.channel(i),
                  WiFi.RSSI(i), WiFi.SSID(i) == ssid ? "  <-- objetivo" : "");
  }
  if (n <= 0) {
    Serial.println("  (ninguna: revisa la antena)");
  }
  WiFi.scanDelete();
}

void setup() {
  Serial.begin(115200);
  Serial.setDebugOutput(true);
  Serial.println();
 
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.frame_size = FRAMESIZE_VGA;
  config.pixel_format = PIXFORMAT_JPEG;  // for streaming
  //config.pixel_format = PIXFORMAT_RGB565; // for face detection/recognition
  config.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
  config.fb_location = CAMERA_FB_IN_PSRAM;
  config.jpeg_quality = 12;
  config.fb_count = 1;

  // if PSRAM IC present, init with UXGA resolution and higher JPEG quality
  //                      for larger pre-allocated frame buffer.
  if (config.pixel_format == PIXFORMAT_JPEG) {
    if (psramFound()) {
      config.jpeg_quality = 10;
      config.fb_count = 2;
      config.grab_mode = CAMERA_GRAB_LATEST;
    } else {
      // Limit the frame size when PSRAM is not available
      config.frame_size = FRAMESIZE_SVGA;
      config.fb_location = CAMERA_FB_IN_DRAM;
    }
  } else {
    // Best option for face detection/recognition
    config.frame_size = FRAMESIZE_240X240;
#if CONFIG_IDF_TARGET_ESP32S3
    config.fb_count = 2;
#endif
  }

#if defined(CAMERA_MODEL_ESP_EYE)
  pinMode(13, INPUT_PULLUP);
  pinMode(14, INPUT_PULLUP);
#endif

  // camera init
  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("Camera init failed with error 0x%x", err);
    return;
  }

  sensor_t *s = esp_camera_sensor_get();
  // initial sensors are flipped vertically and colors are a bit saturated
  if (s->id.PID == OV3660_PID) {
    s->set_vflip(s, 1);        // flip it back
    s->set_brightness(s, 1);   // up the brightness just a bit
    s->set_saturation(s, -2);  // lower the saturation
  }
  
 
  // Resolución y calidad iniciales para streaming fluido.
  // QVGA (320x240) da más FPS y menos latencia que VGA.
  s->set_framesize(s, FRAMESIZE_QVGA);
  s->set_quality(s, 15);

#if defined(CAMERA_MODEL_M5STACK_WIDE) || defined(CAMERA_MODEL_M5STACK_ESP32CAM)
  s->set_vflip(s, 1);
  s->set_hmirror(s, 1);
#endif

#if defined(CAMERA_MODEL_ESP32S3_EYE)
  s->set_vflip(s, 1);
#endif

// Setup LED FLash if LED pin is defined in camera_pins.h
#if defined(LED_GPIO_NUM)
  setupLedFlash();
#endif

  WiFi.mode(WIFI_STA);
  WiFi.onEvent(eventoWiFi);
  WiFi.begin(ssid, password);
  WiFi.setSleep(false);

  Serial.print("Conectando a WiFi");
  const uint32_t inicioWifi = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - inicioWifi < 20000) {
    delay(500);
    Serial.print(".");
  }
  Serial.println();

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("ERROR: no se pudo conectar al WiFi.");
    Serial.println("Comprueba que la red sea 2.4 GHz y que la clave sea correcta.");
    WiFi.disconnect();
    escanearRedes();
    Serial.println("Reiniciando en 5 segundos...");
    delay(5000);
    ESP.restart();
  }

  Serial.println("WiFi conectado");
  Serial.print("IP de la camara: ");
  Serial.println(WiFi.localIP());
  Serial.printf("Stream: http://%s:81/stream\n", WiFi.localIP().toString().c_str());

  startCameraServer();

  Serial.println("Camara lista.");
}

void loop() {
  // Do nothing. Everything is done in another task by the web server
  delay(10000);
}
