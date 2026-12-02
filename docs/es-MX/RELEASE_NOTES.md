# BimmerStein ECU Tool — Beta 21

Versión 0.1.0b21

## Cambios desde la Beta 20

- **Selección de idioma.** En Configuración, elija **English**, **Spanish** o **French**. El idioma se aplica a los menús, procedimientos, cuadros de diálogo, descripciones de códigos de falla integradas y manuales incluidos. Si cambia de idioma durante una operación, el cambio se aplica cuando la herramienta vuelve a estar disponible.
- **Edición de archivos BIN y XDF.** El editor respeta el número de decimales indicado en el XDF y acepta la coma decimal en francés. Conserva los nombres, las descripciones, los identificadores y las fórmulas de la definición importada. Una misma edición produce un archivo BIN idéntico en los tres idiomas. La vista previa del régimen del motor en MS41 también se actualiza al usar las flechas del control de RPM.
- **Archivos BIN y diagnóstico.** Puede cambiar de idioma sin perder la carpeta seleccionada. Los nombres de archivo y las notas conservan su texto original. Las gráficas de diagnóstico, los controles de datos en tiempo real y los mensajes de recuperación se muestran en el idioma seleccionado. Si una lectura termina y no se puede archivar, la aplicación permite elegir otra ubicación.
- **Configuración de MS42 y MS43.** En las revisiones compatibles, la aplicación puede leer la configuración de la ECU conectada, contrastar los cambios solicitados con una lectura reciente y determinar qué regiones se deben escribir. En MS43 se reintenta una sola vez la identificación inicial del agente residente si se recibe una respuesta B4 válida.
- **Reconexión después de programar.** Después de programar correctamente una MS42 o MS43, puede desconectarse y volver a conectarse a la misma ECU o a otra sin tener que confirmar el ciclo de encendido en la aplicación.
- **Verificación de escritura completa en MS41.** Si activa la verificación después de una escritura completa mediante la conexión estándar de 9 600 baudios, la aplicación comprueba los 64 KiB del sector de calibración, incluidos los últimos 40 KiB que se omitían en versiones anteriores.
- **Configuración de la ECU.** Al abrir un archivo BIN, las acciones de archivo y las instrucciones conservan el idioma seleccionado. Con el ancho de ventana predeterminado, se muestran completos los nombres de archivo largos y los ajustes de transmisión. En francés, las opciones de transmisión exclusivamente manual y exclusivamente automática tienen etiquetas distintas.
- **Limitadores de MS41.** Ignition Cut V23 corrige la falla del sensor de posición del cigüeñal (código BMW 83) que podía registrarse al activarse el limitador. También conserva el contador de muestras para el cálculo del voltaje promedio de la batería cuando se reinicia el convertidor analógico-digital. Al instalar Launch Control V20 en una imagen sin parches, se selecciona la revisión correspondiente de Ignition Cut. Para actualizar una instalación existente, la aplicación debe reconocer la revisión instalada.

## Antes de usar la herramienta

**La codificación y la conversión guiada de la transmisión son funciones ALTAMENTE EXPERIMENTALES. No se recomienda usar ninguna de las dos porque aún no se han completado las pruebas.** Si decide usarlas, guarde la codificación original y un respaldo completo. Tenga a la mano módulos de repuesto o un método para recuperar los módulos que vaya a codificar.

**Ignition Cut y Launch Control son ALTAMENTE EXPERIMENTALES.** La validación en vehículo sigue pendiente. No los utilice como protección del motor. No use el corte de encendido en vehículos con convertidor catalítico. El combustible sin quemar puede dañar el sistema de escape. Revise el estado de validación del parche para la versión exacta del firmware.

Mantenga una alimentación estable durante las operaciones con la ECU. Si se interrumpe la escritura, siga las instrucciones de recuperación que muestra la aplicación.

## Descargas para Windows

Hay instaladores y paquetes ZIP portátiles para Windows 10/11 y Windows 7 SP1, tanto para x64 como para x86. Elija el paquete que corresponda a su sistema operativo y arquitectura. Extraiga todo el contenido del ZIP antes de abrir la aplicación. Verifique la suma de comprobación con `SHA256SUMS.txt`. La validación en Windows 7 SP1 sigue pendiente.

Los paquetes incluyen los manuales. El archivo `BimmerStein MS41 Patch Definitions.xml` se encuentra en la misma carpeta que el ejecutable. Las listas XDF compatibles de la comunidad se obtienen por separado.

**SOLO PARA USO FUERA DE VÍAS PÚBLICAS, EN COMPETICIÓN, INVESTIGACIÓN Y PRUEBAS DE BANCO.**

Copyright (C) 2026 CAATZ. Licencia GNU GPL versión 3 (GPL-3.0-only).
