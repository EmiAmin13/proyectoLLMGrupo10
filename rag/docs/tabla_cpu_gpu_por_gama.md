# Tabla de referencia de CPU y GPU por gama

> **Título:** Tabla de referencia de CPU y GPU por gama  
> **Fecha:** 2026-11-13  
> **Fuente:** rankings de rendimiento de Tom's Hardware: GPU Benchmarks Hierarchy 2026 (actualizado el 24/06/2026) y CPU Benchmarks Hierarchy 2026 con su tabla legacy 2020-2022 (actualizado el 05/10/2026). Los cortes de gama definidos por todo computacion y Grupo 10.

<!--
Esta tabla no es solo para leer: mcp_tienda/armado/gamas.py la usa para decidir la gama de cada CPU y GPU.
Si agregan un modelo, la fila tiene que seguir el formato: componente | modelo | gama | puntaje.
No cambiar los títulos de las columnas ni su orden. El modelo se escribe como aparece en el nombre del
producto, sin la marca de la placa (Gigabyte, ASUS, MSI...). «Ryzen 5 5600» y «Ryzen 5 5600G» son filas distintas.
No poner filas que empiecen con cpu o gpu en ninguna otra tabla de este archivo.
Los modelos sin datos NO llevan fila: gamas.py devuelve «sin datos» cuando no encuentra el modelo.
Este archivo se genera a partir de construir_tabla_gamas.py + ajuste de cortes del Grupo 10 para alinear con los ejemplos de gamas.md.
-->

## Cómo leer esta tabla

Cada fila dice en qué gama cae un procesador o una placa de video. La gama no la decide el agente ni se estima a ojo: sale del puntaje de un ranking público de pruebas y de unos cortes fijos que se explican abajo. Si un modelo no figura, el sistema responde «sin datos» y no adivina.

El puntaje es rendimiento relativo y sirve para ordenar. En las placas de video, 100 es la RTX 5090 en juegos a 1440p con calidad Ultra, sin escalado (DLSS/FSR). En los procesadores, 100 es el Ryzen 7 9850X3D en juegos a 1080p. Si dos modelos se llevan pocos puntos, en la práctica casi no se nota la diferencia.

Los cortes que usamos son estos:

