# BimmerStein ECU Tool — Beta 23

Versión 0.1.0b23

## Novedades desde la Beta 22

En MS41 ya puede ajustar cómo entra el corte al acercarse al límite de RPM, configurar Launch por separado y seleccionar con un clic los canales para registrar ambos limitadores. Si usa una memoria 29F400 de doble banco, también puede recuperar el banco de trabajo desde Golden TOP.

> **Ignition Cut y Launch Control son ALTAMENTE EXPERIMENTALES.** Las pruebas en vehículo siguen incompletas. Ninguna de estas funciones sustituye las protecciones del motor. No use el corte de encendido con convertidores catalíticos instalados. El combustible sin quemar puede dañar el sistema de escape.
>
> **La codificación y la conversión guiada de la transmisión son ALTAMENTE EXPERIMENTALES. No recomendamos usar ninguna de las dos.** Las pruebas aún no concluyen. Si decide continuar, guarde la codificación original y un respaldo completo. Tenga a la mano módulos de repuesto o una forma de recuperar los que vaya a codificar.

## MS41 · Ignition Cut V33 y Launch Control V30

- **Corte progresivo de encendido.** Elija a qué RPM empezar a omitir chispas y cuántas omitir. Con un límite de 6,816 RPM y un rango de 192 RPM, el corte parcial empieza a 6,624 RPM. Para pasar directamente al corte total, ajuste el rango a cero.
- **Combustible.** Cada limitador usa una corrección de −80% a +80% en lugar de un ancho de pulso fijo. Solo se aplica durante el corte total de encendido. Revise el ciclo de trabajo de los inyectores antes de agregar combustible.
- **Avance.** Puede atrasar el encendido un número fijo de grados o limitar el avance a un ángulo específico. En modo de corte de encendido, aplique el cambio de inmediato o de forma progresiva conforme suben las RPM.
- **Interruptor de Launch.** Elija **Desactivar al soltar** para que Launch termine al soltar el interruptor. La opción predeterminada, **Mantener al arrancar**, mantiene Launch armado durante la salida.
- **Temperatura del refrigerante.** Cada limitador de encendido tiene su propia temperatura máxima. Si Launch se desactiva al alcanzarla, **las RPM pueden superar el límite de Launch**. Este ajuste no afecta a Launch en modo de corte de combustible.
- **Datos en tiempo real.** El botón **Limitador** reúne RPM, estado de Launch, solicitudes de corte, corrección de combustible, origen del avance y protección por temperatura. Los canales disponibles dependen de los parches instalados.

**¿Va a actualizar una calibración de la Beta 22?** Guarde el BIN completo y los ajustes. Al seleccionar Launch, la aplicación también selecciona el parche de corte de encendido que necesita. Los anchos de pulso fijos anteriores pasan a una corrección del 0%. Así, la ECU vuelve a calcular la inyección como de costumbre. Si la versión anterior no tenía corte progresivo ni límites de temperatura, ambos quedan desactivados. Edite el corte progresivo en la aplicación para que regenere la curva. Revise ambos limitadores antes de escribir la imagen completa con la verificación activada.

## MS41 · Programación y recuperación

- **Recuperar banco BOTTOM** es una opción nueva para memorias 29F400 con selector de banco. Arranque la ECU en Golden TOP para restaurar el banco de trabajo borrado desde TOP o desde un BIN completo compatible. Se conserva la identidad de la ECU del archivo a menos que elija la de Golden TOP.
- **Escribir respaldo TOP** parte del banco de trabajo BOTTOM. La aplicación comprueba la posición del selector, verifica la escritura y confirma el regreso a BOTTOM.
- **Recuperación BSL** guarda el chip, el banco y la región en los respaldos parciales. La comprobación de la suma de verificación ahora toma en cuenta los bytes del programa que permanecen en la ECU.

Mantenga estable la alimentación y mueva el selector solo cuando se le indique. **Finalizar recuperación** cancela el reintento y libera el adaptador. Se conservan los respaldos y los registros, pero la escritura puede quedar incompleta.

## MS41 · Fallas y adaptaciones

- **Memoria secundaria.** La aplicación muestra los dos conteos de fallas. Si la memoria **Almacenada** está vacía y hay fallas en **Secundaria**, abre esta última. La memoria secundaria puede incluir fallas que la ECU aún no ha confirmado. Ahora puede consultar su contador de validación. Al borrar las fallas del motor, la aplicación borra ambas memorias y vuelve a leerlas.
- **Fallas de encendido.** El código BMW 210 indica una falla de medición de corriente de encendido en más de dos cilindros. El BMW 56 indica un circuito abierto en la resistencia de retroalimentación.
- **Correcciones de combustible.** Al restablecer las adaptaciones de combustible o todas las adaptaciones, la aplicación vuelve a leer las correcciones y avisa si alguna sigue distinta de cero. Si falla una lectura, la aplicación quita el valor anterior de la pantalla. Después de borrar fallas o restablecer adaptaciones, corte el contacto y espere a que la ECU se apague por completo. Vuelva a dar contacto y repita la lectura antes de arrancar o programar.
- **Door Magic V4 es experimental en MS41.2 y MS41.3.** La entrada normal a Soft-BSL (0x2A) guarda y verifica en la EEPROM los borrados pendientes de fallas y correcciones de combustible antes de reiniciar la ECU. La entrada directa al cargador omite este paso. Las demás adaptaciones aún requieren un apagado completo. Faltan las pruebas en banco y en vehículo.

Actualizar la aplicación de Windows no modifica la ECU. Si tiene una instalación completa V2 o V3, guarde un respaldo completo verificado y use el instalador guiado de Soft-BSL para actualizarla. Si la instalación está incompleta o mezcla versiones, necesitará un BIN completo de procedencia confiable.

## Otras mejoras

- **MS41.** Configuración de la ECU escribe solo los campos que edita. La aplicación avisa si conservar el sector de arranque impide eliminar un parche. Si falla la suma de verificación, recibe una advertencia y conserva la lectura original.
- **MS42/MS43.** Los respaldos de memoria se abren con la revisión de software registrada. Las lecturas de diagnóstico con datos de arranque incompletos siguen sirviendo para escribir el programa y la calibración. Para reemplazar el código de arranque, use una lectura sin procesar mediante RAM o BSL por hardware.
- **Windows.** Los editores de parches y XDF conservan los cambios pendientes durante la validación. Las pantallas de diagnóstico, datos en tiempo real, EEPROM y recuperación se adaptan mejor a ventanas pequeñas.

## Actualización de la aplicación de Windows

Respalde sus archivos. En la Beta 22, abra **Configuración → Actualizaciones de software**. Para actualizar manualmente, elija el paquete x64 o x86 para Windows 10/11 o Windows 7 SP1. Verifique la descarga con `SHA256SUMS.txt`. Después, ejecute el instalador o extraiga todo el ZIP portátil en una carpeta nueva. La validación en Windows 7 SP1 sigue pendiente.

Los paquetes incluyen los manuales. El archivo `BimmerStein MS41 Patch Definitions.xml` se encuentra en la misma carpeta que el ejecutable. Las listas XDF compatibles de la comunidad se obtienen por separado.

**SOLO PARA USO FUERA DE VÍAS PÚBLICAS, EN COMPETICIÓN, INVESTIGACIÓN Y PRUEBAS DE BANCO.**

Copyright (C) 2026 CAATZ. Licencia GNU GPL versión 3 (GPL-3.0-only).
