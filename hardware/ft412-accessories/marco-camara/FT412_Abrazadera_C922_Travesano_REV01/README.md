# FT412 V1 · Abrazadera para Logitech C922 / Logitech C922 clamp

![Mordaza montada en el travesaño y vista de despiece / Clamp on the crossbar and exploded view](montaje.png)

| Archivo / File | Cantidad / Quantity |
| --- | ---: |
| [Placa Bambu X2D, boquilla 0,4 mm / Bambu X2D plate, 0.4 mm nozzle](FT412_Abrazadera_C922_Travesano_REV01_X2D_0.4.3mf) | 1 placa / plate |
| [Mordaza frontal / Front jaw](STL/01_Mordaza_frontal.stl) | 1 |
| [Contramordaza / Back jaw](STL/02_Contramordaza.stl) | 2 |
| [Conjunto CAD en posición montada / Installed CAD assembly](FT412_Abrazadera_C922_Travesano_REV01.step) | 3 sólidos / solids |
| [Generador paramétrico / Parametric source](generar.py) · [Comprobaciones / Fit checks](verificacion.json) | mm |

## Español

La abrazadera fija el pie plegable de la C922 en el centro del travesaño impreso de Alfonsito V1. Dos llaves entran en la ranura de cámara de **38,8 × 6,8 mm**. Las dos contramordazas aprietan la pared delantera de **3,2 mm** desde la cajera posterior. Los pasos exteriores dejan sitio para un amarre del brazo móvil del clip, que permite mantener la inclinación de la cámara sobre el teléfono. El modelo se comprobó con los STEP originales del [marco de encastre REV02](../FT412_Marco_Camara_Adafruit_REV02/) y del [marco REV01](../FT412_Marco_Camara_Adafruit_REV01/).

