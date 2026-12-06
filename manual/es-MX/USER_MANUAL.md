# Manual de usuario de BimmerStein ECU Tool

**Programación y diagnóstico de BMW MS41, MS42 y MS43**

Versión 0.1.0b22 - Windows x64/x86 y Windows 7 x64/x86

Documentación actualizada el 5 de diciembre de 2026.

BimmerStein ECU Tool reúne en una aplicación de escritorio la programación de la memoria flash, el diagnóstico, los datos en tiempo real, la configuración de la ECU y el trabajo con archivos sin conexión. En MS42 y MS43, las operaciones compatibles de lectura y escritura rápida utilizan agentes temporales en RAM. MS41 también ofrece Soft-BSL persistente, recuperación por arranque de hardware y un catálogo de parches de firmware.

<!-- pagebreak -->

## Precauciones de seguridad

Lea esta sección antes de conectar una ECU o iniciar un procedimiento de escritura.

> [!IMPORTANT]
> **SOLO PARA USO FUERA DE CARRETERA, COMPETICIÓN, INVESTIGACIÓN Y EN BANCO.** No utilice este software para modificar un vehículo que se opere en carreteras públicas. El usuario es responsable del cumplimiento de las leyes aplicables de emisiones, seguridad, registro y otras leyes.

- Utilice una fuente de alimentación regulada y estable, tanto en el vehículo como en el banco de pruebas.
- Confirme el puerto COM seleccionado, el modo de cableado, la variante de la ECU, la familia de chips de memoria y el tamaño del archivo.
- Mantenga el encendido activado y la alimentación estable durante toda la escritura.
- No desconecte el adaptador FTDI durante la programación.
- Se recomienda una copia de seguridad, pero la pestaña Flash respeta la selección de copia de seguridad del operador.
- Habilite la verificación de lectura inversa cuando se requiera una comparación de bytes independiente.
- Mantenga disponible un método de recuperación de hardware adecuado para el trabajo de la región de arranque o del firmware experimental.

> [!WARNING]
> **LA CODIFICACIÓN Y LA CONVERSIÓN DE TRANSMISIÓN SON ALTAMENTE EXPERIMENTALES. SE DESACONSEJA SU USO HASTA QUE SE REALICEN MÁS PRUEBAS.** El corte de encendido y el control de arranque también son **ALTAMENTE EXPERIMENTAL** y no se ha concluido su validación en el vehículo. Los parches que llevan la indicación **Sin probar** aún no se han probado.

> [!DANGER]
> Si falla la escritura después de iniciar el borrado, mantenga el encendido activado y el adaptador conectado. Deje abierta la aplicación y elija **Reintentar la recuperación de la memoria flash** mientras la opción esté disponible. Solo cuando la aplicación indique expresamente que se puede hacer un ciclo de encendido, siga sus instrucciones y elija **Confirmar ciclo de encendido** para liberar la sesión y volver a conectarse.

> [!WARNING]
> Las escrituras en la región de arranque pueden reemplazar el código necesario para el arranque normal de la ECU. Una escritura de arranque interrumpida puede dejar la ECU inutilizable y requerir una recuperación por hardware. La inclusión del código de arranque requiere una confirmación **WRITE BOOT** explícita.

### Después de una programación correcta

Cada escritura exitosa en la pestaña Flash termina con la misma instrucción del operador:

1. Desactive el encendido.
2. Espere al menos 10 segundos.
3. Active el encendido.

La finalización de la memoria flash y cualquier verificación de lectura seleccionada se completan antes de este paso. Después de una escritura completa de la ROM, reconéctese para que la aplicación detecte el nuevo programa y sus rutas de transferencia disponibles.

Después de programar correctamente una MS42 o MS43, puede desconectarse y volver a conectarse a la misma ECU o a otra. La aplicación identifica la ECU conectada y muestra las operaciones disponibles.

Si una escritura se interrumpió y la aplicación ofrece un reintento, mantenga el encendido en ON y deje el adaptador conectado. Complete la escritura retenida antes de seguir las instrucciones de flash exitoso.

<!-- pagebreak -->

## Funciones compatibles

| Área | Funciones compatibles | Límite importante |
| --- | --- | --- |
| Familias de ECU | MS41.0/.1/.2/.3, MS42 y MS43 | Las funciones se adaptan al software y hardware detectados. |
| Comunicación normal | DS2 a través de K-Line a 9,600 baudios | Una transferencia más rápida no altera la velocidad de diagnóstico normal. |
| Transferencias rápidas | MS41/MS43 hasta 187,500 baudios; MS42 hasta 166,667 baudios | La configuración ofrece una opción de compatibilidad guardada de 125,000 baudios. |
| MS42/MS43 agente RAM | Lecturas y escrituras temporales de alta velocidad | Requiere código de arranque/servicio coincidente; motor detenido. |
| MS41 Soft-BSL | Cargador persistente más agentes de RAM | La instalación guiada modifica el firmware de la ECU. |
| MS41 Hardware BSL | Intel 28F200 y AMD/JEDEC 29F200/29F400 | Cableado directo ASC0, no la línea K normal. |
| MS42/MS43 Hardware BSL | Recuperación integrada con una entrada de arranque manual C167 | Candidato para uso sin conexión; la recuperación física y el tiempo de adaptación aún no están calificados. |
| Archivos completos | MS41: 256 KiB; MS42/MS43: 512 KiB | Haga coincidir la familia y la operación prevista. |
| Archivos de ajuste | MS41: 24 KiB; MS42: 32 KiB; MS43: 64 KiB | Haga coincidir la calibración con su programa. |
| Paquetes de Windows | x64/x86 y paquetes separados para Windows 7 x64/x86 | Elija el sistema operativo y la arquitectura correctos. |

Revisiones de la aplicación MS42: **0110C6, 0110C7 y 0110CA**. MS43: **430037, 430055, 430064, 430065, 430066, 430069 y 43X001**. La transferencia de RAM también verifica el código de arranque/servicio. Las variantes de arranque reconocidas se basan en MS42 0110C6 y MS43 430055/430069; los arranques desconocidos utilizan el firmware estándar DS2, cuando esté disponible. El soporte de revisión no implica la prueba física de cada ECU.

### MS41 Familias de chips flash

- **Intel 28F200** utiliza el conjunto de comandos de Intel. Las operaciones de borrado/programación de la memoria BSL requieren el suministro externo correcto de 12 V VPP/RP#.
- **AMD/JEDEC 29F200 y 29F400** utilizan el conjunto de comandos de AMD y son dispositivos de alimentación simple. No aplique los requisitos de Intel VPP a estos dispositivos.
- Una operación de 29F400 también debe seleccionar la mitad superior o inferior visible correcta.

<!-- pagebreak -->

## Instalación y primer inicio

En Configuración, abra Idioma y elija «English», «Spanish» o «French». El cambio se aplicará al terminar cualquier operación o sesión de recuperación activa.

### Instalador de Windows

1. Descargue x64 para Windows de 64 bits o x86 para Windows de 32 bits. En Windows 7 SP1, elija el paquete de Windows 7, que está etiquetado por separado.
2. Ejecútelo para una instalación por usuario sin necesidad de acceso de administrador.
3. Instale el controlador para el adaptador FTDI deseado, luego inicie **BimmerStein ECU Tool**.

La carpeta de la aplicación y los accesos directos tienen el nombre **BimmerStein ECU Tool**. Una actualización mantiene la ubicación de instalación existente.

### Paquete portátil para Windows

1. Verifique el valor de suma de comprobación (checksum) del archivo ZIP con el archivo `.zip.sha256` correspondiente, cuando se proporcione.
2. Extraiga el archivo ZIP completo en una carpeta con permisos de escritura.
3. Ejecute `BimmerStein ECU Tool.exe` desde la carpeta de la aplicación extraída.

Mantenga la carpeta extraída completa unida. Junto con el ejecutable, se requieren los tiempos de ejecución de la aplicación, los recursos del protocolo, los descriptores de parche y las cargas útiles del agente RAM.

El ejecutable puede no estar firmado con código. Windows puede mostrar una advertencia de "editor desconocido". Verifique el instalador o el archivo ZIP descargado exactamente contra su archivo correspondiente `.exe.sha256` o `.zip.sha256`, o su entrada en `SHA256SUMS.txt`, antes de continuar.

### Actualizaciones de Windows

Instala la Beta 22 manualmente. Para versiones futuras, abre **Configuración → Actualizaciones de software**. La consulta diaria y la descarga automática son opcionales. La herramienta verifica la firma de la lista de actualizaciones y comprueba la descarga. Tú decides cuándo instalarla. Para la versión portátil, extrae el ZIP en una carpeta nueva.

Termina las operaciones con la ECU, guarda los cambios y cierra las demás copias antes de instalar. Conserva la carpeta portátil original y sus datos hasta comprobar la copia nueva. Si la consulta en línea no está disponible, usa la página de versiones y verifica la suma manualmente. Falta probar la compatibilidad en Windows 7 SP1.

### Controlador de interfaz

Instale el controlador para el adaptador FTDI seleccionado. D2XX es preferible para la nativa-rápida de fábrica DS2, Soft-BSL y la BSL de hardware. Cuando D2XX no está disponible, las rutas normales de DS2 y las BSL de hardware soportadas pueden utilizar el método de retroceso serial estándar a sus velocidades compatibles.

### Carpetas de datos

La aplicación portátil crea datos modificables junto con el ejecutable:

- `backups/` para lecturas guardadas, imágenes generadas y material de recuperación.
- `logs/` para registros de sesión e información de diagnóstico.

