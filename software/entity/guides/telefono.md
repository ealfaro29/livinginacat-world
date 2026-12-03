# Teléfono y cámara / Phone and camera

## Español

1. Colocá el nuevo iPhone en la cama, desbloqueado y con el vidrio hacia arriba. Conectalo a Internet.
2. En Safari del **iPhone**, abrí `https://entity.livinginacat.world/iphone?lang=es`. En un teléfono nuevo, usá **Vincular iPhone** en el panel del operador e ingresá el código que muestra el teléfono. Dejá esa página abierta.
3. En la **Mac** con tu sesión de operador, abrí `https://entity.livinginacat.world/setup-hardware?lang=es`. En el primer paso debe aparecer **Teléfono conectado**. Si el teléfono o la cámara cambiaron, empezá en modo manual.
4. En **Atajos** del iPhone, prepará los dos atajos de abajo. En **Configuración → Accesibilidad → Tocar → AssistiveTouch**, activá AssistiveTouch. Asigná el atajo de captura a **Tocar una vez** y el de portapapeles a **Presión larga**. En [Atajos del iPhone](https://entity.livinginacat.world/atajos?lang=es), copiá la autorización de cada tarjeta en el encabezado Authorization de su propio atajo, incluso si lo recuperaste de iCloud.
5. Seguí el asistente. Encuadrá las cuatro esquinas del vidrio. Dejá cámara y teléfono fijos durante las mediciones. El brazo empieza las pruebas de toque en el paso que lo indica. El resultado de precisión y la confirmación final corresponden a este teléfono.

Con la cámara calibrada, Entity endereza la foto y conserva la proporción de la pantalla del iPhone. La imagen que interpreta el modelo, las coordenadas que recibe el brazo y las nuevas fotos del historial comparten los mismos ejes. Podés pasar al gesto la caja que muestra `peek`. La foto de reposo también muestra el vidrio enderezado. Las fotos de ejecuciones anteriores conservan su encuadre original.

Si movés AssistiveTouch, dejá el iPhone desbloqueado en la cuna con Inicio visible. La captura nativa puede omitir el botón flotante. Su posición y su radio se pueden medir con la cámara y guardar en el perfil privado del iPhone. Al arrancar, Entity usa esa medida para el círculo de calibración, los gestos del botón y el área que evita al tocar o deslizar.

Si una maniobra sobrepasa el recorrido, detené la prueba. Revisá que la punta y la cuna sigan firmes y que el carro se desplace libremente. Para recuperar la posición, usá la calibración manual desde el círculo central. Marcá de nuevo los estacionamientos en **Recorrido** antes de volver a usar las cuatro esquinas.

### Doble toque del iPhone

Al conectarse a la MKS configurada, Entity consulta por USB qué versión de doble toque admite. Si la placa anuncia la versión 1, el registro muestra `MKS double tap: board EDT v1`. Para cada gesto, la placa aplica dos pulsos de 80 ms separados por 100 ms y deja 200 ms para que la punta se levante. La placa confirma el final de la secuencia. Para comprobar que el iPhone la recibió, revisá el resultado en pantalla, por ejemplo el corazón marcado en la publicación correcta.

Con el firmware anterior, el registro muestra `MKS double tap: GRBL sequence` y Entity usa la secuencia habitual. Si se pierde la respuesta durante el gesto, Entity cancela ese intento y procura soltar la punta. Revisá el estado del iPhone antes de volver a pedir la acción.

### Arrancar desde el tope del fondo izquierdo

1. Con la máquina apagada y la punta levantada, llevá el carro suavemente hasta el **tope del fondo a la izquierda**, mirando la máquina desde el frente. Encendé la Raspberry y dejá el iPhone desbloqueado en la [pantalla de Alfonsito](https://entity.livinginacat.world/iphone?lang=es).
2. La primera vez, confirmá dónde dejaste el carro en [Referencia del brazo](https://entity.livinginacat.world/referencia?lang=es). Después de una verificación correcta, en los siguientes encendidos tras un apagado normal, la comprobación arranca al estar disponible esa pantalla. Si hubo un corte de corriente o se interrumpió una prueba, volvé a colocar el carro en el tope y confirmá su posición en el panel.
3. Dejá que el brazo toque el primer blanco. Entity calcula la diferencia entre el toque esperado y el registrado, corrige la posición y usa un segundo blanco para comprobar el resultado. El panel muestra la corrección en X e Y y el error final en milímetros. El límite de corrección inicial es 6 mm y el segundo toque debe quedar a 1,5 mm o menos del blanco para habilitar la cola.

La comprobación usa la calibración guardada y las cuatro esquinas medidas. Entre tareas la máquina puede seguir estacionando en una esquina que despeje el vidrio. Un cambio de teléfono, cuna o encuadre requiere revisar la calibración completa.

El 25 de noviembre de 2026, en una prueba física desde el tope trasero izquierdo, Alfonsito midió −2,61 mm en X y +0,03 mm en Y. Con el segundo blanco fuera de la zona tapada por el carro, el error final fue de 0,28 mm y se habilitó la cola.

| Atajo | Acciones en orden |
|---|---|
| Captura | **Tomar captura de pantalla** → **Obtener contenido de URL** con `https://entity.livinginacat.world/api/bridge/screenshot`, método **POST**, cuerpo **Archivo**, usando la captura anterior. |
| Portapapeles | **Obtener contenido de URL** con `https://entity.livinginacat.world/api/bridge/clipboard`, método **GET** → **Obtener texto de la entrada** usando el resultado del GET → **Copiar al portapapeles** usando ese texto. Si tu atajo ya copia texto, conservá su configuración. |

## English

1. Set the new iPhone in the holder with the screen facing up and unlocked. Give it an internet connection.
2. In Safari **on the iPhone**, open `https://entity.livinginacat.world/iphone?lang=en`. For a new phone, choose **Pair iPhone** on the operator dashboard and enter the code displayed on the phone. Keep the page open.
3. On the **Mac**, signed in as the operator, open `https://entity.livinginacat.world/setup-hardware?lang=en`. The first step should say **Phone connected**. Use manual mode for a new phone or camera position.
4. In **Shortcuts** on the iPhone, prepare the two shortcuts below. In **Settings → Accessibility → Touch → AssistiveTouch**, enable AssistiveTouch. Assign the screenshot shortcut to **Single-Tap** and the clipboard shortcut to **Long Press**. Open [iPhone shortcuts](https://entity.livinginacat.world/atajos?lang=en) and copy each card’s authorization into the Authorization header of its matching shortcut, including ones restored from iCloud.
5. Follow the wizard. Frame all four corners of the glass. Keep the phone and camera fixed while it measures. The arm starts its tap tests at the indicated step. The accuracy result and final confirmation apply to this phone.

With a calibrated camera, Entity straightens the image and preserves the iPhone screen’s aspect ratio. The image the model reads, the coordinates the arm receives and new photos in the history all share the same screen axes. You can pass a box from `peek` directly to a gesture. The idle photo also shows the straightened screen. Photos from earlier runs retain their original framing.

If you move AssistiveTouch, leave the unlocked iPhone in its cradle with Home visible. The native screenshot can omit the floating button. Its position and radius can be measured with the camera and saved in the private iPhone profile. At startup, Entity uses that measurement for the calibration target, button gestures, and the area it avoids when tapping or swiping.

If the carriage overruns its travel, stop the test. Check that the tip and cradle are secure and that the carriage moves freely. Recover the position using manual calibration from the center target. Mark the parking points again in **Travel** before using the four corners.

### iPhone double tap

When it connects to the configured MKS, Entity asks over USB which double-tap version the board supports. When the board advertises version 1, the log shows `MKS double tap: board EDT v1`. For each gesture the board applies two 80 ms pulses separated by 100 ms, then allows 200 ms for the stylus to lift. The board acknowledges the completed sequence. To check whether the iPhone recognized it, verify the result on screen, such as the filled heart on the intended post.

With older firmware the log shows `MKS double tap: GRBL sequence` and Entity uses its existing sequence. If the reply is lost mid-gesture, Entity ends the attempt and tries to release the stylus. Check the iPhone before requesting the action again.

### Starting at the rear-left stop

1. With the machine powered off and the tip raised, gently bring the carriage to the **rear-left mechanical stop**, looking at the machine from the front. Power on the Raspberry Pi and leave the unlocked iPhone on [Alfonsito’s phone screen](https://entity.livinginacat.world/iphone?lang=en).
2. On first use, confirm where you placed the carriage in [Arm reference](https://entity.livinginacat.world/referencia?lang=en). After a successful check, on subsequent power-ups after a clean shutdown the check starts once the phone screen is available. After a power cut or an interrupted check, return the carriage to the stop and confirm its position in the panel.
3. Let the arm tap the first target. Entity measures the difference between the expected and actual touch, adjusts its position, and uses a second target to verify the correction. The panel shows the X and Y correction and final error in millimetres. The initial correction is limited to 6 mm and the second touch must land within 1.5 mm of the target before tasks can start.

The check uses the saved calibration and four measured travel corners. Between tasks the carriage can still park at a corner that clears the glass. A change of phone, cradle, or camera framing calls for reviewing the full calibration.

On November 25, 2026, a physical test from the rear-left stop measured −2.61 mm in X and +0.03 mm in Y. With the second target clear of the carriage, the final error was 0.28 mm and the queue was enabled.

| Shortcut | Actions in order |
|---|---|
| Screenshot | **Take Screenshot** → **Get Contents of URL** at `https://entity.livinginacat.world/api/bridge/screenshot`, method **POST**, request body **File**, using the screenshot output. |
| Clipboard | **Get Contents of URL** at `https://entity.livinginacat.world/api/bridge/clipboard`, method **GET** → **Get Text from Input** using the GET result → **Copy to Clipboard** using that text. If your shortcut already copies text, keep its configuration. |


## Medir el recorrido / Measure travel

**Español.** Con el brazo calibrado, abrí [Recorrido de Alfonsito](https://entity.livinginacat.world/entity/travel?lang=es) en la Mac. Mirá la máquina desde el frente. Con la punta levantada, acercate a cada esquina con las flechas, de 1 mm en 1 mm junto al borde. Dejá 2–3 mm antes del tope y comprobá en la cámara que el carro despejó el vidrio. Pulsá el nombre de esa esquina para leer y guardar la posición real de la MKS. Tras marcar las cuatro, **Usar estas esquinas** activa el área medida y el estacionamiento en la esquina más próxima. Una nueva calibración del brazo requiere volver a medir el recorrido.

**English.** After calibrating the arm, open [Alfonsito travel](https://entity.livinginacat.world/entity/travel?lang=en) on the Mac. Face the front of the machine. With the tip raised, jog to each corner, using 1 mm steps near the edge. Leave 2–3 mm before the stop and check the live camera to confirm that the carriage clears the glass. Press the corner name to capture the MKS work position. After recording all four, **Use these corners** enables the measured area and nearest-corner parking. Measure it again after a new arm calibration.