**Piezas de montaje.** Dos tornillos M3 × 10 de cabeza botón (cabeza de hasta Ø6,4 mm), dos tuercas cuadradas M3 de **5,5 × 5,5 × 2,4 mm**, un tornillo fotográfico **¼″–20** compatible con el pie y un cincho de hasta **3,6 mm de ancho y 1,2 mm de espesor**. La cara de la cámara queda **4,8 mm** delante del plano original. Entre la cara del pie y el asiento de la cabeza del tornillo fotográfico hay **8,0 mm** de plástico. Para elegir el tornillo, sumá esos 8,0 mm al saliente de rosca que ya sujeta el pie sin hacer fondo. Podés medir ese saliente en un trípode que ya le quede bien. La cabeza debe entrar en la cajera trasera. El CAD comprobó el paso de una cabeza de Ø14 × 4 mm. [Guía de la C922 de Logitech](https://www.logitech.com/assets/64889/2/c922-pro-stream-webcam.pdf)

**Impresión.** Importá los STL en milímetros al 100 %. Cada STL ya apoya su cara plana en Z=0. Duplicá la contramordaza. Revisá en el laminador los dos bolsillos de tuerca y los puentes cortos de sus techos. El diseño deja 0,35 mm por lado en las llaves y bolsillos de tuerca de 5,85 mm.

El 3MF ya contiene las tres piezas. El laminado de prueba en Bambu Studio usó el perfil PLA de alta velocidad, PEI texturizada, capa de 0,20 mm, cuatro paredes, 30 % de relleno y cero soportes. La estimación fue de **37 capas, 28 min 26 s y 10,23 g**, incluido el servicio de la máquina. Si usás PETG, seleccioná el perfil de tu filamento y volvé a laminar.

**Montaje**

1. Con el carro detenido y la cámara sostenida, colocá las tuercas cuadradas en los dos bolsillos de la cara plana. Preenhebrá el cincho. Cada extremo entra por una de las ranuras de la cara delantera y sale por el canal de su costado.
2. Enfrentá la mordaza al travesaño, asentá las llaves en la ranura y alineá los pasos M3 con los dos huecos de los extremos, a 24,5 mm del centro. Introducí las dos contramordazas por la cajera trasera. Sus rebajes para las cabezas miran hacia vos desde atrás. Instalá los M3 y apretá alternadamente a mano hasta que la placa asiente y las tuercas queden debajo de la superficie.
3. Apoyá la base del clip sobre la mordaza y colocá desde atrás el ¼″–20 en el eje central. Comprobá que el pie quede sujeto antes de que el tornillo toque fondo. Orientá la lente hacia abajo. Pasá el tramo delantero del cincho sobre el **eslabón móvil trasero del clip** y cerralo alrededor del travesaño por detrás. Elegí el largo con el clip ya orientado. Si hace falta, uní dos cinchos. Dejá libres la lente, los micrófonos, la salida del USB y la caja Adafruit.
4. Con la mano sosteniendo la cámara, verificá suavemente que la mandíbula y la bisagra mantienen su posición. Comprobá la holgura con el carro y el cable en todo el recorrido previsto. Volvé a verificar las cuatro esquinas y la calibración de cámara después del montaje.

**Verificación.** Los tres sólidos del STEP se reimportaron y cada STL es una malla cerrada de un solo cuerpo. El generador comprueba la entrada de las piezas, los pasos de tornillos y cincho, el asiento de las mordazas y el bloqueo de las llaves en las dos revisiones del marco. El encaje impreso, la profundidad de rosca del pie de esta unidad, el recorrido del cable y la capacidad para mantener la cámara bajo vibración quedan pendientes de prueba física.

## English

The clamp holds the C922's folding foot at the center of Alfonsito V1’s printed crossbar. Two keys enter the **38.8 × 6.8 mm** camera slot. Two back jaws clamp the **3.2 mm** front wall through the rear pocket. The outer strap passages can restrain the moving arm of the folding clip to hold the camera angle over the phone. The design was checked against the original [snap-fit REV02 frame](../FT412_Marco_Camara_Adafruit_REV02/) and [REV01 frame](../FT412_Marco_Camara_Adafruit_REV01/) STEP files.

**Mounting hardware.** Two M3 × 10 button-head screws (heads up to Ø6.4 mm), two **5.5 × 5.5 × 2.4 mm** M3 square nuts, a **¼″–20** photographic screw that fits the foot, and a tie up to **3.6 mm wide × 1.2 mm thick**. The camera mounting face sits **4.8 mm** ahead of the original plane. The total plastic thickness from the camera foot to the screw-head seat is **8.0 mm**. Choose an under-head length equal to 8.0 mm plus the thread projection that already grips this camera without bottoming out. Measure this projection on a compatible tripod if available. The screw head must fit in the rear pocket. The CAD check used a Ø14 × 4 mm head. [Logitech C922 guide](https://www.logitech.com/assets/64889/2/c922-pro-stream-webcam.pdf)

**Printing.** Import both STLs in millimetres at 100% scale. Each STL rests on its flat face at Z=0. Print two back jaws. Check the nut pockets and their short bridge spans in the slice preview. The locator clearance is 0.35 mm per side and the nut pockets are 5.85 mm wide.

The 3MF already contains all three pieces. The Bambu Studio test slice used the high-speed PLA profile, textured PEI plate, 0.20 mm layers, four walls, 30% infill and zero supports. It estimated **37 layers, 28 min 26 s and 10.23 g**, including machine service. For PETG, select the profile for the installed filament and slice again.

**Installation**

1. Keep the carriage stationary and support the camera. Seat both square nuts in the pockets on the flat front face. Prethread the tie. Each end enters a front slot and exits the side channel on that end.
2. Fit the front jaw’s keys into the camera slot and align the M3 holes with the two openings 24.5 mm from center. Insert the back jaws through the rear pocket with the screw-head seats facing you from the rear. Insert the M3 screws and tighten alternately by hand until the plate seats and the nuts sit below the camera contact face.
3. Place the clip base against the jaw and insert the ¼″–20 screw through the center from the rear. Check that it holds the foot before bottoming out. Point the lens down. Run the front section of the tie over the **moving rear link of the folding clip**, then close the loop behind the crossbar. Select the tie length with the clip in position, joining two ties if needed. Keep the lens, microphones, USB outlet and Adafruit case clear.
4. Support the camera while gently checking the jaw and hinge for movement. Check the carriage and cable clearances over the planned travel. Recheck all four corners and the camera calibration after installation.

**Verification.** The exported STEP reimports as three solids. Both STLs are watertight, connected meshes. The generator checks assembly insertion, fastener and tie passages, jaw seating and locator engagement against both original beam revisions. Printed fit, socket depth on this specific foot, cable travel and retention under vibration still require a physical trial.

### Regenerar / Regenerate

```sh
uv run generar.py
uv run generar.py --help
```

`--key-gap` ajusta la holgura por lado de las llaves. `--nut-pocket` ajusta el ancho de los bolsillos. Ambos argumentos usan milímetros. / `--key-gap` controls the locator clearance per side. `--nut-pocket` controls square-nut pocket width. Both take millimetres.
