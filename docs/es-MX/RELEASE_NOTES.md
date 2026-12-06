# BimmerStein ECU Tool — Beta 22

Versión 0.1.0b22

## Cambios desde la Beta 21

- **Escritura del programa en MS41.1.** En el firmware 1437806, las versiones anteriores podían omitir parte de Corte de Encendido V23 o de Launch Control aunque la suma de verificación fuera correcta. La Beta 22 escribe la zona ampliada del programa. Si usaste una versión anterior para grabar alguno de estos parches, revisa el BIN y repite la escritura completa con la verificación activada.
- **Launch Control V21 para MS41.1.** Guarda tus ajustes, retira el parche anterior, instala V21 y revisa los ajustes antes de escribir. En MS41.1, la herramienta solo permite detectar y retirar V20. MS41.0, MS41.2 y MS41.3 conservan V20. Corte de Encendido sigue en V23.
- **Verificación de escritura en MS41.** La lectura de verificación opcional ahora compara las dos zonas completas del programa, incluidos los bytes que deben quedar borrados. Si la escritura seleccionada no puede reproducir la imagen, la herramienta se detiene antes de borrar.
- **Lecturas rápidas consecutivas.** Si la primera lectura empezaba justo después de dar contacto, la siguiente podía agotar el tiempo de espera. La herramienta ahora espera a que la ECU esté lista antes de cambiar de velocidad. Si ya está lista, empieza de inmediato.
- **Actualizaciones de Windows.** Instala la Beta 22 manualmente. Para versiones futuras, abre **Configuración → Actualizaciones de software**. La consulta diaria y la descarga automática son opcionales. La herramienta verifica la firma de la lista de actualizaciones y comprueba la descarga. Tú decides cuándo instalarla. Para la versión portátil, extrae el ZIP en una carpeta nueva.

## Antes de usar la herramienta

**La codificación y la conversión guiada de la transmisión son funciones ALTAMENTE EXPERIMENTALES. No se recomienda usar ninguna de las dos porque aún no se han completado las pruebas.** Si decide usarlas, guarde la codificación original y un respaldo completo. Tenga a la mano módulos de repuesto o un método para recuperar los módulos que vaya a codificar.

**Ignition Cut y Launch Control son ALTAMENTE EXPERIMENTALES.** La validación en vehículo sigue pendiente. No los utilice como protección del motor. No use el corte de encendido en vehículos con convertidor catalítico. El combustible sin quemar puede dañar el sistema de escape. Revise el estado de validación del parche para la versión exacta del firmware.

Mantenga una alimentación estable durante las operaciones con la ECU. Si se interrumpe la escritura, siga las instrucciones de recuperación que muestra la aplicación.

## Descargas para Windows

Hay instaladores y paquetes ZIP portátiles para Windows 10/11 y Windows 7 SP1, tanto para x64 como para x86. Elija el paquete que corresponda a su sistema operativo y arquitectura. Extraiga todo el contenido del ZIP antes de abrir la aplicación. Verifique la suma de comprobación con `SHA256SUMS.txt`. La validación en Windows 7 SP1 sigue pendiente.

Los paquetes incluyen los manuales. El archivo `BimmerStein MS41 Patch Definitions.xml` se encuentra en la misma carpeta que el ejecutable. Las listas XDF compatibles de la comunidad se obtienen por separado.

**SOLO PARA USO FUERA DE VÍAS PÚBLICAS, EN COMPETICIÓN, INVESTIGACIÓN Y PRUEBAS DE BANCO.**

Copyright (C) 2026 CAATZ. Licencia GNU GPL versión 3 (GPL-3.0-only).
