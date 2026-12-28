<p align="center"><img src="../../assets/bimmerstein_ecu_tool.png" alt="BimmerStein ECU Tool" width="160"></p>

<h1 align="center">BimmerStein ECU Tool</h1>

<p align="center"><strong>Programación y diagnóstico de las ECU BMW MS41, MS42 y MS43</strong></p>

<p align="center">
<a href="https://github.com/CAATZ/BimmerStein-ECU-Tool/releases">Versiones para Windows</a> ·
<a href="../../manual/es-MX/USER_MANUAL.md">Manual de usuario</a> ·
<a href="https://github.com/CAATZ/BimmerStein-ECU-Tool/issues">Reportar problemas y enviar comentarios</a> ·
<a href="#agradecimientos">Agradecimientos</a>
</p>

<p align="center">
<code>Windows x64 / x86</code> · <code>MS41 / MS42 / MS43</code> · <code>GPL-3.0-only</code>
</p>

## Resumen

BimmerStein ECU Tool integra la programación, el diagnóstico, la calibración y la recuperación de BMW Siemens **MS41, MS42 y MS43** en una única aplicación de Windows. Admite el trabajo con una ECU conectada y el trabajo sin conexión con imágenes, copias de seguridad y registros guardados.

- **Lectura y escritura de archivos de la ECU:** ROM completas y regiones de calibración, con verificación y corrección de sumas de comprobación. Puede crear un respaldo y verificar el resultado mediante una lectura posterior.
- **Transferencias rápidas y recuperación:** DS2 de fábrica, agentes temporales en RAM para MS42/MS43 y Soft-BSL para MS41. Si es necesario, la aplicación cambia de método antes del borrado y permite recuperar una escritura interrumpida.
- **Diagnóstico:** identificación de la ECU, descripciones de fallas en lenguaje claro, capturas de datos al registrarse la falla cuando están disponibles, pruebas de actuadores, adaptaciones y evaluación de la irregularidad de giro por cilindro.
- **Datos en tiempo real:** canales seleccionables, gráficos, indicadores y grabación en formato CSV; los registros guardados se abren en el mismo visor, con paneles ajustables y preferencias de visualización.
- **Identificación y almacenamiento de la ECU:** VIN e historial de programación, información de emparejamiento, copias de seguridad de la memoria, comparaciones y edición de campos almacenados compatibles.
- **Configuración y codificación de la ECU:** controles específicos de la familia y conversión guiada de transmisión para perfiles de vehículos compatibles, con revisión antes de la escritura. La codificación sigue siendo altamente experimental.
- **Herramientas de calibración sin conexión:** Análisis de ROM con definiciones gestionadas por el usuario, comparaciones de archivos, extracción de calibración y una biblioteca de Bins para organizar lecturas, importaciones e imágenes preparadas.
- **Parches de firmware para MS41.** Detecte las revisiones instaladas, configure las funciones disponibles y prepare imágenes con controles de dependencias, solapamientos y sumas de verificación.
- **Listas XDF de la comunidad.** Importe su propia lista para MS42/MS43, configure sus parches y conserve el registro para revertir cambios. Estas listas se distribuyen por separado.
- **Recuperación de MS41.** Instalación guiada de Soft-BSL y arranque por hardware para memorias flash Intel y AMD/JEDEC compatibles.

Las funciones disponibles dependen de la familia de la ECU, el firmware, el dispositivo flash y el módulo del vehículo. El [manual del usuario](../../manual/es-MX/USER_MANUAL.md) explica los flujos de trabajo individuales; la [guía MS42/MS43](MS42_MS43.md) enumera la cobertura de revisiones y los límites actuales.

### Beta 23

**Versión 0.1.0b23** · 28 de diciembre de 2026

El diagnóstico de MS41 distingue las dos memorias de fallas y comprueba las correcciones de combustible después de un restablecimiento. En las ECU de doble banco compatibles, puede recuperar el banco de trabajo desde Golden TOP.

La [guía rápida de Corte de encendido V33 y Launch Control V30](MS41_LIMITERS.md) explica el corte progresivo, el avance, la corrección de combustible y los límites de temperatura. Use **Limitador** en Datos en tiempo real para comprobar cuándo interviene cada limitador. Ambos parches siguen siendo **ALTAMENTE EXPERIMENTALES**.