- **Placas de video**, por cuadros por segundo (fps) promedio a 1440p Ultra (Tom's Hardware):
  - gama **baja**: por debajo de 42 fps
  - gama **media**: de 42 a 57 fps
  - gama **alta**: desde 58 fps

  Justificación: el corte de 42 fps mantiene en media a las placas de entrada/medias citadas como ejemplo en gamas.md (RTX 5050, RX 7600, RTX 4060). El corte de 58 fps hace que las placas citadas como ejemplo de gama alta (RTX 5060, RTX 5060 Ti y superiores) entren en alta. Estos umbrales se definieron a partir de los ejemplos de componentes del propio documento de gamas y de los datos de rendimiento de Tom's Hardware.

- **Procesadores**, por puntaje gamer relativo (Ryzen 7 9850X3D = 100):
  - gama **baja**: por debajo de 50 puntos (menos de la mitad del rendimiento del mejor procesador para juegos)
  - gama **media**: de 50 a 74
  - gama **alta**: desde 75 (a no más de un 25 % del mejor)

## De dónde salen los números

**Placas de video.** Tom's mide cada placa en 11 juegos con calidad Ultra, sin escalado, en un equipo con Ryzen 7 9800X3D, y promedia con media geométrica. La prueba de 2026 cubre las generaciones RTX 30/40/50, RX 6000/7000/9000 y Arc B. Las placas más viejas se trajeron a la escala de 2026 mediante una curva ajustada sobre las placas que aparecen en ambas pruebas (R² ≈ 0.98). Cuando una placa tiene versiones con distinta memoria se usa la más lenta.

**Procesadores.** Tom's mide procesadores recientes en 17 juegos a 1080p con una RTX 5090 y expresa el resultado respecto del Ryzen 7 9850X3D. Los procesadores más viejos se escalaron desde las tablas legacy de Tom's usando factores calculados con los procesadores comunes entre tablas.

## Procesadores (CPU)

| componente | modelo | gama | puntaje |
|---|---|---|---|
| cpu | Ryzen 7 9850X3D | alta | 100.0 |
| cpu | Ryzen 7 9800X3D | alta | 97.0 |
| cpu | Ryzen 9 9950X3D | alta | 95.7 |
| cpu | Ryzen 9 9900X3D | alta | 86.9 |
| cpu | Ryzen 7 7800X3D | alta | 85.6 |
| cpu | Ryzen 9 7950X3D | alta | 83.9 |
| cpu | Ryzen 5 7600X3D | alta | 80.6 |
| cpu | Core i9-14900K | alta | 78.2 |
| cpu | Core Ultra 7 270K Plus | alta | 77.5 |
| cpu | Ryzen 9 7900X3D | alta | 77.1 |
| cpu | Ryzen 9 9950X | alta | 76.9 |
| cpu | Core i9-13900K | alta | 76.8 |
| cpu | Core i7-14700K | alta | 76.4 |
| cpu | Core i7-13700K | alta | 75.8 |
| cpu | Ryzen 7 5800X3D | media | 74.8 |
| cpu | Ryzen 9 9900X | media | 73.9 |
| cpu | Core Ultra 5 250K Plus | media | 73.3 |
| cpu | Core i5-14600K | media | 72.8 |
| cpu | Ryzen 5 9600X | media | 72.6 |
| cpu | Core Ultra 9 285K | media | 71.8 |
| cpu | Ryzen 9 7950X | media | 71.0 |
| cpu | Core i5-13600K | media | 70.9 |
| cpu | Ryzen 7 7700X | media | 70.6 |
| cpu | Core Ultra 7 265K | media | 70.3 |
| cpu | Ryzen 9 7900X | media | 69.2 |
| cpu | Ryzen 7 7700 | media | 68.2 |
| cpu | Ryzen 5 7600X | media | 67.3 |
| cpu | Ryzen 9 7900 | media | 67.1 |
| cpu | Core Ultra 5 245K | media | 67.1 |
| cpu | Core i7-12700K | media | 65.8 |
| cpu | Core i9-12900K | media | 63.9 |
| cpu | Ryzen 5 7600 | media | 63.1 |
| cpu | Core Ultra 5 225 | media | 62.5 |
| cpu | Core i5-12600K | media | 60.8 |
| cpu | Core i9-11900K | media | 59.1 |
| cpu | Core i5-14400 | media | 58.0 |
| cpu | Ryzen 9 5950X | media | 57.0 |
| cpu | Ryzen 9 5900X | media | 56.8 |
| cpu | Ryzen 7 5800X | media | 56.1 |
| cpu | Core i7-11700K | media | 55.2 |
| cpu | Ryzen 7 5700X | media | 55.0 |
| cpu | Core i9-10900K | media | 54.4 |
| cpu | Core i9-10850K | media | 54.1 |
| cpu | Core i5-11600K | media | 53.7 |
| cpu | Ryzen 5 5600X | media | 53.5 |
| cpu | Core i5-12400 | media | 52.8 |
| cpu | Core i5-11400 | media | 51.8 |
| cpu | Core i7-10700K | media | 51.6 |
| cpu | Core i9-10980XE | baja | 49.9 |
| cpu | Ryzen 7 5700G | baja | 49.0 |
| cpu | Core i9-9900KS | baja | 48.7 |
| cpu | Core i5-10600K | baja | 48.2 |
| cpu | Core i7-9700K | baja | 47.1 |
| cpu | Core i9-9900K | baja | 46.9 |
| cpu | Core i9-9900KF | baja | 46.9 |
| cpu | Ryzen 9 3950X | baja | 46.4 |
| cpu | Ryzen 5 5600G | baja | 46.0 |
| cpu | Ryzen 7 3800XT | baja | 45.9 |
| cpu | Ryzen 9 3900XT | baja | 45.8 |
| cpu | Ryzen 7 3700X | baja | 45.7 |
| cpu | Ryzen 7 3800X | baja | 45.6 |
| cpu | Ryzen 5 3600XT | baja | 45.1 |
| cpu | Ryzen 5 3600 | baja | 43.9 |
| cpu | Core i7-8700K | baja | 43.8 |
| cpu | Ryzen 5 3600X | baja | 43.7 |
| cpu | Ryzen 3 3300X | baja | 43.1 |
| cpu | Core i5-9600K | baja | 42.9 |
| cpu | Core i5-8600K | baja | 42.1 |
| cpu | Core i7-8700 | baja | 41.9 |
| cpu | Core i7-8086K | baja | 41.6 |
| cpu | Core i5-9400 | baja | 41.5 |
| cpu | Core i5-9400F | baja | 41.5 |
| cpu | Core i5-8400 | baja | 40.9 |
| cpu | Core i3-10100 | baja | 39.6 |
| cpu | Ryzen 7 2700X | baja | 37.8 |
| cpu | Ryzen 7 4750G | baja | 37.4 |
| cpu | Ryzen 3 3100 | baja | 36.9 |
| cpu | Ryzen 5 2600X | baja | 36.8 |
| cpu | Core i3-9350KF | baja | 36.1 |
| cpu | Ryzen 3 5300G | baja | 35.5 |
| cpu | Ryzen 7 1800X | baja | 34.4 |
| cpu | Core i3-8350K | baja | 34.4 |
| cpu | Core i3-9100 | baja | 33.2 |
| cpu | Ryzen 5 1600X | baja | 32.0 |
| cpu | Ryzen 5 3400G | baja | 31.2 |
| cpu | Core i3-8100 | baja | 31.0 |
| cpu | Ryzen 3 3200G | baja | 29.4 |
| cpu | Ryzen 5 2400G | baja | 28.7 |
| cpu | Ryzen 3 2200G | baja | 26.9 |
| cpu | Pentium G5600 | baja | 24.0 |
| cpu | Pentium G5400 | baja | 23.4 |

## Placas de video (GPU)

| componente | modelo | gama | puntaje |
|---|---|---|---|
| gpu | RTX 5090 | alta | 100.0 |
| gpu | RTX 4090 | alta | 85.7 |
| gpu | RTX 5080 | alta | 76.7 |
| gpu | RX 7900 XTX | alta | 73.1 |
| gpu | RTX 4080 SUPER | alta | 70.9 |
| gpu | RTX 4080 | alta | 70.3 |
| gpu | RTX 5070 Ti | alta | 69.8 |
| gpu | RX 9070 XT | alta | 69.7 |
| gpu | RX 7900 XT | alta | 64.6 |
| gpu | RTX 4070 Ti SUPER | alta | 62.1 |
| gpu | RX 9070 | alta | 62.1 |
| gpu | RTX 3090 Ti | alta | 59.7 |
| gpu | RTX 4070 Ti | alta | 58.6 |
| gpu | RX 7900 GRE | alta | 58.1 |
| gpu | RTX 5070 | alta | 57.6 |
| gpu | RTX 3090 | alta | 54.7 |
| gpu | RTX 4070 SUPER | alta | 54.5 |
| gpu | RX 6950 XT | alta | 53.5 |
| gpu | RTX 3080 Ti | alta | 53.3 |
| gpu | RX 9070 GRE | alta | 51.8 |
| gpu | RX 7800 XT | alta | 50.7 |
| gpu | RX 6900 XT | alta | 50.2 |
| gpu | RTX 3080 | alta | 49.0 |
| gpu | RX 6800 XT | alta | 47.6 |
| gpu | RTX 4070 | alta | 46.5 |
| gpu | RX 7700 XT | alta | 43.4 |
| gpu | RX 6800 | alta | 43.0 |
| gpu | RTX 5060 Ti | alta | 41.0 |
| gpu | RTX 3070 Ti | alta | 40.0 |
| gpu | Titan RTX | alta | 37.4 |
| gpu | RX 9060 XT | alta | 37.3 |
| gpu | RTX 5060 | alta | 35.8 |
| gpu | RTX 2080 Ti | alta | 35.3 |
| gpu | RTX 4060 Ti | alta | 35.2 |
| gpu | RTX 3070 | alta | 34.8 |
| gpu | RX 6750 XT | media | 34.4 |
| gpu | RX 6700 XT | media | 32.5 |
| gpu | RTX 3060 Ti | media | 30.5 |
| gpu | Arc B580 | media | 30.3 |
| gpu | RX 7600 XT | media | 30.0 |
| gpu | RTX 2080 SUPER | media | 29.9 |
| gpu | RTX 4060 | media | 28.4 |
| gpu | RTX 2080 | media | 28.3 |
| gpu | RX 6700 | media | 28.1 |
| gpu | RX 7600 | media | 27.2 |
| gpu | RTX 5050 | media | 27.1 |
| gpu | Arc B570 | media | 26.5 |
| gpu | RTX 2070 SUPER | media | 25.7 |
| gpu | Arc A770 | media | 25.2 |
| gpu | RTX 3060 | baja | 25.0 |
| gpu | RX 6600 XT | baja | 24.3 |
| gpu | Arc A750 | baja | 23.2 |
| gpu | RX 5700 XT | baja | 22.9 |
| gpu | Radeon VII | baja | 22.9 |
| gpu | RX 6650 XT | baja | 22.7 |
| gpu | RTX 2070 | baja | 22.2 |
| gpu | GTX 1080 Ti | baja | 21.4 |
| gpu | Arc A580 | baja | 20.6 |
| gpu | RTX 2060 SUPER | baja | 20.4 |
| gpu | RX 5700 | baja | 19.5 |
| gpu | RTX 3050 | baja | 17.8 |
| gpu | RX 5600 XT | baja | 17.2 |
| gpu | RX Vega 64 | baja | 17.0 |
| gpu | RTX 2060 | baja | 16.3 |
| gpu | GTX 1080 | baja | 15.9 |
| gpu | GTX 1070 Ti | baja | 15.2 |
| gpu | RX 6600 | baja | 14.9 |
| gpu | RX Vega 56 | baja | 14.7 |
| gpu | GTX 1660 Ti | baja | 13.0 |
| gpu | GTX 1660 SUPER | baja | 13.0 |
| gpu | GTX 1070 | baja | 12.9 |
| gpu | GTX 1660 | baja | 11.6 |
| gpu | RX 590 | baja | 11.0 |
| gpu | RX 5500 XT | baja | 10.6 |
| gpu | GTX 980 Ti | baja | 9.8 |
| gpu | RX 580 | baja | 9.6 |
| gpu | R9 Fury X | baja | 8.8 |
| gpu | GTX 1060 | baja | 8.3 |
| gpu | GTX 1650 SUPER | baja | 7.5 |
| gpu | R9 390 | baja | 7.0 |
| gpu | RX 570 | baja | 6.9 |
| gpu | Arc A380 | baja | 6.7 |
| gpu | GTX 980 | baja | 6.7 |
| gpu | RX 6500 XT | baja | 6.1 |
| gpu | GTX 1650 | baja | 6.1 |
| gpu | GTX 970 | baja | 6.0 |
| gpu | RX 6400 | baja | 5.3 |
| gpu | GTX 1050 Ti | baja | 4.0 |
| gpu | GTX 1630 | baja | 3.2 |
| gpu | RX 560 | baja | 2.7 |

## Modelos sin datos

Estos modelos no tienen puntaje en las fuentes y, por eso, el sistema los deja en «sin datos». No se les asigna gama por parecido ni por antigüedad. Un modelo sin datos no entra en ninguna gama: si alguien lo pide, hay que decir que no hay información para ubicarlo.

- Procesadores que Tom's lista pero no tiene puntaje en juegos: Athlon 200GE, Athlon 220GE, Athlon 240GE, Athlon 3000G, Core i3-12100F, Core i3-13100F, Core i3-14100F, Core i3-7100, Core i3-7300, Core i3-7350K, Core i5-12400F, Core i5-13400F, Core i5-7400, Core i5-7500, Core i5-7600, Core i5-7600K, Core i7-10700, Core i7-10700F, Core i7-7700, Core i7-7700K, Core i7-7800X, Core i7-7820X, Core i9-7900X, Core i9-7960X, Core i9-7980XE, Core i9-9980XE, Pentium G4560, Pentium G4620, Ryzen 3 1200, Ryzen 3 1300X, Ryzen 5 1400, Ryzen 5 1500X, Ryzen 5 1600, Ryzen 5 1600AF, Ryzen 5 2600, Ryzen 5 3500X, Ryzen 5 5500, Ryzen 7 1700, Ryzen 7 1700X, Ryzen 7 2700, Ryzen 7 7700X3D, Ryzen 7 9700X, Ryzen 9 3900, Ryzen 9 3900X, Ryzen 9 9950X3D2.