Cada paquete incluye `BimmerStein MS41 Patch Definitions.xml` junto al ejecutable para su uso con un editor de calibración compatible. El analizador de ROM almacena las definiciones importadas por el usuario en `%LOCALAPPDATA%\BimmerStein ECU Tool\definitions\`. Esto mantiene la definición seleccionada disponible cuando la carpeta de la aplicación portátil se reemplaza durante una actualización.

Trate las ROM completas y los registros como privados. Pueden contener un VIN, una identidad de calibración, una identidad de ECU y un historial de operaciones.

<!-- pagebreak -->

## Ventana principal

![Espacio de trabajo de memoria flash principal](images/application-overview.png)

La barra de conexión permanece visible sobre todas las pestañas. Contiene la selección normal de puerto COM DS2, el botón Conectar, la opción de conexión directa, el estado de la conexión, la variante de la ECU y la información del modo de transferencia. Los controles compartidos de registro y progreso permanecen visibles debajo de ella.

La conexión **Conectar** tiene un límite de 30 segundo y ofrece **Cancelar** mientras se identifica. La cancelación o el tiempo de espera restauran los controles fuera de línea, y la ventana se puede cerrar incluso si el controlador serial permanece bloqueado. El adaptador permanece reservado hasta que finaliza la llamada pendiente y la limpieza; reconecte solo cuando el control de conexión esté disponible nuevamente. Esto se aplica a la identificación normal; las escrituras activas y la recuperación retenida conservan sus protecciones existentes.

### Conexión por línea K y conexión directa

- Deje **Conexión directa** desactivada para una línea K de un solo cable normal o un adaptador OBD-II.
- Seleccione esto solo para una conexión de doble sentido ASC0 que no eco los bytes transmitidos.
- Elija el modo de cableado antes de conectar. Se bloquea mientras una sesión posee el puerto.
- El BSL de hardware tiene su propio selector COM porque normalmente utiliza un adaptador y cableado separados.

<!-- pagebreak -->

### Orden de las pestañas

| Pestaña | Propósito principal |
| --- | --- |
| Programación | Lecturas/escrituras completas a través de la ruta de transferencia seleccionada automáticamente. |
| Información de la ECU | Muestra la información de identificación, firmware, calibración, VIN, chip y cargador. |
| Diagnóstico | Escanee los módulos del vehículo, administre las memorias de falla soportadas y ejecute pruebas controladas de los actuadores del motor. |
| Codificación | Leer y cambiar la configuración del módulo reconocido, o ejecutar la conversión de transmisión guiada. |
| Datos en tiempo real | Consulte los canales admitidos para la ECU conectada y registre los datos en formato CSV. |
| Adaptaciones | Leer las adaptaciones de combustible, acelerador y detonación, o restablecer los valores aprendidos seleccionados. |
| EEPROM / Datos de la ECU | MS41 Herramientas de EEPROM, o MS42/MS43 copia de seguridad/edición de información de identificación/historial y almacenamiento. |
| Parcial / Completa | Extraiga o combine archivos de calibración utilizando la imagen completa correspondiente. |
| Archivos BIN | Lee el catálogo, realiza copias de seguridad, genera imágenes y guarda notas. |
| Parches | Componer, detectar, migrar o eliminar parches de firmware compatibles con MS41. |
| Configuración de la ECU | Inspeccione y modifique los interruptores de configuración de calibración soportados. |
| VIN / EWS | Edición del VIN y alineación o sincronización específica del modelo para el EWS. |
| Analizador de ROM | Inspeccione un archivo BIN sin conectarse a una ECU. |
| Soft-BSL | Instale y opere el cargador persistente MS41 Soft-BSL. |
| Recuperación BSL | MS41 recuperación de hardware y una ruta de recuperación manual separada de MS42/MS43. |

<!-- pagebreak -->

## Pestaña de programación

![Controles de la pestaña de memoria flash y estado de la transferencia](images/flash-workflow.png)

La pestaña Flash es el punto de partida habitual para las lecturas y escrituras de la ECU.

### Elija la operación

- **Leer Completo** guarda 256 KiB para MS41 o 512 KiB para MS42/MS43.
- **Leer calibración** guarda 24 KiB para MS41, 32 KiB para MS42 o 64 KiB para MS43.
- **Escribir imagen completa** programa las regiones de imagen completa compatibles, respetando los controles de escritura de arranque.
- **Escribir calibración** acepta un ajuste o una imagen ROM completa compatible. La aplicación programa solo la región de calibración.

**Leer calibración** guarda los bytes de la calibración exactamente como se leen. MS41 y MS42 pueden verificar y corregir sus sumas de verificación de calibración solo a partir del ajuste. En MS43, el ajuste de 64 KiB contiene todo lo necesario para verificar su CRC16. La suma de verificación del monitor separado utiliza una referencia de 40 bytes del programa correspondiente. La aplicación intenta guardar esa referencia para futuras ediciones sin conexión. Un archivo BIN exportado contiene solo los bytes originales de la calibración. Si la ECU no puede proporcionar la referencia, la lectura aún tiene éxito y el resultado muestra el veredicto CRC16 y una suma de verificación del monitor no verificada. Una opción **Leer Completo** MS43 utiliza la referencia que ya está presente en la imagen capturada.

La herramienta de combinación de calibración sin conexión tiene su propio interruptor **Corregir sumas de verificación al combinar**. Por defecto, está activado para MS41, MS42 y MS43.. Desactivarlo conserva los campos de suma de verificación proporcionados en la imagen combinada. La configuración de corrección de la pestaña Flash se aplica a las escrituras de la ECU.

En MS42/MS43, una lectura completa DS2 de la configuración original es una imagen de diagnóstico: las regiones protegidas o reservadas pueden contener bytes FF en lugar del contenido físico de la memoria flash. Su tamaño de archivo de 512 KiB no la convierte en una copia de seguridad completa de arranque/identificación. Utilice el agente RAM para una captura completa de la memoria flash cuando esté disponible, y verifique la fuente de la lectura registrada con la imagen guardada en Bins. Las lecturas completas MS41 también identifican si los bytes provienen de la Soft-BSL RAM o de la configuración DS2. original. El almacenamiento EEPROM separado requiere su propia operación de copia de seguridad.

### Selección de transferencia automática

En MS42/MS43, el modo automático selecciona el agente RAM temporal cuando es compatible. Esta operación no requiere una lectura separada en modo de arranque de cada ECU. El agente suspende la operación normal de la ECU y la reinicia al completarse, por lo tanto, mantenga el motor detenido. La aplicación solicita confirmación antes de iniciar una lectura normal que podría activar el agente RAM. El mismo aviso se muestra al iniciar una nueva lectura MS41 Soft-BSL. Una lectura a través de una sesión de recuperación MS41 existente continúa utilizando esa sesión. Si la operación falla, la opción de volver a la configuración DS2 original solo es posible después de confirmar un estado de diagnóstico seguro. La opción "Forzar DS2" selecciona la ruta de la configuración original.

En MS41, la aplicación selecciona una de estas rutas:

1. **Soft-BSL** cuando se detecta el cargador persistente. Comienza en el nivel superior soportado e intenta niveles inferiores Soft-BSL solo antes de borrar.
2. **Calibración nativa y rápida DS2** en una ECU original compatible a través de D2XX.. Una verificación de alta velocidad de pre-borrado fallida puede reiniciar la operación completa, pero solo después de confirmar el estado normal de la ECU DS2.
3. **Normal DS2 en 9600** cuando ninguna de las rutas aceleradas está disponible.

La opción de retroceso solo está permitida antes del borrado. Una vez que el borrado puede haber comenzado, la aplicación conserva la sesión activa para la recuperación en lugar de cambiar los protocolos de comunicación.

### Opciones de escritura

Estos controles se aplican a la familia de ECU seleccionada. Las escrituras completas MS42/MS43 normalmente preservan el código de arranque y la identidad protegida. **Incluir código de arranque** requiere el agente RAM y la confirmación tipada **WRITE BOOT**; la versión estándar DS2 no ofrece escrituras de arranque. **Preservar la identidad de la ECU durante las escrituras de arranque** copia el VIN/AIF activo, el ISN/emparejamiento y los identificadores de la ECU en la imagen preparada. Se preservan la memoria EEPROM y el almacenamiento flash retenido. Los sectores de arranque reciben la lectura de vuelta requerida.

En MS42/MS43, **Realizar respaldo antes de escribir** guarda un archivo completo de 512 KiB antes de una escritura de ajuste, una escritura completa o una escritura completa con el gestor de arranque incluido. El agente RAM lee los bytes de la memoria flash sin procesar. Si fuerza DS2 o la operación vuelve a un estado seguro a DS2, el respaldo es una imagen de diagnóstico completa. Puede contener `FF` donde la ECU no proporcionó bytes. Ambos archivos tienen el mismo tamaño. Las escrituras del gestor de arranque requieren el agente RAM. Con **Corrección de sumas de verificación** desactivada, la revisión de la escritura del ajuste le advertirá y mantendrá los bytes de la suma de verificación de su archivo seleccionado. Para una escritura completa con la corrección desactivada, la revisión identifica las discrepancias de la suma de verificación o las regiones no verificadas y le permite cancelar o continuar. Un reemplazo explícito del gestor de arranque aún debe pasar las comprobaciones de la imagen del gestor de arranque. La verificación de la lectura vuelve a verificar tiene su propio interruptor.

Las opciones de banco SUPERIOR/INFERIOR a continuación solo se aplican a MS41..

- **Corregir sumas de verificación** está habilitado de forma predeterminada y corrige la imagen final preparada, incluyendo sus campos de suma de verificación de arranque, programa y calibración.
- **Realice una copia de seguridad antes de escribir** guarda la imagen completa de MS41 de 256 KiB en formato binario antes de una reprogramación o escritura completa. Desactivar esta opción omite esta lectura opcional. Para una edición de configuración completa de la ROM en tiempo real, el programador reutiliza la fuente original no modificada que ya se ha guardado en el directorio Bins.
- **Verificar después de la escritura** controla la verificación de lectura byte por byte en el lado del host, con un indicador de progreso acumulativo en las regiones seleccionadas.
- La finalización de la programación en el lado de la ECU es independiente de la casilla de verificación opcional de verificación del host.
- Para una escritura completa, **Escribir sector de arranque** desactivado preserva la región de arranque en vivo de 8 KiB, incluida su identidad. **Trasplantar identidad** está inactivo porque esos bytes ya están preservados.
- **Escribir arranque (boot)** utiliza la región de arranque de un archivo marcado con "TOP". **Copiar identidad** copia los bytes de producción/AIF en vivo 670 en ella; desactivado mantiene la identidad del archivo.
- Soft-BSL lee solo los bytes de preservación necesarios, una vez en la conexión del agente de la RAM, antes de borrar. Luego, escribe la imagen TOP completa, incluyendo el sector grueso que contiene la región de arranque. Reintentar utiliza la misma imagen preparada.
- Las escrituras de parámetros/boot de la parte inferior conservan su comportamiento de activación existente.

<!-- pagebreak -->

## Fallo y recuperación de la sesión activa

### Fallo antes del borrado

Antes del borrado, los modos de transferencia rápida compatibles pueden reintentar la operación a menor velocidad o volver al protocolo DS2 de fábrica, siempre que se haya confirmado que la ECU está en el estado requerido. Las escrituras de la zona de arranque de MS42/MS43 no pueden continuar mediante DS2 de fábrica, ya que ese modo no escribe el código de arranque.

### Fallo después del borrado

Después de que comience el borrado, cambiar la velocidad de transmisión, volver a abrir el puerto o interrumpir el encendido puede descartar la única vía de recuperación activa. Por lo tanto, la aplicación conserva:

- La sesión actual del adaptador falla al escribir, ya sea en modo normal o en modo rápido nativo DS2.
- El agente RAM cargado y la propiedad del puerto para una falla de escritura de agente RAM Soft-BSL o MS42/MS43.
- Los bytes de destino exactos preparados necesarios para un reintento en la misma sesión.

MS42/MS43 conserva su objetivo preparado y su sesión de RAM activa para la lectura y recuperación de sectores. Utilice el botón de reintento ofrecido para esa operación; no cambie el archivo, la velocidad o las opciones de inicio durante la recuperación.

MS41 Primero intenta la recuperación admitida por el protocolo activo:

- **DS2:** una respuesta de programa incierta activa una lectura de ese paquete. Los bytes coincidentes permiten que la escritura continúe. Los bytes vacíos se pueden enviar de nuevo, con tres intentos de paquete en total. La calibración rápida nativa también puede continuar en el primer byte que no coincide, siempre y cuando se compruebe que el resto de ese paquete se ha borrado. Nunca reenvía el prefijo que ya se ha confirmado.
- **Escrituras completas normales DS2 y nativas y rápidas:** un paquete parcial confirmado puede activar una reproducción automática de la fase de borrado/escritura fallida. Si la calibración falla después de que se completa la fase de programación, solo se borra y reescribe la calibración. DS2 borra regiones definidas por el firmware, no paquetes individuales. Una reproducción adicional solicitada por el operador está disponible cuando la sesión retenida lo permite.
- **Calibración nativa y rápida:** no se admite otro borrado en la sesión de alta velocidad interrumpida. La aplicación mantiene la conexión, pero no ofrece un re-borrado que sería rechazado por la ECU.
- **Soft-BSL:** hasta nueve transmisiones de paquetes idénticas manejan errores que pueden ser reintentados. Un marco interrumpido se descarta antes de que una lectura protegida por CRC confirme la comunicación. Una falta de coincidencia confirmada que requiere borrar puede reproducir un sector físico completo seleccionado una vez, utilizando la imagen preparada. Se dispone de una reproducción retenida solicitada por el operador si la recuperación automática no puede completarse.

Estas comprobaciones se ejecutan después de las fallas; no agregan la lectura de vuelta a las escrituras exitosas. La finalización DS2 obligatoria y la opción "Verificar" seleccionada se ejecutan después de la recuperación.

Siga exactamente el mensaje de recuperación en rojo. Mantenga el encendido en la posición ON mientras se mantiene una sesión. Seleccione **Reintentar la recuperación de la memoria flash** solo cuando se le ofrezca; no cambie la velocidad de baudios ni se reconecte de forma independiente. Utilice las instrucciones controladas de ciclo de encendido de la aplicación cuando informe que se requiere un ciclo.

### Cuándo se requiere el BSL de hardware

Utilice el flujo de trabajo BSL-Unbricker cuando la DS2 normal ya no se inicia y ninguna sesión retenida puede recuperar la ECU. Seleccione la familia correcta: MS41 utiliza su conexión ASC0 directa documentada; MS42/MS43 utiliza el arranque manual del hardware a través de la línea K. La ruta MS42/MS43 sigue siendo una opción fuera de línea que espera la calificación física.

> [!DANGER]
> No experimente con líneas de reinicio, ciclos de encendido, VPP o selecciones de familia de chips durante una sesión de recuperación retenida. Guarde la sesión primero. Utilice el BSL de hardware solo cuando la ruta retenida ya no esté disponible o no pueda recuperar el objetivo, siguiendo las instrucciones de conexión y entrada manual específicas de la familia seleccionada.

<!-- pagebreak -->

## Información de la ECU, diagnóstico y datos en tiempo real

![Espacio de trabajo de información de la ECU sintética](images/diagnostics.png)

### Información de la ECU

Utilice el botón de lectura de información de la ECU después de conectar. La pestaña puede informar sobre la variante de la ECU detectada, el ID de firmware/ECU, el ID de calibración, el VIN, las cadenas de identificación, la firma del controlador de memoria flash, la familia del chip de memoria flash y el marcador Soft-BSL cuando esté disponible.

Si la identificación de MS41.2 y MS41.3 es ambigua, utilice una imagen completa o los marcadores de programa y calibración más fuertes en lugar de depender únicamente del ID de la ECU compartido.

MS42/MS43 También muestra el número de la ECU, el ISN y el historial de programación de AIF, cuando esté disponible. Si el historial de programación no está disponible, la conexión normal y la lectura de fallas pueden continuar a partir del hardware y software identificados. Las operaciones que dependen de los registros de identidad en tiempo real aún requieren esos registros. El voltaje de suministro posterior al relevador y el voltaje de suministro del encendido (KL15) son mediciones distintas. El cableado de banco de pruebas puede no energizar ambos caminos; compare el circuito apropiado con su voltaje de suministro medido en lugar de tratar los campos como intercambiables.

### Diagnóstico

Utilice **Fallos** para los escaneos de módulos y la memoria de fallos. **Pruebas de Actuadores** es una vista separada para la ECU del motor conectada; el módulo seleccionado bajo Fallos no cambia el objetivo del actuador. Ambas vistas conservan la fuente normal y la escala de visualización de la aplicación.

1. Deje **Conexión directa** desactivada y conecte a través de la línea K normal.
2. Seleccione **Escanear Vehículo** para realizar un escaneo de identificación de solo lectura de las seis direcciones de módulos verificadas. El puerto OBD de la cabina puede mostrar solo los módulos de transmisión; utilice el conector de diagnóstico de 20 pines de BMW cuando sea aplicable.
3. Seleccione el módulo correspondiente. Para la memoria de fallas de ABS/control de tracción o transmisión automática, seleccione el perfil exacto del sistema instalado. Si no hay un perfil integrado que coincida, la lectura y el borrado de fallas no estarán disponibles en lugar de usar un diseño de registro asumido.
4. Seleccione **Leer Fallas**, luego revise el código, la referencia, el sistema, el estado, la descripción y los detalles de la falla seleccionada. La primera falla se selecciona automáticamente; su **Datos congelados** aparece primero en el panel de detalles, seguida de los detalles de la falla. Seleccione otra fila para inspeccionarla y desplace dentro del panel o arrastre su divisor para obtener más espacio. Para el DME, elija **Almacenada** o **Secundaria**. La misma falla puede aparecer en ambas; la memoria sombra también incluye fallas que ocurren antes de que alcancen el umbral de registro de la ECU. Los registros admitidos incluyen frecuencia, condiciones y valores de imagen congelada decodificados.
5. Seleccione **Exportar a Texto** cuando se requiera un registro de servicio.
6. Guarde el informe de falla y corrija la causa antes de **Borrar Fallas**. En MS42/MS43, al borrar las fallas del motor, se lee tanto la memoria almacenada como la memoria de respaldo y se informa cuántas fallas quedan en cada una. En MS41, la confirmación de lectura verifica la memoria almacenada. Una confirmación de lectura fallida deja el resultado sin verificar. Para otros módulos, lea las fallas nuevamente para confirmar que se han borrado.

**Copiar información de la ECU** y **Exportar información de la ECU…** en la pestaña de información de la ECU, exporta los campos de identificación mostrados y la respuesta de identificación sin procesar, junto con una marca de tiempo de informe en UTC.

En **Pruebas de actuadores**, seleccione la salida con nombre directamente. MS41.0 ofrece 12 pruebas; MS41.1/.2/.3 ofrece 17. MS42/MS43 enumera sus propias salidas admitidas. Mantenga el encendido en posición ON y el motor detenido, a menos que el botón esté marcado como **Motor en marcha** (VANOS y válvula de escape). La aplicación verifica las RPM antes de comenzar. La disponibilidad de la salida también depende del equipamiento del vehículo y la configuración de la ECU.

Las pruebas se ejecutan durante un máximo de cinco segundos después de la solicitud, o hasta que se seleccione **Detener prueba**. La aplicación finaliza la sesión de prueba de la ECU antes de permitir otra operación. Si la ECU no confirma esa limpieza, **Reintentar detener** permanece disponible y otras tareas de la ECU permanecen bloqueadas. Cerrar la ventana solicita detener y espera la limpieza. Si no se puede restablecer la comunicación, apague el encendido de la ECU y utilice la confirmación explícita de Cerrar/Desconectar para salir de la sesión no confirmada.

Una respuesta de la ECU no verifica el componente físico. Algunas salidas de modelos posteriores pueden devolver un resultado ambiguo incluso cuando están activadas; la aplicación muestra una advertencia explícita para verificar si la salida respondió en lugar de informar una prueba de componente superada.

Bajo **Irregularidad de giro**, seleccione **Iniciar Monitoreo** con el motor en marcha. MS41.0/.1/.2/.3 utiliza la prueba del sistema de irregularidad de giro. MS42/MS43 lee pasivamente sus valores de irregularidad de giro soportados en lugar de iniciar esa MS41 prueba. Los **gráficos de caja** comparan los seis cilindros en una escala compartida y simétrica centrada en cero, utilizando los últimos 30 segundos de lecturas válidas. Cada caja abarca el rango medio del 50% con una línea en la mediana. Los "bigotes" se detienen en las lecturas más externas que no exceden las 1.5 anchuras de la caja desde cada borde; los puntos muestran las lecturas que superan estos límites. Un marcador separado muestra el valor actual. Cada fila muestra su recuento de muestras; si hay menos de cuatro lecturas, se muestra **Recopilando**. **Tendencia** muestra las mismas lecturas a lo largo del tiempo. Cambiar de vista conserva la captura. La escala se expande cuando es necesario y se restablece cuando comienza una nueva sesión de monitoreo.

Los valores conservan las mediciones con signo y sin unidades de la ECU: los valores negativos y positivos aparecen en lados opuestos de cero sin una conversión de visualización de valor absoluto. Un guion significa no disponible; cero y menos uno pueden ser mediciones válidas. Las etiquetas de tiempo registran cuándo la aplicación leyó los valores, no el tiempo de cálculo interno de la ECU. Las lecturas faltantes dejan espacios en la tendencia y se excluyen de las estadísticas de la caja. Las cajas retenidas se marcan como históricas cuando el valor actual no está disponible; no implican una medición actual.

Detenga la recopilación de datos en tiempo real antes de iniciar la prueba de irregularidades (Roughness), y detenga la prueba de irregularidades antes de iniciar la recopilación de datos en tiempo real. Comparten la conexión con la ECU y no pueden ejecutarse simultáneamente. **Detener** finaliza la sesión de monitoreo activa, borra los valores actuales y conserva la captura. Si la ECU no confirma la detención, seleccione **Reintentar detener** antes de otra operación de la ECU. Cerrar o desconectar espera a que se complete la limpieza; si no se puede restablecer la comunicación, apague el encendido de la ECU antes de aceptar la confirmación de desconexión explícita.

### Datos en tiempo real

Elija los canales antes de **Iniciar adquisición**. La selección controla las lecturas de la ECU, las columnas CSV y las tres vistas: **Valores**, **Gráficos** e **Instrumentos**. Las lecturas de validez requeridas pueden acompañar a los valores seleccionados. La selección se bloquea durante la captura para que el esquema CSV permanezca fijo. El registro CSV habilitado escribe la sesión en el directorio de la aplicación `logs/`.

Los canales seleccionados que la ECU no puede proporcionar actualmente permanecen visibles con una breve explicación en lugar del valor. Se excluyen de la adquisición y la salida CSV. La disponibilidad se verifica nuevamente cuando comienza la siguiente captura.

Los favoritos utilizan identificadores de parámetros estables y se guardan por separado para cada ID de ECU exacto, variante de programa y definición de registrador. Los favoritos con definiciones agrupadas sobreviven a las actualizaciones; los favoritos importados en formato XML están vinculados al contenido del archivo. Si no se ha guardado ninguna selección, se seleccionan los tres canales disponibles. **Ninguno** permanece vacío hasta que seleccione los canales nuevamente.

La fila superior agrupa los controles del registrador/archivo, Intervalo y Modo, y **Guardar en CSV**. **Iniciar adquisición** y **Detener** permanecen a la derecha. Abra **Registrador: Integrado / Importado** para inspeccionar la definición actual, **Importar XML…**, o **Usar integrado**. El nombre y la ruta completos de la definición están disponibles al pasar el cursor. Cambie las definiciones mientras el registro está detenido. El registrador activo proporciona los canales, la decodificación y la escala admitidos; los perfiles integrados incluyen el firmware actual y las correcciones. La **tasa máxima** (0 ms) es la predeterminada y no agrega ningún retardo artificial; el intervalo se guarda entre sesiones. Puede establecer 100-5000 ms en su lugar. Las muestras mostradas/s utiliza los tiempos de finalización exactos de los últimos tres segundos, excluyendo la configuración inicial. Permanece en cero hasta que se completan dos muestras y vuelve a cero si la adquisición se detiene o se interrumpe.

En **MS41**, Telegram agrupa los canales seleccionados y sus datos de validez requeridos. Los bytes de RAM superpuestos se leen una vez; los bytes adyacentes se empaquetan en lecturas de palabras alineadas siempre que sea posible. Un paquete de configuración contiene hasta 49 entradas de bytes/palabras. Los datos restantes utilizan lecturas de RAM agrupadas en el mismo ciclo. El modo estándar DS2 utiliza lecturas de RAM agrupadas para la selección. El modo automático compara los planes, eligiendo menos transacciones recurrentes, luego menos bytes, y permite el modo de respaldo estándar si la configuración falla.

En **MS42/MS43**, un telegrama configurado almacena hasta 24 descriptores de medición soportados. Los canales restantes utilizan los grupos de medición fijos de la ECU; el modo Estándar utiliza esos grupos para la selección. El modo Automático compara los recuentos de transacciones y utiliza los grupos fijos cuando son más eficientes o cuando la configuración del telegrama falla. La disponibilidad del telegrama depende de los canales seleccionados y de un perfil compatible. El botón **Ninguno** selecciona ningún canal en ninguna de las familias.

La frecuencia de muestreo real depende de la ECU, el adaptador y los canales seleccionados. La frecuencia mostrada describe las muestras completadas, no una tasa de transferencia prometida.

La primera muestra completada es el tiempo cero tanto en el gráfico como en el archivo CSV. La detección y configuración inicial del programa ocurren antes de ese origen. Con **Seguir últimos** activado, los gráficos llenan una ventana de 0 a 30 segundos y luego se desplazan a través de los últimos 30 segundos. **Tiempo +**, **Tiempo -** y **Ajustar la escala de tiempo** solo aparecen en los gráficos y modifican el eje del tiempo. No cambian los tamaños de los paneles. Los controles manuales de tiempo desactivan "Seguir últimos"; actívelo nuevamente para volver a la muestra más reciente. Los registros importados utilizan su rango registrado.

La definición incluida incluye **Irregularidad de giro del cilindro 1** a **Irregularidad de giro del cilindro 6** para los identificadores de programa compatibles MS41.0/.1/.2/.3. Cuando se seleccionan, estos canales utilizan lecturas de RAM ordinarias y se unen a la misma muestra de datos en vivo y a la misma fila CSV que los otros parámetros. Nunca inician la prueba de diagnóstico del sistema BMW. Los valores no válidos cuando el motor está apagado dejan los valores en blanco; los valores con signo y el cero se conservan. Por lo tanto, una sesión de banco con el motor apagado muestra irregularidad de giro en blanco, incluso si el comando de diagnóstico devuelve palabras almacenadas con ceros. El modo de telemetría incluye los valores de irregularidad de giro seleccionados y sus datos de validez en su lote, siempre que haya espacio disponible, y los bytes restantes se leen en el mismo ciclo de adquisición. Seleccionar más datos consume tiempo del bus y puede reducir la frecuencia de muestreo.

Utilice la búsqueda de canales para encontrar valores antes de la captura. Mueva el cursor de la muestra, haga zoom o desplace para inspeccionar una captura. La vista en vivo conserva las últimas 5,000 muestras; el registro CSV habilitado guarda toda la sesión. **Abrir CSV…** abre un registro guardado en el mismo visor. Los valores no disponibles permanecen no disponibles. El pie de página de una sola línea muestra el modo de captura, la frecuencia de muestreo y el estado de CSV o el nombre del archivo. Las capturas detenidas muestran su resultado allí; los errores conservan un prefijo **Error** visible. Ponga el cursor sobre el pie de página para ver mensajes completos, nombres de archivo y la nota de retención de historial. Las lecturas de la ECU y las escrituras de CSV se ejecutan en un proceso en segundo plano. Las actualizaciones de la pantalla se realizan con hasta cinco actualizaciones por segundo, independientemente de la adquisición; solo se dibujan los gráficos e instrumentos visibles.

En **Instrumentos**, elija **Medidor**, **Digital** o **Gráfico** en la tarjeta de cada parámetro numérico. Mezcle las representaciones libremente, incluso durante la captura. El texto y los estados de encendido/apagado permanecen digitales. Cada tarjeta mantiene la misma huella y los colores de canal existentes; **Reducir tamaño**, **Aumentar tamaño** y **Ajustar al panel** solo cambian el tamaño de la tarjeta. "Ajustar panel" elige el tamaño más grande de cuatro tamaños legibles que se ajustan, incluyendo un tamaño extra pequeño para más canales. Las selecciones "Más grande" permanecen desplazables. El tamaño se guarda al reiniciar. Las opciones de visualización por canal utilizan el mismo alcance de ECU, programa y definición de registrador que los favoritos del canal, incluyendo la preservación de las opciones para parámetros temporalmente no disponibles.

Las tarjetas digitales muestran el valor actual y el mínimo/máximo desde la captura, o **Restablecer mínimos y máximos**. El reinicio está disponible en la última muestra y no afecta la captura ni el archivo CSV. Al inspeccionar el historial, el mínimo/máximo utiliza las muestras retenidas a través del cursor, después del último reinicio. Los indicadores mantienen los rangos definidos por el registrador, cuando estén disponibles; otros indicadores numéricos muestran explícitamente **Rango automático**, basado en muestras recientes.

Los diagramas de caja resumen las muestras válidas de los últimos 30 segundos a través del cursor seleccionado: la caja abarca el 50% central, su línea es la mediana, los bigotes se extienden hasta los puntos finales dentro de 1.5 veces el ancho de la caja, y los puntos marcan los valores atípicos. Un diamante blanco marca la muestra actual. Hasta que lleguen cuatro muestras válidas, la tarjeta muestra el punto actual y el recuento de muestras sin dibujar una caja de cuartiles. Los valores faltantes nunca se convierten en ceros. La irregularidad de giro predetermina los diagramas de caja; todos los seis cilindros comparten una escala centrada en cero. Los pares de ajuste de combustible también comparten escalas centradas en cero. Estas pantallas reutilizan los valores capturados y no generan solicitudes adicionales a la ECU.

Los canales disponibles incluyen el ciclo de purga EVAP, los voltajes de entrada delanteros O2 y MAF, y los estados de funcionamiento como acelerador cerrado, carga parcial/completa, corte de combustible en desaceleración y arranque del motor. En MS41.3, la herramienta verifica la bandera de banda ancha de tiempo de ejecución una vez cuando comienza la consulta. Si está habilitada, los canales disponibles incluyen la AFR real, la AFR objetivo, el voltaje de entrada de banda ancha configurado, la entrada seleccionada y el estado de emulación de banda estrecha.

Para MS41.0, MS41.1, MS41.2 y MS41.3, los Datos en Tiempo Real identifican el programa de corte de encendido instalado y la distribución de la RAM una vez que comienza la consulta. Cuando se reconoce, expone configuraciones de calibración independientes, entradas físicas y solicitudes independientes. La configuración de Launch Control y el estado de activación también requieren un programa de enganche de Launch Control instalado. La configuración de Launch Control incluye la polaridad del embrague, las RPM de corte suave y duro, la activación y la velocidad máxima, el TPS mínimo, la histéresis del encendido y el IPW fijo. Cuando la identidad del programa está ausente o no está disponible, estas filas específicas de la aplicación permanecen ocultas. El marcador de tiempo de ejecución sigue siendo un estado seleccionable independiente, en lugar de una prueba de instalación. Las revisiones actuales también exponen sus configuraciones de banda de tiempo y ángulo, las banderas de recuperación pendientes y el último estado/fuente de tiempo publicado. Los valores **desactivados** y los ángulos no válidos permanecen como etiquetas, en lugar de ser graficados como ángulos reales. El estado de tiempo publicado describe la decisión del firmware; no es el tiempo de chispa físico medido. Los ajustes de combustible nativos, el estado de la lambda, el estado del limitador de fábrica y los canales de calentador admitidos permanecen disponibles con el firmware de fábrica. Los canales nativos y de la aplicación seleccionados comparten el mismo plan de lectura y la muestra CSV completada. Los valores `O2 Heater Front/Rear` son el ciclo de trabajo del calentador comandado, no el tiempo de activación de la bobina de encendido. Los campos del calentador trasero y del monitor de lambda sin procesar se omiten en las versiones de firmware en las que las definiciones del registrador no proporcionan una dirección válida.

En MS41.3, el registrador también muestra los indicadores de falla del MAF y de activación manual de AlphaN. **Revisión de seguridad AlphaN** identifica una instalación completa de la versión V3 o V4. Si se detecta alguna de estas versiones, los canales de carga extendida del motor y de MAF/modelo están disponibles en las configuraciones que ofrecen lecturas válidas con la escala de carga requerida. El indicador de falla del MAF, por sí solo, no confirma que el parche de protección esté activo.

La cobertura de diagnóstico activa sigue las rutas de monitoreo presentes en cada firmware: MS41.0 protege la regulación de la sonda lambda, el voltaje O2, y la rutina compartida que contiene la detección de irregularidades/fallos de cada cilindro, además de los diagnósticos de la bobina/resistencia. Sus descriptores DTC predeterminados identifican los códigos de la bobina 29/31/30/3/1/2 y el código de la resistencia de retroalimentación 56, pero no contienen descriptores DTC dedicados para cada cilindro 238-243. La rutina de protección compartida omite el detector y las llamadas de diagnóstico posteriores durante un corte intencional; no se agrega una ruta DTC sintética 238-243. MS41.1 y MS41.2 también protegen las rutas de la parte trasera O2, el catalizador y los fallos de encendido; MS41.3 protege las rutas de la parte delantera/trasera O2, el catalizador, los fallos de encendido y la bobina/resistencia. La ejecución exacta de bytes fuera de línea verifica los descriptores y la ruta nativa del administrador de fallas. Los diagnósticos eléctricos O2-heater permanecen activos en cada versión.

Los datos en tiempo real son de solo lectura con respecto a la memoria flash.

<!-- pagebreak -->

## Codificación y conversión de transmisión guiada

### Codificación de módulos del vehículo

**ALTAMENTE EXPERIMENTAL - NO SE RECOMIENDA HASTA PRUEBAS ADICIONALES.** La misma precaución se aplica a la conversión de transmisión guiada. Mantenga la codificación original y un método de recuperación adecuado antes de cambiar un módulo.

La codificación de módulos requiere el modo K-Line normal; Direct Tap solo alcanza la ECU del motor.

1. Elija el chasis del vehículo y el módulo, luego seleccione **Leer configuraciones**.
2. La aplicación identifica la versión de codificación conectada y expone únicamente un perfil integrado exacto. Una versión de módulo desconocida permanece inaccesible.
3. Cambie solo las configuraciones comprendidas. **Mostrar opciones avanzadas** revela configuraciones específicas del equipo y referencias revisadas; no permite la edición de bytes sin formato.
4. Seleccione **Escribir Cambios** y revise los valores exactos de "de antiguo a nuevo" y el aviso de voltaje de la batería.
5. Mantenga el encendido en la posición ON y el motor apagado mientras escribe. Una operación exitosa lee el módulo de nuevo y requiere que la configuración decodificada coincida. Cicla el encendido antes de probar el cambio.

### Conversión guiada de transmisión

Los perfiles exactos E36/E39/E46 soportados se verifican individualmente. La conversión completa de E53/Z3 y las combinaciones de donantes no listadas no están disponibles.

La verificación de compatibilidad es de solo lectura. Solo admite una combinación exacta de chasis, computadora del motor, pedido del vehículo, módulo instalado y computadora de transmisión; un estado no resuelto o conflictivo detiene la operación antes de una escritura.

1. Conecte a través de K-Line normal, elija **Transmisión manual** o **Transmisión automática**, y seleccione **Verificar compatibilidad**.
2. Revise cada propietario reportado, advertencia, motivo de bloqueo y cambio planificado. Complete el trabajo mecánico de la transmisión y el cableado antes de continuar.
3. Seleccione **Confirmo que el cambio físico de transmisión se ha completado y que el vehículo está estacionado de forma segura**, y luego seleccione **Convertir a Manual** o **Convertir a Automático**.
4. Mantenga el encendido en la posición ON y el motor apagado hasta que la aplicación solicite explícitamente un ciclo. Antes de la primera escritura de un módulo, la aplicación archiva de forma permanente el estado anterior admitido y inicia un registro de recuperación. Cada módulo escrito se lee de nuevo antes de que avance el flujo de trabajo.
5. Cuando se le indique, apague el encendido, espere al menos 10 segundos y luego encienda el encendido con el motor detenido.
6. Confirme el ciclo completado y seleccione **Verificar Conversión**. La verificación final lee de forma independiente cada módulo modificado y el registro de transmisión DME aplicable.

Si una conversión se interrumpe, no inicie otro plan. Utilice **Recuperar Conversión Interrumpida...** para cargar el registro local verificado y, a continuación, complete el objetivo revisado o restaure la codificación original archivada. Si el resultado del registro de transmisión del DME no se resuelve, mantenga el encendido en ON y utilice la recuperación guiada; no se asume éxito ni retroceso.

<!-- pagebreak -->

## Adaptaciones

![Ejemplo de la pestaña de adaptaciones](images/adaptations.png)

Para MS42/MS43, la vista inicial **No leído** está vacía hasta que se realiza una lectura exitosa. Solo se ofrecen los valores aprendidos mapeados y los grupos de restablecimiento admitidos. Los valores desconocidos o no disponibles no se reemplazan con ceros. Después de que la ECU acepta un restablecimiento, la aplicación lee las mediciones nuevamente. Si la lectura falla, se borran los valores antiguos y se informa que el restablecimiento fue aceptado y que los nuevos valores no están disponibles.

Para MS41, **Leer adaptaciones** lee las tablas de adaptación de combustible, acelerador y seis tablas de adaptación de detonación de 16 por 4 desde la ECU del motor conectada. El ID de ECU exacto debe tener asignaciones de dirección y ejes; la operación se detiene cuando esas asignaciones no están disponibles en lugar de estimarlas. Los valores de combustible sin una asignación exacta se muestran como `-`. Las tablas de detonación utilizan columnas de carga, filas de RPM y grados de corrección.

**Restablecer adaptaciones** modifica el estado aprendido de la ECU y requiere confirmación. MS41.0 ofrece **Todas las adaptaciones** únicamente. MS41.1/.2/.3 ofrecen **Todas las adaptaciones**, **Adaptación de ralentí**, **Adaptación de detonación**, **Adaptación de lambda / ajuste de combustible** o **Adaptación de acelerador**. La ECU vuelve a aprender los valores seleccionados durante la operación posterior. Después del restablecimiento, la herramienta vuelve a leer los valores. Si esta actualización falla, se borra la pantalla anterior y se informa de que los valores actualizados no están disponibles.

<!-- pagebreak -->

## Datos de la ECU - MS42/MS43

La pestaña cambia de **EEPROM** a **Datos de la ECU**. Los controles de la EEPROM de MS42/MS43. MS41 permanecen disponibles al trabajar con MS41..

**Leer Identificación / Historial** lee la identificación, el VIN, el ISN y el historial de programación a través del diagnóstico normal. **Cargar Informe** y **Guardar Informe** abren y guardan ese informe. Esta operación no lee toda la memoria de almacenamiento.

El selector de memoria tiene opciones de almacenamiento separadas:

| ECU | Memoria | Propósito |
| --- | --- | --- |
| MS42 | Registro de memoria flash, 16 KiB | Valores aprendidos retenidos y registros de diagnóstico |
| MS43 | EEPROM, 2 KiB | EEPROM serial, almacenado del byte menos significativo primero |
| MS43 | Bancos de memoria flash, 16 KiB | Almacenamiento sin formato cuyo uso operativo permanece sin verificar |

**Leer Diario de Flash**, **Leer EEPROM** o **Leer Bancos de Flash** utiliza el lector RAM correspondiente cuando está disponible. Las lecturas de Flash pueden volver a la configuración de fábrica DS2; el MS43 EEPROM no tiene una función de retorno a la configuración de fábrica DS2. Una copia de seguridad de un banco de memoria Flash que contiene bytes FF no es una copia de seguridad de EEPROM.

**Inspeccionar / Editar Respaldo** muestra campos decodificados, comprobaciones y bytes sin procesar. Los valores establecidos tienen unidades y nombres; los campos desconocidos permanecen sin procesar o de solo lectura. Se requiere una calibración coincidente para los campos y ejes de tabla dependientes de la calibración. El editor admite deshacer/rehacer, comparaciones y reparación explícita de comprobaciones seleccionadas. El desplazamiento con la rueda del ratón no cambia los valores.

Aplique los cambios a la copia de seguridad cargada y luego utilice **Guardar copia de seguridad cargada** para conservarlos. **Restaurar copia de seguridad cargada** es una escritura confirmada separada con relectura. Si se interrumpe, utilice **Reintentar restauración de almacenamiento** mientras la sesión permanezca disponible. La programación normal y el "grafting" de identidad no ejecutan esta restauración. La memoria seleccionada y la copia de seguridad cargada se etiquetan de forma independiente.

<!-- pagebreak -->

## EEPROM - MS41

![Espacio de trabajo de EEPROM](images/eeprom.png)

La pestaña EEPROM funciona con una imagen física de 512 bytes, específicamente el modelo 24C04. Cargar un archivo o una `EEPROM` entrada de Bins reemplaza esa misma imagen; ninguna de estas acciones escribe en el hardware.

> [!DANGER]
> No escriba un espejo de RAM en vivo corto con relleno de 512 bytes, una captura uniforme fallida, ni una imagen cuya disposición exacta de MS41 sea desconocida. Los datos de EEPROM pueden contener la identidad y la codificación del vehículo; mantenga las capturas privadas.

### Cargar e inspeccionar una imagen

1. Seleccione **Abrir Archivo EEPROM...**, o seleccione una entrada `EEPROM` en **Archivos BIN** y elija **Abrir en > EEPROM**.
2. Confirme la disposición MS41 detectada. Si no se resuelve, active **Anulación manual** y seleccione la disposición de programa MS41.0, MS41.1, MS41.2 o MS41.3 exacta antes de editar o escribir.
3. Seleccione **Ver / Editar...**. La vista **Decodificada** proporciona categorías, búsqueda, ediciones de tipo y celdas de aprendizaje de detonación. Las ediciones avanzadas requieren un desbloqueo explícito. **Hex** conserva la edición de bytes experta, que está deshabilitada de forma predeterminada. Deshacer y Rehacer se aplican al borrador actual.
4. Las comprobaciones de registros modificados utilizan el propietario de EEPROM compartido. **Reparar comprobaciones seleccionadas** es una acción separada y confirmada para los registros inválidos seleccionados; la reparación no valida su carga útil. **Comparar archivo…** muestra los cambios con nombre y sin formato. Un archivo BIN opcional proporciona ejes de detonación verificados a través de la definición de calibración activa.
5. Seleccione **Aplicar Cambios**, revise las diferencias y confirme para devolver la imagen editada a la pestaña EEPROM. Esto actualiza solo el objetivo que se muestra; no escribe en el hardware.
6. Utilice **Guardar Copia...** cuando se requiere una copia adicional sin conexión.

<!-- pagebreak -->

### Agente de la ECU

El Agente de la ECU requiere un programa MS41.0-MS41.3 conectado y reconocido, con su entrada Soft-BSL instalada correspondiente y evidencia de identidad activa.

1. Seleccione **Leer EEPROM...**. Una captura estable de 512 bytes se archiva en Bins antes de ofrecer una copia externa adicional.
2. Cargar o editar el objetivo exacto y verificar que el diseño seleccionado coincida con el programa conectado.
3. Seleccione **Escribir Imagen Cargada...**, revise la fuente y el diseño, luego escriba `WRITE EEPROM`.
4. El escritor guarda una imagen anterior inmutable, compara antes de escribir, escribe solo los bytes modificados con verificaciones de registro, y requiere una lectura completa y exacta del dispositivo. Si la EEPROM ya coincide, no se envía ninguna escritura.

Si una escritura se vuelve incierta, mantenga el encendido en ON y no desconecte el adaptador. Seleccione **Resolver Escritura Pendiente...**. La sesión retenida primero consulta el estado actual; si se requieren operaciones preparadas restantes, solicita `RESUME EEPROM`. Después de la resolución, realice y guarde una lectura completa antes de realizar otro cambio.

### CH341A Programador

Desconecte la sesión de la ECU normal y mantenga la ECU sin alimentación y aislada.

1. Seleccione **Detectar CH341A**. La detección enumera los dispositivos USB; no lee la EEPROM.
2. Seleccione **Leer EEPROM...** para obtener y archivar una captura completa y estable del dispositivo.
3. Cargar o editar el objetivo previsto y confirmar su diseño exacto.
4. Seleccione **Escribir Imagen Cargada...** y escriba `WRITE EEPROM`. La misma sesión de programación realiza una prelectura estable, guarda la imagen anterior, escribe solo los bytes modificados y verifica el objetivo completo.
5. **Recuperación de la ECU con semilla...** solo está disponible para la captura verificada que se muestra cuando su marcador es válido. **Restaurar estado pre-semilla...** utiliza solo los bytes originales exactos capturados por esa operación de semilla; nunca los adivina.

Después de volver a conectar el programador o reiniciar la aplicación, detecte y lea la EEPROM nuevamente. La opción de restauración solo estará disponible cuando se encuentre la copia original guardada exacta; las copias de seguridad faltantes o conflictivas permanecerán bloqueadas.

Después de un resultado de escritura CH341A incierto, realice y guarde una lectura completa nueva antes de cualquier otra modificación.

<!-- pagebreak -->

## Archivos sin conexión, conversión y archivos Bins

### Analizador de ROM

Cargue un archivo BIN de calibración o completo compatible para inspeccionar su tamaño, la identidad de la ECU/software, el VIN, las sumas de verificación y la información de definición correspondiente. No se requiere conexión a la ECU. MS42/MS43 utiliza definiciones XDF correspondientes; MS41 utiliza su formato XML.

Para habilitar la coincidencia de parámetros:

1. Seleccione **Cargar Definición...** y elija una MS41 definición XML o una MS42/MS43 definición XDF.
2. La herramienta valida la definición y la copia en el registro específico del usuario.
3. Utilice la lista de **Definiciones** para cambiar entre las definiciones registradas. La selección persiste a través de los reinicios de la aplicación.
4. Seleccione **Eliminar** para eliminar solo la copia registrada. La definición original nunca se modifica.

Si ya existe un archivo con el mismo nombre que el que se está importando y tiene el mismo contenido, se selecciona la copia existente. Si el contenido es diferente, la herramienta le preguntará antes de reemplazar la copia registrada. La operación de programación y la de extracción de datos no dependen de las definiciones del analizador de ROM.

![Ejemplo de analizador de ROM](images/rom-analyzer.png)

Seleccione **Abrir en Ventana...** en la sección de Parámetros para obtener una tabla más grande y redimensionable. La ventana separada permanece sin modo, tiene su propio filtro y control solo para escalares, admite la clasificación de columnas y se actualiza automáticamente cuando se carga el archivo BIN o se selecciona una definición.

![Ventana de parámetros del analizador de ROM independiente](images/rom-analyzer-parameters.png)

Detenga el proceso si el analizador informa una combinación de programa/calibración híbrida. Una imagen híbrida puede contener código y calibración de diferentes variantes MS41 y está bloqueada para la programación normal.

### Parcial / Completa

- **De completo a parcial:** extrae 24 KiB de MS41, 32 KiB de MS42 o 64 KiB de MS43, utilizando el diseño de familia correspondiente.
- **Parcial a Completo** reemplaza la calibración en una base completa seleccionada.
- Las conversiones de variantes conservan o reemplazan la identidad únicamente según el flujo de trabajo explícito. La misma política de conversión se aplica a MS41.0, MS41.1, MS41.2 y MS41.3..

<!-- pagebreak -->

### Archivos BIN

Los catálogos de archivos incluyen los creados por lecturas, respaldos y composición de parches. Las entradas incluyen la variante disponible, el tipo, los metadatos VIN/CAL, notas y la fuente. Utilice notas descriptivas y conserve una imagen original en buen estado por separado de las imágenes editadas o parcheadas. Los archivos recién catalogados también registran una identidad SHA-256 para que se pueda identificar posteriormente un archivo reemplazado o modificado externamente.

La barra de herramientas compacta mantiene visibles las opciones Importar, Respaldo de la ECU, Comparar y Flashear. **Abrir en** agrupa las opciones Ajuste, Desbloqueador BSL, Parches, Configuración de la ECU y Destinos de EEPROM. Utilice el filtro de carpeta y **Organizar > Nueva carpeta…**, **Renombrar imagen…** y **Mover a carpeta…** para organizar las imágenes. Las carpetas son directorios reales ubicados dentro de las copias de seguridad. Los movimientos y los cambios de nombre conservan los metadatos cuando la coincidencia del archivo es inequívoca; los nombres de archivo conflictivos no se sobrescriben.  **Explorar > Actualizar** también descubre archivos compatibles gestionados fuera de la aplicación.  Bajo **Explorar**, **Explorar registros…** y **Explorar archivos de recuperación…** proporcionan árboles de archivos con filtrado de nombres de archivo, copia de exportación y acceso a la carpeta nativa; los registros CSV completados se abren en el visor integrado.

**Abrir en > Suite de Ajuste** requiere una instalación compatible de BimmerStein Suite de Ajuste y está deshabilitado cuando esta no está instalada o necesita una actualización. El botón "Iniciar" verifica la instalación y valida el archivo BIN seleccionado. Crea una copia editable en `editor/`, manteniendo el archivo original catalogado sin cambios. Importe el resultado después de guardarlo en la Suite de Ajuste.

Seleccione exactamente dos entradas y elija **Comparar** para obtener un informe de solo lectura de su identidad SHA-256, variantes de programa/calibración, estado de checksum, parches instalados, número de bytes modificados y rangos de direcciones modificados. Cuando compare una ROM completa con una configuración, el informe marcará la comparación como solo de calibración. Los conteos de bytes y los rangos de direcciones cubren la calibración en la estructura de la familia. Las regiones de arranque y programa están excluidas. Las entradas más antiguas reciben un hash de referencia al cargarse por primera vez, después de que se verifica su tamaño almacenado; este hash de referencia no puede probar el historial anterior del archivo.

Para dos entradas de EEPROM, la función "Comparar" muestra las diferencias decodificadas y de bytes sin procesar cuando sus diseños conocidos coinciden. Los diseños desconocidos o diferentes se comparan solo como bytes sin procesar. MS42 16 KiB de almacenamiento retenido y MS43 2 KiB de EEPROM también admiten la comparación de campos con nombre cuando ambos archivos identifican el mismo diseño compatible. Para MS43 16 KiB de memoria flash retenida o un diseño ambiguo, el informe muestra los cambios de bytes sin procesar.

Seleccione una entrada de ROM completa compatible y elija **Parches** para cargarla en la pestaña de Parches. Puede guardar la imagen editada en formato Bins o revisarla para realizar una programación directamente desde la memoria.

Seleccione una configuración (tune) reconocida o una entrada de ROM completa y elija **Recuperación BSL** para cargar la imagen de referencia y abrir esa pestaña: MS41 utiliza 24/256 KiB, MS42 utiliza 32/512 KiB y MS43 utiliza 64/512 KiB. Esto prepara los controles solamente; no se conecta, no aprueba un plan ni programa la ECU. El archivo selecciona la familia y una configuración (tune) selecciona la región de la **calibración**. Revise la familia y la región antes de continuar; MS41 también requiere el chip y la mitad física correctos.

<!-- pagebreak -->

## Parches de firmware

![Selección de la modificación con el estado de madurez, instalación y validación.](images/patches.png)

La pestaña Patches carga una imagen base compatible, verifica qué parches se aplican, detecta las revisiones ya instaladas y obsoletas, valida las dependencias y las colisiones de bytes, y vuelve a calcular las sumas de verificación necesarias. Windows ofrece las mismas acciones de salida para los parches MS41 y las listas importadas MS42/MS43 XDF.

El pie de página muestra el nombre de archivo base y la identidad del programa/calibración; pase el cursor para ver la ruta completa y los detalles. El progreso de la operación tiene prioridad temporalmente. Las advertencias híbridas permanecen al principio del resumen.

Seleccione una imagen editable y elija **Configurar**. **Configurar \*** indica configuraciones pendientes. **Guardar en Bins…** le permite nombrar la imagen en **Modificada** y la convierte en la base de trabajo. Después de guardar, haga clic en el nombre del archivo para seleccionar la imagen en Bins. **Grabar…** abre su ventana de revisión de escritura. **Exportar BIN…** guarda una copia exacta de esa imagen donde usted elija.

Elija **Grabar sin guardar…** para revisar una imagen temporal. **Exportar BIN…** también está disponible en esta revisión, incluso cuando está desconectado. Exportar mantiene la revisión abierta. Cancelar regresa a sus ediciones pendientes. Continuar utiliza las comprobaciones normales de escritura de la ECU. El flujo de trabajo temporal conserva los registros de reversión XDF para las imágenes exportadas o enviadas. Deseleccionar una actualización descarta su configuración pendiente; cargar una base diferente borra todos los cambios pendientes.

Los ajustes numéricos utilizan controles numéricos. Puede ingresar un valor dentro del rango; **Revisar cambios** muestra el valor redondeado. El botón **Seguir configuración original**, **Automático** o **Cero predeterminado** seleccionado conserva ese modo. "Seguir configuración original" muestra el valor de la calibración cargada cuando es un escalar fijo; la inyección y la lógica original VANOS se calculan por la ECU. Desactive el modo para ingresar un valor personalizado.

La lista muestra la versión, la madurez, el estado de instalación, las advertencias de validación y bloqueo de cada parche. **Detalles** agrega la descripción, el ID, las dependencias y los requisitos de escritura de arranque; presione **Esc** o haga clic fuera para cerrarlo. **Configurar**, **Quitar** y **Detalles** permanecen en la misma posición en cada fila; las acciones no disponibles están atenuadas.

### Estado y migración

- **Instalado / No instalado** indica si la firma de esa revisión está presente en la imagen cargada.
- **Madurez:** registra la etapa de la actualización, incluyendo Experimental, Beta, Estable o Obsoleto. El corte de encendido y el control de lanzamiento muestran **ALTAMENTE EXPERIMENTAL**; **-** significa que no se asignó un nivel de madurez.
- **Obsoleto - eliminar solo:** identifica una revisión histórica conservada para una detección y eliminación segura. Los descriptores obsoletos no se ofrecen para una nueva instalación.
- **No probado / Requiere prueba** indica pruebas incompletas del vehículo o validación física requerida. **Probado** registra pruebas confirmadas dentro del alcance indicado en **Detalles**.
- **Emulador verificado**, **Probado en banco** y **Probado en vehículo** identifican el alcance de la prueba registrada. Los resultados del emulador o de la prueba en banco no implican la validación del vehículo; **Detalles** conserva las notas completas de la prueba.
- Los parches de la región de arranque requieren una ruta de transferencia que pueda entregar realmente sus bytes.

Las instalaciones nuevas usan Corte de Encendido V23 en las cuatro versiones compatibles de MS41. Launch Control usa V21 en MS41.1 y V20 en MS41.0, MS41.2 y MS41.3. Al seleccionarlo también se instala la lógica de corte compartida. El limitador independiente puede permanecer desactivado. Retira Launch Control antes de quitar Corte de Encendido.

En MS41.1, guarda los ajustes, retira la versión anterior de Launch Control e instala V21. Revisa los ajustes después. V21 reubica la marca de revisión para permitir la escritura completa por DS2 de fábrica. Para ambos parches, usa una herramienta que escriba la zona ampliada del programa. Una herramienta anterior puede omitir código aunque la suma de verificación sea correcta.

V23 conserva el conteo de muestras de voltaje de la batería cuando el escaneo del ADC se reinicia. Mantiene el comportamiento del inyector de V22 durante el corte de chispa y la corrección del registro de encendido V21. Después de la liberación, un pulso ya abierto finaliza en su fecha límite programada. Una nueva inyección primaria utiliza su ancho de cilindro normal.

**Comportamiento de la revisión anterior y historial de pruebas**

V21 asigna registros separados para los cálculos del ángulo final, de modo que una interrupción del cigüeñal pueda actualizar el conteo de dientes mientras la ECU calcula el tiempo de encendido. La versión revisada de V21 verifica el ancho de pulso fijo del inyector en comparación con el tiempo transcurrido entre arranques en el mismo inyector. En la operación secuencial continua, ese intervalo es de dos revoluciones del cigüeñal. Diferentes inyectores pueden estar abiertos al mismo tiempo. Si una repetición temprana alcanza a un inyector durante su pulso fijo, V21 omite esa repetición y cierra el inyector en el tiempo original. Después de que se libera el corte de chispa, el inicio del siguiente inyector utiliza el ancho calculado por la ECU, incluso si el siguiente cálculo de combustible aún está pendiente. Si esa duración corregida es cero, V21 omite el inicio y permite que cualquier pulso en curso finalice. En la trayectoria normal de encendido, V21 guarda la marca de tiempo del diente al inicio de la interrupción. Un segundo diente puede permanecer pendiente mientras la ECU programa la inyección de combustible y el encendido para el primero. Un pulso suplementario mantiene la función de apagado nativa del diente del cigüeñal. El diagnóstico de la bobina también rastrea de qué cilindro proviene la muestra de tiempo de combustión que resultó de una chispa omitida, para que otros cilindros aún puedan reportar fallas. La versión original V21 limitaba un pulso al tiempo entre cilindros adyacentes. Ambos parches son **ALTAMENTE EXPERIMENTAL**. La interrupción de carga de la bobina V20 podría retrasar el arranque en bordes muy cercanos. V21 aún está evaluando la interrupción mencionada. En las pruebas del emulador, V21 coincidió con el pin de la ventana de detonación original en la apertura y cierre de los dientes. Cuando varias interrupciones coincidieron con la inyección de combustible, la ventana se abrió más tarde de lo normal. La sincronización bajo carga sigue siendo un problema pendiente. Durante la adquisición, las interrupciones del árbol de levas y del cigüeñal pueden solicitar un grupo de tres inyectores. V21 omite una solicitud de grupo con duración cero y cierra un inyector recién iniciado si su plazo ya ha expirado. Una solicitud ordinaria secundaria extiende el pulso en la fase del temporizador estándar. Esto se mantiene en todos los desplazamientos probados en 64, MS41.0, MS41.1, MS41.2 y SS1v2.. Cuando un pulso de grupo válido aún se está ejecutando, un valor primario fijo lo permite finalizar en su plazo original. El T6 mecanismo de respaldo separado aún puede sobrescribir un plazo activo del inyector o usar el ancho fijo anterior después de la liberación en una prueba de sincronización forzada. En la reproducción en el emulador a 4,000 RPM, la eliminación y restauración de los dientes del cigüeñal reveló un V21 error de fase del cigüeñal. La V21 corregida conserva el número de dientes recuperado y reanuda el encendido y la inyección. Con una pérdida más prolongada del cigüeñal y la leva presente, todos los pulsos de inyector de 21 de respaldo utilizaron anchos normales. La sincronización física y el comportamiento del vehículo en condiciones reales aún no se han verificado.

La protección AlphaN V4 ante fallas del MAF está disponible para MS41.3. Cuando se confirma una falla del MAF, el motor utiliza la carga calculada por el modelo mientras el diagnóstico continúa evaluando la medición del MAF. La versión V4 también utiliza el eje de RPM propio de la curva de falla del TPS. Se realizaron pruebas específicas de V4 en el emulador. La validación en banco y en vehículo sigue pendiente. Las instalaciones completas que coincidan con V1, V2 o V3 pueden actualizarse a V4. La herramienta de parches rechaza las instalaciones parciales o mixtas.

El controlador de memoria flash AMD 29F V5, CalGuard V6, Soft-BSL, la entrada V2 y el cargador V12 tienen un estado de validación **Probado** después de la confirmación del propietario. Este estado se aplica a las configuraciones registradas; consulte **Detalles** para conocer el alcance de la prueba. El corte de encendido V23 y el control de lanzamiento aún requieren validación del vehículo. Los resultados de la prueba en banco son específicos de la ECU, el dispositivo de memoria flash y el banco probados; **Detalles** registra ese alcance. Eliminar CalGuard también elimina su tiempo de espera de inicio, mientras que se conserva Soft-BSL y el controlador de memoria flash.

### Actualización de parches existentes

Los modelos compatibles, reconocidos exactamente, pueden actualizarse al par de encendido/inicio correspondiente, conservando sus configuraciones. Revise ambas configuraciones, los nuevos controles y las dependencias antes de la programación. Una instalación parcial o incompatible debe seguir las instrucciones de eliminación o recuperación de la aplicación; no combine revisiones incompatibles.

Las revisiones obsoletas permanecen detectables para la actualización o eliminación. Las instrucciones históricas no son el procedimiento de instalación para el par actual. Actualizar la aplicación por sí sola no cambia el firmware ya instalado en una ECU.

Los datos de aprendizaje y las observaciones afectadas esperan las condiciones de recuperación nativas y nuevas muestras. Los fallos eléctricos, el comportamiento de respaldo, DTC100/DTC214, la evidencia previa de fallos de encendido o apagado y los resultados completos del catalizador siguen siendo válidos. Un número de DTC por sí solo no identifica su causa.

La aplicación de un parche experimental requiere una confirmación explícita. La validación fuera de línea no garantiza un comportamiento seguro en el motor.

> [!DANGER]
> **PELIGRO DEL CORTE DE ENCENDIDO.** El corte de encendido sigue siendo experimental. Puede suprimir la chispa mientras la inyección continúa con el ancho de pulso fijo predeterminado o configurado. El combustible sin quemar puede dañar los convertidores catalíticos y los componentes del escape; nunca lo utilice en un automóvil con convertidores catalíticos. Sus protecciones de adaptación de combustible y diagnósticas están verificadas con bytes exactos, pero no están validadas para vehículos.

### Definición de parche agrupado

La versión incluye `BimmerStein MS41 Patch Definitions.xml` junto con el ejecutable. Cárguelo en un editor de calibración compatible para configurar los elementos agregados por los parches correspondientes. Instale primero el parche de firmware y verifique la variante de la ECU, el ID de calibración y la revisión del parche. Una definición incorrecta puede mostrar tablas incorrectas o escribir en las direcciones de calibración incorrectas.

### Iniciar activación y desactivación

**Siempre (sin interruptor)** trata la entrada como activa, manteniendo las velocidades y los controles de acelerador. Se activa solo por debajo de la velocidad de activación, con el sensor de posición del acelerador (TPS) en o por encima del valor mínimo. Un interruptor activado permanece activo durante la fase de desaceleración hasta que la velocidad alcanza el valor máximo o el TPS cae por debajo del valor mínimo; soltar el embrague mantiene este interruptor activo durante la desaceleración. Soltar un interruptor físico finaliza el tiempo fijo opcional, incluso mientras el interruptor limitador permanece activo. Después de soltarlo, solo puede reactivarse por debajo de la velocidad de activación. La velocidad de activación debe ser de al menos 1 km/h; configúrela en 1 para permitir la activación a una velocidad reportada de cero. La polaridad del embrague solo se aplica a los modos con interruptor físico. Una polaridad inválida desactiva esos modos. En las cuatro variantes admitidas, un fallo de velocidad del vehículo diagnosticado desactiva el lanzamiento. Una retención de alta carga en reposo también puede calificar como este fallo nativo y liberar el límite inferior de RPM del lanzamiento. Una velocidad de activación configurada como cero en una configuración anterior debe corregirse antes de habilitar o actualizar una configuración habilitada.

### Modo de lanzamiento con corte de combustible

El modo de combustible utiliza el valor más bajo entre la configuración fija de lanzamiento y el umbral nativo. El modo automático aún solicita un corte suave más 96 RPM, limitado a ese umbral nativo. El RPM suave utiliza independientemente el valor más bajo entre el nativo suave y el suave de lanzamiento. El RPM duro puede estar por debajo, igual o por encima del RPM suave; establecerlo en un valor más bajo no cambia el RPM suave. La ruta "hard" acelera el corte gradual nativo en lugar de cortar instantáneamente cada cilindro. El comportamiento original puede comenzar a restaurar el combustible mientras el RPM aún está por encima de una configuración fija inferior.

Dos configuraciones solo para combustible tienen como valor predeterminado **Seguir configuración de fábrica**:

- **Histéresis de combustible B:** la restauración por etapas comienza estrictamente por debajo de las RPM efectivas suaves menos este valor.
- **Histéresis de combustible A:** elimina las etapas limitadoras restantes estrictamente por debajo de las RPM efectivas suaves menos este valor. La restauración por etapas puede finalizar antes de que se alcance este umbral.

Ambas configuraciones utilizan pasos de 32 RPM, aceptan 0-8128 RPM y permanecen independientes. La resta se satura en cero. **Leer configuración original** lee la calibración original correspondiente. Al menos uno de A o B debe estar por debajo del RPM de lanzamiento. Si ninguno permite la recuperación, V20 libera el lanzamiento y devuelve el control al limitador nativo. Cuando la configuración original está activa, se alcanza el umbral de RPM original o el lanzamiento se desactiva durante un corte activo; la histéresis original permanece seleccionada hasta que finaliza ese episodio de corte. Reactivar durante ese episodio no restablece los contadores nativos ni reemplaza la histéresis original. Las configuraciones de encendido solamente se ignoran en el modo de combustible.

### Modo de corte de encendido y suministro de combustible

En modo de encendido de lanzamiento, las RPM fijas se ignoran. El corte de chispa comienza en o por encima de las RPM suaves de lanzamiento y se libera estrictamente por debajo de las RPM suaves menos la histéresis de RPM de encendido, a menos que el limitador de velocidad o el acelerador se liberen primero. Todos los valores de RPM utilizan pasos de 32 RPM. El MS41.3 Control de lanzamiento actual utiliza un almacenamiento de calibración dedicado y se puede configurar con control de sobrealimentación. Siga cualquier mensaje de eliminación para una instalación histórica que se superponga a otros datos de calibración.

Los modos de encendido independientes "Ignition Cut" y "Launch" tienen configuraciones separadas de histéresis de RPM y ancho de pulso del inyector fijo. El ancho fijo se aplica mientras la solicitud de corte de chispa correspondiente está activa; seleccionar un rango de retardo de encendido no lo habilita. **Conservar la inyección original** utiliza el cálculo de inyección de la ECU. Un valor personalizado de **0 ms** es un pulso base válido, pero no garantiza el cierre del inyector. Las correcciones nativas de cilindro y batería, la programación y los cortes de combustible aún se aplican. La versión revisada V21 vuelve al ancho calculado por la ECU durante la reactivación del encendido, la inyección agrupada y la inyección suplementaria, o cuando un pulso corregido es demasiado largo para su cilindro. El modo de combustible de lanzamiento ignora estas configuraciones de encendido y utiliza el limitador de combustible por etapas nativo.

### Ajuste opcional de la sincronización del encendido

Los modos de encendido independientes "Ignition Cut" y "Launch" tienen configuraciones de **rango de retardo de encendido** y **ángulo fijo de corte de encendido**. El rango define una región de RPM por debajo del umbral de corte de chispa correspondiente; es independiente de la histéresis de RPM y no afecta la inyección de combustible. Su valor inicial es **192 RPM**. Un ángulo habilitado requiere un rango positivo menor que el RPM de corte.

**Ángulo fijo de corte de encendido** por defecto está en **Desactivado**. Un ángulo personalizado es absoluto, de -23.625 a 0 grados antes del punto muerto superior (BTDC), en incrementos de 0.375 grados. Los valores negativos indican después del punto muerto superior. Cero selecciona el punto muerto superior; no es lo mismo que Desactivado.

El modo de lanzamiento tiene su propio **ángulo de encendido de corte de combustible**, por defecto **Desactivado**, con el mismo rango y pasos de ángulo absoluto descritos anteriormente. La función de anulación comienza cuando un lanzamiento en modo de combustible alcanza su primer umbral suave o duro. Continúa hasta que se restablece el suministro de combustible y las RPM están por debajo de ese umbral. Desactivar el interruptor físico seleccionado, dejar de exceder los límites de velocidad/acelerador o que la intervención del limitador nativo finaliza la solicitud de sincronización opcional del modo de combustible. La activación por sí sola no cambia la sincronización. El modo de corte de encendido ignora esta configuración del modo de combustible; el tiempo de descarga y la inyección permanecen bajo sus controles existentes.

Para el tiempo de encendido opcional activo, V21 utiliza el valor más reciente entre el ángulo seleccionado y el tiempo de encendido protegido nativo de la ECU: no avanza el tiempo de encendido más allá de esa protección. Los fallos de entrada nativa y del sensor de detonación mantienen su efecto de veto. Las correcciones de detonación aprendidas se conservan; el aprendizaje afectado espera a que se produzcan cortes reales de chispa o cambios de tiempo de encendido, y se requiere una recuperación de muestra nueva. Cuando el tiempo de encendido nativo ya cumple con el ángulo solicitado, esa configuración por sí sola mantiene activos el muestreo de oxígeno y los ajustes de combustible a corto plazo.

La telemetría ordinaria del ángulo solicitado no muestra esta anulación de programación final. Las comprobaciones de software no reemplazan la validación en banco y en vehículo.

### Composición segura

1. Cargar o leer una imagen base compatible.
2. Retire cualquier predecesor detectado cuando se le indique.
3. Seleccione los parches y dependencias requeridos, y luego use **Configurar** para establecer sus parámetros.
4. Revise las advertencias no probadas y de bloqueo, y verifique los requisitos de escritura de arranque en **Detalles**.
5. Construya la imagen e inspeccione el registro de construcción.
6. Grabe el resultado archivado a través del flujo de trabajo normal de memoria flash solo después de revisarlo.

<!-- pagebreak -->

## Configuración de la ECU y VIN / EWS

### Configuración de la ECU

MS42/MS43 Ofrece calibración específica de la revisión y controles de programa admitidos. Lea la ECU conectada o abra un archivo correspondiente antes de realizar modificaciones. Los cambios de programa utilizan el escritor de imagen completa compartido; los cambios de calibración solo utilizan la ruta de calibración. Las opciones de inmovilizador y suma de comprobación solo aparecen para las revisiones admitidas. Al copiar la configuración de otra revisión, revise los elementos omitidos. Un objetivo solo recibe las opciones que admite. Al guardar una calibración MS43 editada, la aplicación utiliza el contexto de programa correspondiente de la fuente. Si este no está presente, seleccione una ROM completa de 512 KiB como referencia de suma de comprobación. No se asume un VANOS global, una desactivación completa de la detonación, una conversión de IACV o un control completo de ASC a partir de una configuración con un nombre similar. El aprendizaje de la adaptación de octano no desactiva la detección ni la corrección de la detonación.

En la configuración de la ECU de Windows, un archivo abierto desde "Bins" utiliza **Guardar en Bins…** y crea una copia con nombre en **Configurado**. Para un archivo abierto en otro lugar, **Aplicar y Guardar…** le permite elegir el nombre y la ubicación. Ambos muestran **Grabar…** y **Exportar BIN…** inmediatamente después de guardar. **Grabar sin guardar…** abre la misma revisión de imagen temporal que "Parches". Para ediciones de la ECU en vivo, **Escribir en la ECU** ofrece **Exportar BIN…** en su confirmación de escritura. Seleccione **Guardar copia editada en Bins** si desea una copia con nombre de la imagen editada en **Configurado**.

Para una edición en vivo de MS42/MS43 en Windows, la confirmación muestra el valor de cada configuración modificada en la lectura de la ECU y el valor que ha seleccionado. Cada configuración se marca como **escritura de calibración** o **escritura completa** para que pueda ver qué cambio define el alcance general. La aplicación escribe solo la calibración (32 KiB en MS42, 64 KiB en MS43) o el programa y la calibración de una imagen completa de 512 KiB. Las escrituras de configuración en vivo preservan el sector de arranque.

**Respaldar la imagen original de la ECU** guarda la imagen de 512 KiB sin modificar antes del borrado. Es la misma opción de respaldo que aparece en la pestaña Programación y es independiente de la opción para guardar la copia editada. Puede usarse como respaldo una lectura completa mediante RAM realizada en la misma sesión, siempre que la ECU no haya cambiado. Si la escritura se hace mediante DS2 de fábrica, también puede usarse una lectura completa de diagnóstico. Si durante la preparación solo se leyó la calibración o si la lectura de diagnóstico disponible es insuficiente para escribir mediante RAM, la aplicación realiza el respaldo completo requerido.

Los siguientes detalles describen MS41:

ECU Config muestra las configuraciones de calibración admitidas, ya sea en modo de archivo o en modo de ECU conectada. Lea primero los valores actuales, modifique solo las opciones comprendidas y escriba a través de la ruta protegida normal. Algunas opciones afectan la verificación de la suma de comprobación o las funciones principales del motor; sus advertencias no son intercambiables con la casilla de verificación opcional de verificación de lectura inversa del host.

Para una edición en vivo de MS41 calibración en Windows, elija **Sí** en **¿Realizar copia de seguridad primero?** para guardar la imagen completa de la ECU de 256 KiB en formato Bins. La escritura solo modifica el sector de calibración de 24 KiB.

Las opciones de retroalimentación del sensor de oxígeno se resuelven a partir del ID de CAL exacto porque ID41, ID42, ID59 y ID85 no comparten un byte de codificación 6. La opción ID12/ID60 O2 de desactivación sigue siendo experimental y solo está disponible para un objetivo de ROM completa. Seleccione primero **O2 Programa de retroalimentación = Desactivado**; la sección de calibración mostrará entonces **Sensores de oxígeno = Desactivado (Experimental)**. Cambiar el programa de retroalimentación de nuevo a activado elimina esa opción de calibración.

En modo de ECU conectada, **Leer de la ECU** habilita los controles de programa soportados. Si la conexión actual ya tiene una lectura completa archivada, la aplicación la reutiliza. De lo contrario, un cambio de programa hace que **Escribir en la ECU** lea y archive la ROM no modificada de 256 KB antes de aplicar la configuración seleccionada. Los cambios de calibración únicamente conservan la ruta de escritura parcial más rápida de 24 KB. Los cambios de programa se pasan al mismo escritor de ROM completo protegido que utiliza la pestaña Flash, incluyendo la selección automática de Soft-BSL/nativa-rápida/estándar-DS2 y la opción de retroceso, las comprobaciones de suma de verificación y de familia de memoria flash, la política de la región de arranque, la confirmación y la verificación opcional de lectura. El flujo de trabajo de configuración nunca utiliza una imagen base de variante diferente como una conversión de firmware.

### Edición del VIN

Para MS42/MS43, **Leer VIN / AIF** lee el VIN actual y el historial de programación. Las escrituras de VIN utilizan una ranura de historial libre siempre que sea posible y manejan el historial completo o interrumpido a través del flujo de trabajo compartido de escritura/recuperación de RAM. Mantenga las copias de seguridad originales.

**Borrar datos de inicialización (ISN)** elimina los datos de ISN/emparejamiento compatibles. **También borrar VIN e historial de programación** es opcional. La alineación de EWS no se realiza automáticamente. El comportamiento de emparejamiento alterado de 43X001 no se ofrece como una función de borrado de datos de inicialización estándar.

En MS41, la edición del VIN mediante Soft-BSL lee, modifica y vuelve a escribir el sector correspondiente. Requiere un cargador compatible instalado, la identificación de la familia de memoria flash, una conexión D2XX y una copia del sector de identidad obtenida en la conexión actual. La aplicación modifica únicamente el campo del VIN codificado y conserva el resto del sector de borrado.

### MS41 Alineación de EWS2

La alineación de EWS es independiente de la edición del VIN. Lee un ISN DME en vivo, aplica la codificación EWS2 validada, vuelve a verificar el valor inmediatamente antes de la transmisión y requiere el reconocimiento esperado de EWS.

### MS42/MS43 sincronización EWS

MS42/MS43 Proporciona **Sincronizar EWS...** y **Restablecer Valor Inicial...** para su flujo de trabajo EWS3.3. Ambos utilizan el módulo DME y EWS conectado y requieren una confirmación explícita. Lea el resultado devuelto: una falta de coincidencia o un valor inicial no disponible no indican una sincronización exitosa.

Estos son independientes del procedimiento de transferencia de ISN EWS2 de MS41, la edición de VIN y la inicialización. La inicialización no ejecuta automáticamente ninguna de estas acciones; el emparejamiento sigue siendo una opción separada para el usuario.

> [!WARNING]
> No asuma que una lectura de VIN/identidad almacenada en caché prueba el estado actual de EWS. El VIN y el EWS utilizan flujos de trabajo en vivo separados y verificaciones de propiedad separadas.

<!-- pagebreak -->

## Soft-BSL - MS41

![Controles de instalación y recuperación de Soft-BSL](images/softbsl.png)

Soft-BSL instala un pequeño cargador persistente en la memoria flash de la ECU. El cargador acepta un agente a través de DS2, lo carga en la RAM y transfiere el control a ese agente para lecturas y escrituras de mayor velocidad.

- Las lecturas completas y de ajuste utilizan la misma ruta optimizada del agente RAM.
- Los dispositivos Intel y AMD/JEDEC utilizan su agente y conjunto de comandos correspondientes.
- La programación en MS41.2 incluye el almacenamiento de la suma de comprobación (checksum) requerido por el programa CRC habilitado.
- Las escrituras exitosas finalizan el marcador de forma independiente, independientemente de la verificación opcional de relectura por parte del host.

### Instalación

El instalador guiado identifica la ECU, valida su imagen y familia de memoria flash, prepara una entrada temporal, instala el cargador persistente y confirma un funcionamiento normal DS2 después de la secuencia de encendido requerida. Elimina la entrada temporal posteriormente; las operaciones diarias utilizan el cargador persistente y los agentes de RAM actuales.

Si el control de estado `E659=0xCC` se agota el tiempo de espera, la aplicación libera el adaptador y solicita un ciclo de encendido, seguido de **Reintentar** o **Cancelar**. No se ha enviado ninguna solicitud de autorización, borrado o programación. Reintentar abre una nueva sesión nativa y rápida; cada nuevo tiempo de espera requiere una nueva decisión.

### Escrituras de arranque y de banco cruzado

Se admite el uso de dos bancos para el 29F400BB y funciona correctamente. La herramienta puede escribir ambas mitades y administrar las correcciones y el Soft-BSL de cada banco.

Las nuevas imágenes AMD TOP incluyen una protección DS2 residente. Esta rechaza antes del borrado las escrituras de la imagen completa o del programa y permite escribir la calibración normal de 24 KB. Las escrituras completas y parciales mediante Soft-BSL siguen disponibles en el procedimiento habitual. Las imágenes BOTTOM conservan el comportamiento normal de DS2. Para activar la protección es necesario instalar la imagen TOP preparada. Actualizar la aplicación por sí solo no modifica la ECU. La instalación, la recuperación desde el apagado y el arranque normal se probaron en una ECU MS41.0 de banco con una AM29F400BB. La protección DS2 se verificó sin conexión. No se intentaron escrituras destructivas mediante DS2 de fábrica contra esa protección en hardware.

Para escrituras avanzadas en la memoria flash del banco o del arranque, siga las instrucciones mostradas en A17/banco y verifique la sección física. Mantenga las escrituras normales de la configuración/programa en su ruta habitual.

<!-- pagebreak -->

## Recuperación BSL

![Controles de revisión y programación del BSL de hardware](images/bsl-unbricker.png)

Seleccione la familia de la ECU antes de elegir una operación. La pestaña de escritorio integrada contiene rutas MS41 y MS42/MS43 distintas. El [compañero de recuperación de hardware](https://github.com/CAATZ/MS41-BSL-Unbricker) permanece MS41-specific..

La ruta MS41 se comunica a través del cargador de arranque 80C166, incluso cuando el contenido de la memoria flash está vacío o dañado. Las instrucciones de conexión a continuación se aplican a MS41..

### MS41 conexión requerida

- Conexión directa de transmisión/recepción ASC0 dúplex completo.
- Enmarcado serial 8N1 sin eliminación del eco de la línea K.
- Pulso de reinicio controlado por DTR cuando está conectado al circuito de reinicio admitido.
- Corrija las correas de entrada de arranque ALE/NMI.
- Corrija la selección de chip y la mitad de 29F400.

Las tasas seleccionables son 9,600, 19,200 y 38,400 baudios. Utilice 38,400 como la tasa D2XX preferida y seleccione 19,200 o 9,600 cuando el adaptador, el cableado o la estabilidad de la señal requieran una opción alternativa.

### MS41 Intel VPP

El borrado/programación de Intel 28F200 requiere el suministro correcto de 12 V VPP/RP#. Los componentes AMD/JEDEC no lo requieren. El control de VPP permanece desactivado hasta que se selecciona la familia de chips Intel.

### MS41 flujo de trabajo de lectura y escritura

1. Seleccione el puerto COM BSL dedicado, el chip, la mitad física, la región y la velocidad. La aplicación utiliza la línea de reinicio DTR para el circuito de entrada admitido.
2. Para una lectura, elija el orden de archivo completo de 256 KB o la calibración estándar de 24 KB.
3. Para realizar una escritura, seleccione la imagen de referencia directamente o prepárela a partir de los **Archivos BIN**, luego elija **Revisar Plan de Escritura**.
4. Verifique cada rango de dirección física y requisito previo en la vista previa.
5. Elija **Confirmar e instalar** solo cuando el plan sea correcto.
6. Supervise el borrado, la programación y la lectura completa de la región física.
7. Retire las correas VPP y de arranque antes de volver a la operación normal de la línea K.

### MS42/MS43 Recuperación de hardware

Esta ruta carga un agente RAM temporal a través del cargador de arranque de hardware C167, sin depender del código de arranque de la ECU que funcione ni de una sesión DS2. Es un **candidato para uso sin conexión que espera la calificación física**; las pruebas de ejecución nativa no establecen el tiempo eléctrico ni la recuperación exitosa de una ECU física. Utilice instrucciones de arranque de hardware verificadas para la ECU seleccionada; el cableado MS41, el chip-half y las instrucciones de Intel VPP anteriores no se aplican.

1. Desconecte la sesión normal DS2. Seleccione **MS42** o **MS43**, el puerto del adaptador K-Line y la tasa del agente. El valor predeterminado es 125,000 baudios; MS42 también ofrece 166,667 y MS43 ofrece 187,500. La entrada de arranque utiliza 38,400/8N1.
2. Ingrese manualmente al modo de arranque de hardware antes de **cada** verificación de conexión, lectura del ID del chip, lectura o escritura de la memoria flash. La aplicación no envía pulsos DTR ni reinicia la ECU.
3. Leer **Full Flash** para obtener bytes sin formato de 512 KiB, o **Ajustar** para la calibración de 32 KiB MS42 / 64 KiB MS43. Las lecturas se guardan en archivos Bins; una copia adicional es opcional.
4. Para una escritura, seleccione **todo** y una imagen completa compatible de 512 KiB, o **calibración** y una calibración compatible. La recuperación de la calibración requiere datos válidos del sector de arranque/programa en vivo y software compatible. Elija **Revisar plan de flash**, revise su contenido y luego use **Confirmar y flashear** después de una nueva entrada manual del sector de arranque.
5. Mantenga el comportamiento de preservación predeterminado, a menos que esté restaurando una copia de seguridad exacta y confiable. La recuperación completa normalmente preserva la identidad activa y el rango de memoria flash retenido `0x4000..0x7FFF`. **Restaurar copia de seguridad exacta (reemplaza la identidad y los datos retenidos)** reemplaza esos bytes con los datos de la referencia completa y desactiva la corrección de suma de verificación. No restaura la EEPROM serial MS43 separada. La falta de identidad activa requiere una copia de seguridad exacta y confiable en lugar de una imagen de un vehículo donante con una identidad presumiblemente preservada.
6. Antes de cualquier borrado, la aplicación guarda tanto la imagen completa original sin procesar como la imagen completa de destino preparada en **respaldos/bsl/**. Verifica el dispositivo de memoria flash y la imagen, verifica cada sector modificado y compara una lectura completa de 512 KiB con la imagen de destino preparada. Estas copias de seguridad y las comprobaciones de lectura son obligatorias.
7. Después del éxito, libere el "bootstrap", active el encendido según se le indique y reconecte normalmente. No hay un restablecimiento automático a DS2.. Si la programación falla después del borrado, conserve el objetivo preparado guardado, vuelva a ingresar al modo de arranque de hardware y utilice **Restaurar copia de seguridad exacta** con ese objetivo para el siguiente intento de recuperación.

<!-- pagebreak -->

## Solución de problemas

### El puerto COM no está disponible

- Cierre otro software que esté utilizando el adaptador.
- Actualizar la lista de puertos.
- Confirme si se requiere el adaptador K-Line normal o el adaptador BSL separado.
- Reconecte el dispositivo FTDI y verifique su controlador de Windows.

### D2XX no está disponible

- Confirme que el puerto COM seleccionado pertenece al dispositivo FTDI previsto.
- Verifique que el controlador FTDI D2XX esté instalado.
- Normal DS2 puede utilizar la función de respaldo serial estándar en 9600.
- El BSL de hardware puede utilizar su compatible función de respaldo serial. El modo nativo-rápido DS2 requiere D2XX; Soft-BSL puede recurrir a su nivel serial de baja velocidad compatible cuando D2XX no está disponible.

### La verificación de estabilidad de la ruta rápida falla

Si falla un nivel de velocidad de Soft-BSL antes del borrado, la aplicación puede reintentar a una velocidad menor de Soft-BSL. Si falla una comprobación de DS2 rápido nativo antes del borrado y se confirma que la ECU está en su estado normal, puede reiniciar la operación completa mediante DS2 normal. Antes de reintentar, revise la latencia del adaptador, el cableado, la conexión a tierra, el voltaje de la ECU y la integridad de la señal.

### La escritura falló

- Si la interfaz de usuario indica que el borrado no ha comenzado, corrija el problema de conexión o de archivo que se informa y vuelva a intentarlo.
- Si la interfaz de usuario indica que la recuperación está activa, mantenga el encendido en la posición ON y utilice **Reintentar la recuperación de la memoria flash**.
- Si el sistema MS41 ya no se inicia y no existe una sesión retenida, prepare la conexión de hardware-BSL.
- Para MS42/MS43 en ese estado, el BSL-Unbricker integrado tiene una ruta de recuperación manual de entrada de hardware. Sigue siendo un candidato fuera de línea que espera la calificación física.
- Si una escritura de hardware-BSL falló después de la eliminación, utilice el objetivo preparado guardado y las instrucciones de recuperación de nueva entrada mostradas; no asuma que existe una sesión normal DS2.

### El Analizador de ROM no puede cargar definiciones

Utilice **Definición de Carga...** para seleccionar una MS41 definición XML o MS42/MS43 XDF correspondiente. No copie definiciones en `_internal` ni en ningún otro directorio de ejecución empaquetado. Si una definición registrada fue modificada o dañada fuera de la aplicación, elimínela e importe una copia conocida como buena nuevamente. Confirme el tamaño del archivo BIN y la identidad exacta del software de la ECU antes de confiar en los valores coincidentes.

### Los valores o la identidad parecen incorrectos

Detenga la operación. Confirme la ECU conectada, el archivo, la variante, el orden de bytes y la definición. Relea el valor a través de una ruta independiente antes de escribir cualquier cosa.

### Exportar un paquete de soporte

Elija la etiqueta de compilación en la esquina inferior derecha de la ventana principal, luego **Exportar paquete de soporte**. El archivo ZIP contiene información de compilación, además, cuando esté disponible, metadatos con ámbito de privacidad y SHA-256 para el archivo Bin seleccionado, el archivo CSV de datos en vivo más reciente y el archivo de registro nativo-rápido más reciente. También incluye los archivos de registro de escritura disponibles MS42/MS43 para operaciones de flash, almacenamiento, identidad y BSL de hardware. Estos conservan campos de diagnóstico como la fase, el comando, el estado y el resultado. El exportador omite las ROMs sin procesar, las copias de seguridad de almacenamiento y las cargas útiles de programación.

Un registro de sesión es opcional porque puede contener el VIN, el ISN, los identificadores de la ECU, las rutas locales y los errores detallados. La aplicación le pregunta antes de incluirlo. Los nombres de archivo binarios, el VIN, el ISN, las notas y los identificadores de la ECU se excluyen de los metadatos predeterminados, y se utilizan nombres genéricos para los archivos dentro del ZIP.

<!-- pagebreak -->

## Listas de verificación finales

### Antes de una lectura normal

- [ ] El voltaje de la ECU es estable.
- [ ] La selección de la línea K normal/conexión directa coincide con el cableado.
- [ ] Se ha seleccionado el puerto COM correcto.
- [ ] Se selecciona intencionalmente la ROM completa o la calibración para la familia de ECU conectada.
- [ ] La ubicación de salida no sobrescribe un archivo irremplazable.

### Antes de una escritura normal

- [ ] El tamaño del archivo de destino y la variante de la ECU coinciden con la tarea prevista.
- [ ] La familia de chips de memoria flash detectada es compatible con la imagen y la ruta.
- [ ] La corrección de la suma de verificación está habilitada, a menos que exista una razón documentada para lo contrario.
- [ ] Las opciones de "Copia de seguridad" y "Verificar" reflejan la decisión del operador.
- [ ] La alimentación estable y la recuperación de hardware están disponibles.
- [ ] Ningún otro software posee el puerto COM.

### Antes de la programación BSL de hardware MS41

- [ ] El cableado directo ASC0 y las correas de arranque son correctos.
- [ ] La familia de chips y la mitad del 29F400 son correctas.
- [ ] Intel VPP está activo solo durante la fase de escritura de Intel.
- [ ] El plan de direcciones físicas revisado coincide con la región prevista.
- [ ] La imagen de referencia tiene el tamaño y el orden de bytes correctos.
- [ ] Existe un plan de recuperación en caso de que la programación se interrumpa.

### Antes de la recuperación de hardware BSL MS42/MS43

- [ ] La familia seleccionada y el procedimiento de inicio físico verificado coinciden con la ECU.
- [ ] La línea K normal DS2 está desconectada y una nueva entrada de arranque manual está lista.
- [ ] Se selecciona la imagen completa o la calibración correspondiente; la opción de restauración exacta es intencional.
- [ ] La ubicación de la copia de seguridad puede conservar las imágenes originales y preparadas de 512 KiB.
- [ ] Se entiende que la calificación de la ruta es solo para uso sin conexión y que se requiere un ciclo de encendido manual posterior a la escritura.

<!-- pagebreak -->

## Exención de responsabilidad

BimmerStein ECU Tool es un software experimental destinado únicamente para uso en terrenos difíciles, competiciones, investigación y pruebas en banco. Se proporciona "tal cual", sin ninguna garantía, en la máxima medida permitida por la ley aplicable.

La programación de la ECU, los cambios de calibración, los parches de firmware y las operaciones de recuperación pueden causar pérdida de datos, una ECU que no se puede arrancar, daños al motor o al vehículo, un comportamiento inesperado del motor o condiciones de funcionamiento inseguras. El usuario asume todos los riesgos asociados con la conexión, configuración, modificación o programación de una ECU y es responsable de mantener copias de seguridad adecuadas, una fuente de alimentación estable y un método de recuperación apropiado.

El usuario es el único responsable de determinar si cualquier operación o modificación es legal y cumple con las regulaciones aplicables de emisiones, seguridad, registro, competencia y otras. Una designación para uso fuera de carretera no establece que una modificación en particular sea legal.

BimmerStein ECU Tool es un software independiente y no está afiliado ni respaldado por BMW AG ni por fabricantes de interfaces. Nada de lo contenido en esta exención de responsabilidad limita los derechos otorgados en virtud de la Licencia Pública General de GNU versión 3.

## Proyecto y licencia

BimmerStein ECU Tool es un software independiente para flujos de trabajo compatibles con BMW MS41/MS42/MS43. No está afiliado ni respaldado por BMW AG ni por fabricantes de interfaces.

El software está destinado únicamente para uso fuera de carretera, en competiciones, para investigación y en bancos de pruebas. No está diseñado ni certificado para modificar un vehículo que se opera en carreteras públicas.

Copyright (C) 2026 CAATZ. Esta versión pública se distribuye bajo la Licencia Pública General GNU versión 3 (`GPL-3.0-only`). Las dependencias incluidas conservan sus propios términos; los archivos de definición importados por el usuario conservan los términos de sus fuentes. Consulte `LICENSE.txt` y `THIRD_PARTY_NOTICES.md` en el paquete de la versión.