Lea las [notas de actualización](RELEASE_NOTES.md) antes de modificar una instalación de Soft-BSL o un BIN con parches.

## Agradecimientos

Ideas compartidas, el trabajo técnico y las pruebas prácticas han ayudado a dar forma a BimmerStein ECU Tool. Agradecimiento especial a las personas que están detrás de esas contribuciones:

| Contribuidor | Contribución |
| --- | --- |
| [**NXT-Tronic**](https://github.com/NXT-Tronic) y [**grantUser**](https://github.com/grantUser) | Ideas colaborativas y comentarios de desarrollo |
| [**Diolum**](https://github.com/Diolum) | Ideas compartidas, MS41 investigación e información técnica |
| **Alpine** | Pruebas beta |
| **roimaomanik** | Pruebas beta |
| **Alphamk4** | MS41.0 prueba de parche |
| [**kimfreding**](https://github.com/kimfreding) y **jpiccari** | Trabajo sobre la suma de verificación CRC-16 de MS41 que sirvió de base para la [implementación de la suma de verificación](https://github.com/CAATZ/BimmerStein-ECU-Tool/blob/main/engines/bsl/ms41_checksum.py) |
| [**keyhana**](https://github.com/keyhana) | Soporte para la inspección de C166 ensamblaje y firmware |
| [**handmade0octopus**](https://github.com/handmade0octopus) | Referencias del protocolo DS2 y la idea de recuperación de arranque |

Los créditos de origen y las licencias de dependencia se conservan con el código correspondiente y en los [avisos de dependencia](THIRD_PARTY_NOTICES.md).

## Límites de uso importantes

> [!IMPORTANT]
> **SOLO PARA USO FUERA DE CARRETERA, COMPETICIÓN, INVESTIGACIÓN Y EN BANCO.** Usted es responsable del cumplimiento de las leyes aplicables de emisiones, seguridad, registro y otras leyes.

> [!WARNING]
> **LA CODIFICACIÓN ES ALTAMENTE EXPERIMENTAL Y NO SE RECOMIENDA HASTA QUE SE REALICEN PRUEBAS ADICIONALES.** Esto incluye la conversión guiada de la transmisión. Si decide usar alguna de estas funciones, guarde la codificación original y un respaldo completo. Tenga a la mano módulos de repuesto o un método para recuperar los módulos que vaya a codificar.

> [!WARNING]
> **EL CORTE DE ENCENDIDO Y EL CONTROL DE LANZAMIENTO SON ALTAMENTE EXPERIMENTALES.** No se han completado las pruebas de validación del vehículo. No confíe en ellos para la protección del motor. El corte de encendido puede enviar combustible sin quemar al escape; no lo utilice con convertidores catalíticos instalados. Las correcciones marcadas como **Sin probar** permanecen sin probar.

Utilice una fuente de alimentación estable y regulada, y mantenga una copia de seguridad original verificada. Si una escritura falla después de que comienza el borrado, **mantenga el encendido en la posición ON, deje el adaptador conectado y mantenga la aplicación abierta**. Siga las instrucciones de recuperación que se muestran. No interrumpa la alimentación mientras una sesión de recuperación esté disponible.

Después de una actualización de memoria flash exitosa, siga las instrucciones del ciclo de encendido de la aplicación antes de volver a conectar. Instalar o actualizar la aplicación de Windows no actualiza la memoria flash de una ECU.

## Flujos de trabajo soportados

| Área | Soporte |
| --- | --- |
| Familias de ECU | MS41.0, MS41.1, MS41.2, MS41.3, MS42 y MS43 |
| Archivos de ROM completos | MS41: 256 KiB; MS42/MS43: 512 KiB |
| Archivos de calibración | MS41: 24 KiB; MS42: 32 KiB; MS43: 64 KiB |
| Diagnóstico | Información de la ECU, memorias de fallas admitidas, valores en vivo, pruebas de actuadores y adaptaciones |
| Módulos del vehículo | Fallas y codificación con perfil exacto en chasis y módulos compatibles |
| Almacenamiento | MS41 EEPROM de 512 bytes; MS42 registro flash de 16 KiB; MS43 EEPROM de 2 KiB y bancos de flash sin formato separados de 16 KiB. |
| Trabajo sin conexión | Análisis de imagen, sumas de comprobación, comparaciones, archivos Bins, extracción de calibración y modificaciones de configuración admitidas. |
| MS41 recuperación | Soft-BSL y hardware BSL, incluyendo dispositivos flash Intel y AMD/JEDEC soportados. |
| MS42/MS43 Recuperación de hardware | BSL-Unbricker integrado a través de una entrada de arranque manual; candidato sin conexión pendiente de calificación física. |

Las funciones disponibles dependen del firmware y del hardware detectados. Soft-BSL y el catálogo de parches integrado son exclusivos de MS41. Para MS42/MS43, importe su propia lista XDF. La recuperación por hardware de MS42/MS43 usa una ruta independiente en BSL-Unbricker.

## Programación y recuperación

La transferencia automática utiliza la ruta rápida compatible y puede volver a la ruta estándar DS2 cuando la ECU está confirmada como lista para ello. MS41 y MS43 utilizan hasta **187,500 baudios**; MS42 utiliza hasta **166,667 baudios**. **Configuración → Compatibilidad — 125,000 bps** se aplica a las lecturas y escrituras de alta velocidad compatibles. El diagnóstico normal utiliza 9,600 baudios.

Los agentes RAM de MS42/MS43 son temporales. Se cargan en la RAM para la operación y reinician la ECU al finalizar. No requieren la instalación de un cargador persistente. Las lecturas realizadas a través de esta ruta requieren que el motor esté detenido.

La aplicación solo puede cambiar al protocolo DS2 antes del borrado y tras confirmar que la ECU está lista. Una vez iniciada la programación, conserva la sesión activa y la imagen preparada para la recuperación. No se vuelve a conectar ni cambia de protocolo por su cuenta.

Durante la recuperación de MS41, **Programación → Finalizar recuperación** libera el adaptador y cancela el reintento de la sesión. Se conservan los respaldos y registros. Finalizar la sesión no confirma que la escritura esté completa. Antes de reiniciar, siga las instrucciones en pantalla sobre el selector de banco.

La aplicación respeta sus opciones de respaldo y verificación. La ECU debe finalizar la escritura aunque no solicite una lectura de verificación. Para reemplazar el código de arranque de MS42/MS43, use una lectura sin procesar mediante RAM o BSL por hardware. DS2 puede dejar bytes protegidos sin leer. La escritura del arranque requiere el agente RAM y la confirmación **WRITE BOOT**. La opción de conservar la identidad mantiene el VIN, el historial, los registros de emparejamiento y los identificadores. La EEPROM independiente se conserva.

### MS41 Soft-BSL

Soft-BSL instala un pequeño cargador persistente en la memoria flash de la ECU a través de un flujo de trabajo guiado. El cargador luego acepta el agente Intel o AMD/JEDEC correspondiente a través de la conexión K-Line existente y lo ejecuta desde la RAM para lecturas y escrituras rápidas. La operación normal de Soft-BSL no requiere una conexión de banco separada después de la instalación.

El instalador identifica la ECU y la memoria flash, prepara y verifica el cargador, y comprueba la comunicación DS2 tras la secuencia de encendido. La entrada temporal se elimina al terminar la instalación. En MS41.2 y MS41.3 compatibles, la entrada permanente 0x2A (Door Magic V4) guarda y verifica los borrados pendientes de fallas y ajustes de combustible antes de un reinicio normal por Soft-BSL. Actualizar la aplicación de Windows no modifica esta entrada.

Si detecta un cargador compatible, la pestaña Flash lo selecciona automáticamente. Si se interrumpe la escritura, conserve la sesión activa y siga las instrucciones de recuperación.

La instalación de Soft-BSL modifica el firmware de la ECU y es sensible a la recuperación. Siga cada instrucción de encendido y mantenga un método de recuperación adecuado disponible. Los flujos de trabajo de doble banco compatibles con 29F400BB pueden administrar ambas mitades; las operaciones de arranque, banco dorado y banco cruzado requieren el banco físico correcto y el cableado.

Este cargador MS41 persistente es independiente de la ruta temporal de agente RAM MS42/MS43, que no instala un cargador en la memoria flash.

### MS41 recuperación de hardware

El flujo de trabajo de hardware-BSL puede recuperar una ECU que no se inicia correctamente MS41 a través de una conexión ASC0 directa y separada. Admite las configuraciones documentadas de Intel 28F200 y AMD/JEDEC 29F200/29F400. La programación de la memoria flash de Intel requiere el suministro externo correcto de VPP/RP#; los dispositivos AMD/JEDEC utilizan un método de programación diferente.

Consulte la [guía de recuperación de hardware](https://github.com/CAATZ/MS41-BSL-Unbricker) para el cableado y la configuración de MS41. La guía solo cubre MS41.

### MS42/MS43 Recuperación de hardware

El **Recuperación BSL** integrado puede cargar un agente RAM a través de una entrada de arranque de hardware manual C167, incluso cuando el código de arranque de la ECU instalada está dañado. Seleccione MS42 o MS43 explícitamente y utilice instrucciones de arranque verificadas para esa ECU. Cada operación requiere una nueva entrada de arranque manual. Esta implementación es una opción para uso sin conexión; la recuperación física de la ECU y el tiempo de adaptación aún no están calificados.

Lee y guarda la memoria flash sin formato de 512 KiB o la calibración de 32 KiB MS42 / 64 KiB MS43. La recuperación completa conserva la identidad activa y los datos de la memoria flash retenida de forma predeterminada; **Restaurar copia de seguridad exacta** reemplaza ambos desde la imagen completa de confianza seleccionada. No restaura la EEPROM serial separada. Antes de borrar, la aplicación guarda la memoria flash completa original y el objetivo preparado, luego verifica cada sector escrito y la lectura completa de la memoria flash. Después del éxito, siga la instrucción del ciclo de encendido manual; esta ruta no restablece automáticamente a DS2.

Consulte las instrucciones de [BSL-Unbricker](../../manual/es-MX/USER_MANUAL.md) para obtener detalles sobre la preservación y recuperación de archivos.

## Diagnóstico, adaptaciones y codificación

El diagnóstico muestra la identificación de la ECU, las fallas y, cuando están disponibles, las condiciones en las que se registraron. También permite probar actuadores y consultar la irregularidad de giro por cilindro. En **Adaptaciones** puede leer los valores aprendidos y restablecer los grupos compatibles.

En MS41, la memoria **Almacenada** contiene las fallas que alcanzaron el umbral de registro. La memoria **Secundaria** también incluye fallas sin confirmar. Un código puede figurar en ambas. Al borrar las fallas del motor, se borran y se vuelven a leer ambas memorias. Tras un borrado o restablecimiento, corte el contacto y espere a que la ECU se apague por completo. Vuelva a dar contacto y repita la lectura antes de arrancar o programar.

El escaneo del vehículo extiende el diagnóstico a los módulos de transmisión, ABS y otros compatibles. La codificación y la conversión guiada de transmisiones manuales/automáticas utilizan perfiles exactos del vehículo y del módulo, con registros de revisión, recuperación y verificación. Un módulo no compatible o una combinación de donantes no se consideran intercambiables. **La codificación y la conversión de transmisiones siguen siendo ALTAMENTE EXPERIMENTALES y no se recomiendan hasta que se realicen más pruebas.**

## Datos e identidad de la ECU

En MS42/MS43, **Leer Identidad / Historial** consulta la identificación y los registros de programación. Para respaldar el contenido, seleccione el diario de la memoria flash, la EEPROM o los bancos de memoria flash, según la ECU. La aplicación distingue la memoria seleccionada del respaldo abierto.

El editor de almacenamiento muestra las unidades establecidas y los campos con nombre, cuando estén disponibles. Los valores desconocidos permanecen sin formato o de solo lectura. Aplicar una edición actualiza la copia de seguridad cargada; restaurarla en la ECU es una acción separada y confirmada. Los campos dependientes de la calibración requieren la calibración correspondiente.

La edición del VIN y la puesta opcional en estado virgen son operaciones independientes de la programación habitual. La puesta en estado virgen borra los datos de emparejamiento compatibles y, si se selecciona, el VIN y el historial de programación. No realiza automáticamente la sincronización con el EWS. Consulte la [guía de MS42/MS43](MS42_MS43.md) y la [guía de EEPROM de MS41](MS41_EEPROM.md).

MS41 El editor de EEPROM incluye campos decodificados, inspección en bruto, cuadrículas de detección de detonación, deshacer/rehacer y comparaciones con nombre para diseños conocidos. La reparación de la verificación de datos es una acción explícita; reparar una verificación no prueba que los valores almacenados sean correctos. La restauración de la EEPROM es independiente de la programación normal de la ROM.

## Datos en tiempo real y registro

Los datos en tiempo real muestran valores del motor, como RPM, temperaturas, acelerador, flujo de aire, encendido, ajustes de combustible, valores del sensor de oxígeno y voltajes de alimentación. La disponibilidad y la escala de los canales dependen del perfil de la ECU detectada. Los valores sin una correspondencia verificada permanecen no disponibles en lugar de usar una dirección supuesta.

**Valores**, **Gráficos** e **Instrumentos** comparten sus canales seleccionados. Visualice datos en tiempo real o abra un archivo CSV guardado, ajuste los separadores del panel y guarde sus instrumentos preferidos. El registro CSV conserva toda la sesión; el visor en tiempo real mantiene un historial reciente limitado. Detenga la adquisición de datos antes de cambiar las definiciones del registrador.

Los modos y tasas de consulta dependen del registrador seleccionado. MS41 admite lecturas agrupadas de DS2 y la consulta de Telegram, con definiciones de registrador compatibles disponibles junto con los perfiles incluidos. La consulta de datos en vivo no escribe en la memoria flash de la ECU.

## Análisis de ROM y archivos binarios

El Analizador de ROM examina el firmware guardado sin una conexión a la ECU. Importe las definiciones de calibración correspondientes para identificar los parámetros y las tablas admitidos; la vista de parámetros se puede separar para obtener más espacio de trabajo. Verifique que las definiciones coincidan con la imagen antes de interpretar las direcciones o los valores.

**Archivos BIN** organiza las lecturas, las importaciones y los archivos preparados con notas, sumas de verificación y comparaciones. Las carpetas corresponden a los directorios reales en **backups/**; mover o renombrar archivos conserva sus metadatos registrados cuando la coincidencia es inequívoca. Los archivos compatibles se abren en las vistas de análisis, configuración o parche de la aplicación.

Seleccione dos entradas para comparar sus hashes, software identificado, checksums, parches y rangos de bytes modificados. Los filtros de carpeta y búsqueda ayudan a administrar una biblioteca más grande; las imágenes importadas y preparadas conservan sus propias entradas y metadatos. Los directorios de almacenamiento de recuperación se mantienen fuera del escaneo normal de la biblioteca.

Los menús **Abrir en**, **Organizar** y **Navega** agrupan las herramientas de análisis, administración de archivos y acceso a registros y archivos de recuperación. Si tiene una versión compatible de [BimmerStein Tuning Suite](https://github.com/CAATZ/bimmerstein-tuning-suite), puede enviarle una copia editable del BIN y volver a importar el resultado guardado en **Archivos BIN**.

## Parches de firmware para MS41

La pestaña **Parches** identifica revisiones instaladas y obsoletas, comprueba las dependencias y los solapamientos, aplica los ajustes y corrige las sumas de verificación. En la revisión final puede guardar un BIN con nombre, exportar una copia o programar la ECU con una imagen temporal. Las opciones dependen de la variante y el firmware. MS41 usa el catálogo integrado. Para MS42/MS43, consulte [cómo importar una lista XDF y revertir los cambios](MS42_MS43.md#community-patch-lists).

Cada revisión conserva su propio estado de prueba. Los parches **Sin probar** permanecen sin probar; **el corte de encendido y el control de lanzamiento son EXTREMADAMENTE EXPERIMENTALES** y no han completado la validación del vehículo. No los utilice para la protección del motor ni utilice el corte de encendido con convertidores catalíticos instalados.

Cada paquete de Windows incluye `BimmerStein MS41 Patch Definitions.xml` junto al ejecutable. Expone los elementos de calibración introducidos por las actualizaciones admitidas a un editor de calibración compatible. Instale la actualización correspondiente antes de editar sus tablas, y asegúrese de que la variante de la ECU, la calibración y la revisión de la actualización coincidan. Una definición incorrecta puede apuntar a las direcciones incorrectas.

## Instalación y actualizaciones

1. Elija x64 para Windows de 64 bits o x86 para Windows de 32 bits. Utilice el paquete **Windows 7** con la etiqueta correspondiente en Windows 7 SP1.
2. Ejecute el instalador, o extraiga todo el archivo ZIP portátil a una carpeta escribible.
3. Instale el controlador para su adaptador FTDI, luego inicie **BimmerStein ECU Tool**.

A partir de la Beta 22, abra **Configuración → Actualizaciones de software** para consultar la lista firmada de actualizaciones. Si usa la versión portátil, extraiga el ZIP completo en una carpeta nueva con una ruta corta. Respalde sus archivos antes de actualizar.

Mantenga la carpeta completa de la aplicación unida. Se incluyen los tiempos de ejecución requeridos, los recursos, el manual y los avisos de licencia. Los instaladores utilizan una ubicación por usuario; las actualizaciones conservan una ubicación de instalación existente. Compare las descargas con las sumas de comprobación SHA-256 de la versión. Los paquetes pueden no estar firmados.

D2XX es preferible para las transferencias FTDI rápidas admitidas. Las rutas normales DS2 y de hardware-BSL admitidas pueden usar la función de respaldo serial estándar donde D2XX no está disponible.

La aplicación almacena los archivos de lectura y recuperación en **backups/** y los registros de sesión en **logs/**, junto con el archivo ejecutable. Estos archivos pueden contener información de identificación del VIN y de la ECU; manténgalos privados y realice una copia de seguridad antes de reemplazar una carpeta portátil.

## Documentación y soporte

- [Manual del usuario](../../manual/es-MX/USER_MANUAL.md) y [PDF ilustrado](../../output/pdf/BimmerStein-ECU-Tool-User-Manual-es-MX.pdf)
- [MS42/MS43 soporte](MS42_MS43.md) y [MS41 EEPROM](MS41_EEPROM.md)
- [Notas de la versión](RELEASE_NOTES.md)
- [Herramienta complementaria de recuperación Hardware-BSL](https://github.com/CAATZ/MS41-BSL-Unbricker)
- [BimmerStein Tuning Suite](https://github.com/CAATZ/bimmerstein-tuning-suite)
- [Reportar un problema](https://github.com/CAATZ/BimmerStein-ECU-Tool/issues)

La etiqueta de compilación abre **Acerca de**, incluyendo la exportación del paquete de soporte. Los informes deben incluir el software de la ECU, la versión de Windows, el adaptador, la operación, el mensaje exacto y el último paso completado. Elimine la información personal antes de compartir registros o capturas de pantalla. Las ROMs sin procesar no se incluyen en los paquetes de soporte.

## Licencia y exención de responsabilidad

Copyright (C) 2026 CAATZ. Distribuido bajo [GNU GPL versión 3](../../LICENSE) (GPL-3.0-only). Se incluyen los [avisos de dependencias](THIRD_PARTY_NOTICES.md) y los [textos de las licencias](../../THIRD_PARTY_LICENSES/).

El software se proporciona "tal cual", sin garantía. La programación, codificación, parches y recuperación de la ECU pueden causar pérdida de datos, una ECU que no se inicia, daños al motor o al vehículo, o un comportamiento inseguro. Usted asume los riesgos de uso y es responsable de las copias de seguridad, la alimentación estable y la recuperación. La verificación fuera de línea no garantiza el comportamiento físico en cada ECU o vehículo.

BimmerStein ECU Tool es un software independiente y no está afiliado ni respaldado por BMW AG ni por fabricantes de interfaces. Nada de lo contenido en este aviso limita los derechos otorgados en virtud de la GPL de GNU versión 3.
